"""
Hardware-doc aware PDF chunker.

Strategy:
- Detects headings from PyMuPDF font-size metadata (no LLM needed)
- Keeps register/instruction tables atomic (never splits mid-row)
- Slides a 512-token window over prose with 64-token overlap
- Skips page headers/footers by y-coordinate
- Tracks heading stack across pages for rich section metadata
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
from tokenizers import Tokenizer

# Use nomic-embed-text's own tokenizer so chunk token counts exactly match
# what Ollama sees — avoids "input length exceeds context length" errors that
# occur when using a mismatched tokenizer (e.g. tiktoken cl100k_base).
TOKENIZER = Tokenizer.from_pretrained("nomic-ai/nomic-embed-text-v1.5")
MAX_TOKENS = 800
WINDOW_TOKENS = 512
OVERLAP_TOKENS = 64
HEADER_FOOTER_MARGIN = 50  # pixels from top/bottom edge to skip


@dataclass
class Chunk:
    text: str
    metadata: dict = field(default_factory=dict)

    @property
    def token_count(self) -> int:
        return len(TOKENIZER.encode(self.text).ids)


def _token_count(text: str) -> int:
    return len(TOKENIZER.encode(text).ids)


def _slug(filename: str) -> str:
    stem = Path(filename).stem
    return re.sub(r"[^a-z0-9_-]", "_", stem.lower())


class HardwareDocChunker:
    def chunk_pdf(self, filepath: str, doc_id: str | None = None) -> list[Chunk]:
        filepath = str(Path(filepath).resolve())
        filename = Path(filepath).name
        if doc_id is None:
            doc_id = _slug(filename)

        doc = fitz.open(filepath)
        chunks: list[Chunk] = []
        heading_stack: list[tuple[float, str]] = []  # (font_size, text)

        # Collect font sizes across the whole doc to establish heading thresholds
        size_counts: dict[float, int] = {}
        for page in doc:
            for block in page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]:
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        sz = round(span["size"], 1)
                        size_counts[sz] = size_counts.get(sz, 0) + 1

        # Top-3 most common sizes are body; larger sizes are headings
        sorted_sizes = sorted(size_counts.keys(), reverse=True)
        body_sizes = set(sorted(size_counts, key=lambda s: -size_counts[s])[:3])
        heading_sizes = [s for s in sorted_sizes if s not in body_sizes and size_counts[s] < 200]

        # Map font_size → heading level (H1, H2, H3)
        heading_level: dict[float, int] = {}
        for i, sz in enumerate(heading_sizes[:3]):
            heading_level[sz] = i + 1

        for page_num, page in enumerate(doc, start=1):
            page_height = page.rect.height
            tables = []
            try:
                tables = page.find_tables().tables
            except Exception:
                pass

            table_bboxes = [t.bbox for t in tables]

            blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
            prose_parts: list[str] = []

            for block in blocks:
                if block.get("type") != 0:
                    continue

                block_bbox = block["bbox"]
                by0, by1 = block_bbox[1], block_bbox[3]

                # Skip page header/footer
                if by0 < HEADER_FOOTER_MARGIN or by1 > page_height - HEADER_FOOTER_MARGIN:
                    continue

                # Skip blocks that are inside a detected table (handled separately)
                in_table = any(
                    _bbox_overlaps(block_bbox, tb) for tb in table_bboxes
                )
                if in_table:
                    continue

                block_text = ""
                is_heading = False
                heading_sz = 0.0

                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        sz = round(span["size"], 1)
                        text = span["text"].strip()
                        if not text:
                            continue
                        block_text += text + " "
                        if sz in heading_level:
                            is_heading = True
                            heading_sz = sz

                block_text = block_text.strip()
                if not block_text:
                    continue

                if is_heading:
                    # Flush pending prose first
                    if prose_parts:
                        for c in _window_chunks(
                            "\n".join(prose_parts), page_num,
                            _heading_str(heading_stack), doc_id, filename, filepath
                        ):
                            chunks.append(c)
                        prose_parts = []

                    # Update heading stack
                    level = heading_level[heading_sz]
                    # Pop deeper or equal levels
                    heading_stack = [(sz, t) for sz, t in heading_stack if sz > heading_sz]
                    heading_stack.append((heading_sz, block_text))

                    # Emit a section_summary chunk (heading text only; prose follows separately)
                    chunks.append(Chunk(
                        text=block_text,
                        metadata={
                            "doc_id": doc_id,
                            "filename": filename,
                            "filepath": filepath,
                            "page": page_num,
                            "section": _heading_str(heading_stack),
                            "chunk_type": "section_summary",
                            "chunk_index": len(chunks),
                            "token_count": _token_count(block_text),
                        },
                    ))
                else:
                    prose_parts.append(block_text)

            # Flush remaining prose for this page
            if prose_parts:
                for c in _window_chunks(
                    "\n".join(prose_parts), page_num,
                    _heading_str(heading_stack), doc_id, filename, filepath,
                    start_index=len(chunks),
                ):
                    chunks.append(c)

            # Handle tables
            for table in tables:
                table_chunks = _chunk_table(
                    table, page_num, _heading_str(heading_stack),
                    doc_id, filename, filepath, start_index=len(chunks)
                )
                chunks.extend(table_chunks)

        # Re-index chunk_index sequentially
        for i, chunk in enumerate(chunks):
            chunk.metadata["chunk_index"] = i

        doc.close()
        return chunks


def _heading_str(stack: list[tuple[float, str]]) -> str:
    return " > ".join(t for _, t in stack) if stack else ""


def _bbox_overlaps(a: tuple, b: tuple) -> bool:
    """Check if bbox a overlaps with bbox b (x0,y0,x1,y1)."""
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _window_chunks(
    text: str,
    page: int,
    section: str,
    doc_id: str,
    filename: str,
    filepath: str,
    start_index: int = 0,
) -> list[Chunk]:
    """Sliding window over prose text, respecting token limits."""
    tokens = TOKENIZER.encode(text).ids
    if not tokens:
        return []

    chunks = []
    pos = 0
    while pos < len(tokens):
        window = tokens[pos: pos + WINDOW_TOKENS]
        chunk_text = TOKENIZER.decode(window)
        chunks.append(Chunk(
            text=chunk_text,
            metadata={
                "doc_id": doc_id,
                "filename": filename,
                "filepath": filepath,
                "page": page,
                "section": section,
                "chunk_type": "prose",
                "chunk_index": start_index + len(chunks),
                "token_count": len(window),
            },
        ))
        if pos + WINDOW_TOKENS >= len(tokens):
            break
        pos += WINDOW_TOKENS - OVERLAP_TOKENS

    return chunks


def _chunk_table(
    table,
    page: int,
    section: str,
    doc_id: str,
    filename: str,
    filepath: str,
    start_index: int = 0,
) -> list[Chunk]:
    """
    Convert a PyMuPDF table into chunks.

    For register/instruction tables: try to keep the whole table as one chunk.
    If it exceeds MAX_TOKENS, split at row boundaries.
    """
    try:
        rows = table.extract()
    except Exception:
        return []

    if not rows:
        return []

    def row_to_text(row: list) -> str:
        return " | ".join(str(cell).strip() if cell else "" for cell in row)

    header = row_to_text(rows[0]) if rows else ""
    chunks = []
    current_rows = [header] if header else []
    current_tokens = _token_count(header)

    for row in rows[1:]:
        row_text = row_to_text(row)
        row_tokens = _token_count(row_text)

        if current_tokens + row_tokens > MAX_TOKENS and current_rows:
            # Flush current accumulation
            chunk_text = "\n".join(current_rows)
            chunks.append(Chunk(
                text=chunk_text,
                metadata={
                    "doc_id": doc_id,
                    "filename": filename,
                    "filepath": filepath,
                    "page": page,
                    "section": section,
                    "chunk_type": "register_table",
                    "chunk_index": start_index + len(chunks),
                    "token_count": _token_count(chunk_text),
                },
            ))
            current_rows = [header, row_text] if header else [row_text]
            current_tokens = _token_count(header) + row_tokens
        else:
            current_rows.append(row_text)
            current_tokens += row_tokens

    if current_rows:
        chunk_text = "\n".join(current_rows)
        chunks.append(Chunk(
            text=chunk_text,
            metadata={
                "doc_id": doc_id,
                "filename": filename,
                "filepath": filepath,
                "page": page,
                "section": section,
                "chunk_type": "register_table",
                "chunk_index": start_index + len(chunks),
                "token_count": _token_count(chunk_text),
            },
        ))

    return chunks
