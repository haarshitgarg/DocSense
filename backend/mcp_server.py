"""
DocSense MCP Server

Exposes the DocSense RAG pipeline as MCP tools for Claude Code.
Claude Code acts as the LLM — generator.py / claude CLI is not used here.

Transport: stdio (default for Claude Code)
Run via:  /path/to/backend/.venv/bin/python /path/to/backend/mcp_server.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

# Ensure backend/ is on sys.path so "from app.xxx import ..." resolves
# regardless of the CWD Claude Code uses when launching the server.
_BACKEND_DIR = Path(__file__).parent.resolve()
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from mcp.server.fastmcp import FastMCP  # noqa: E402 (import after sys.path fix)

from app.config import settings  # noqa: E402
from app.core.chunker import HardwareDocChunker, _slug  # noqa: E402
from app.core.embedder import OllamaEmbedder  # noqa: E402
from app.core.retriever import Retriever  # noqa: E402

# MCP stdio uses stdout for JSON-RPC — log everything to stderr so progress
# messages appear in Claude Code's MCP log without corrupting the protocol.
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s [docsense-mcp] %(levelname)s %(message)s",
)
logger = logging.getLogger("docsense.mcp")

mcp = FastMCP("DocSense")


# ─── Tool 1: search_hardware_docs ────────────────────────────────────────────

@mcp.tool()
async def search_hardware_docs(
    query: str,
    n_results: int = 6,
    doc_id: str | None = None,
) -> str:
    """
    Search ingested hardware documentation using semantic similarity.

    Embeds the query with nomic-embed-text (via local Ollama), retrieves the
    most relevant chunks from ChromaDB, and returns them as a numbered text
    block you can read and cite from directly.

    Args:
        query:     Natural-language question or keyword(s).
                   Examples: "ADC clock prescaler", "SPI baud rate register",
                   "GPIO alternate function mapping", "NVIC interrupt priority".
        n_results: Number of chunks to return (default 6, max ~20).
                   Increase for broad topics; decrease for focused lookups.
        doc_id:    Restrict the search to a specific document. Use the doc_id
                   value returned by list_ingested_docs(). Omit to search
                   across all ingested documents.

    Returns:
        Numbered source chunks. Each entry shows the filename, page number,
        section breadcrumb, chunk type, cosine distance, and the chunk text.
        Cite chunks as [1], [2], etc. in your answer.
        Returns an error string if Ollama or ChromaDB is unreachable.
    """
    loop = asyncio.get_event_loop()
    embedder = OllamaEmbedder()

    try:
        embedding = await loop.run_in_executor(None, embedder.embed_one, query)
    except Exception as exc:
        return (
            f"ERROR: Could not embed query — is Ollama running at "
            f"{settings.ollama_host}?\nDetail: {exc}"
        )

    retriever = Retriever()
    try:
        sources = retriever.query(embedding, n_results=n_results, doc_id=doc_id)
    except Exception as exc:
        return (
            f"ERROR: ChromaDB query failed — is ChromaDB running at "
            f"{settings.chroma_host}:{settings.chroma_port}?\nDetail: {exc}"
        )

    if not sources:
        scope = f"document '{doc_id}'" if doc_id else "any ingested document"
        return (
            f"No results found in {scope} for: {query!r}\n"
            "Run list_ingested_docs() to confirm documents are indexed."
        )

    sep = "─" * 72
    lines: list[str] = [
        f"DocSense: {len(sources)} chunk(s) for {query!r}",
        "=" * 72,
    ]
    for i, src in enumerate(sources, start=1):
        section_part = f" § {src.section}" if src.section else ""
        lines.append(
            f"[{i}] {src.filename}  |  p.{src.page}{section_part}"
            f"  |  {src.chunk_type}  |  dist={src.distance:.4f}"
        )
        lines.append(sep)
        lines.append(src.text_preview)
        lines.append("")

    return "\n".join(lines)


# ─── Tool 2: list_ingested_docs ──────────────────────────────────────────────

@mcp.tool()
async def list_ingested_docs() -> str:
    """
    List all hardware documentation files currently indexed in ChromaDB.

    Returns a table of every ingested document showing:
      - doc_id:      identifier for filtering searches (pass to
                     search_hardware_docs or ingest_pdf)
      - chunks:      number of indexed chunks (proxy for document size)
      - filename:    original PDF filename
      - filepath:    absolute path of the source PDF on disk

    Use this before search_hardware_docs to see which doc_ids are available,
    or before ingest_pdf to check if a document is already indexed.

    Returns an error string if ChromaDB is unreachable.
    """
    retriever = Retriever()
    try:
        docs = retriever.list_documents()
    except Exception as exc:
        return (
            f"ERROR: Could not reach ChromaDB at "
            f"{settings.chroma_host}:{settings.chroma_port}\nDetail: {exc}"
        )

    if not docs:
        return (
            "No documents ingested yet.\n"
            "Use ingest_pdf(filepath='/absolute/path/to/file.pdf') to add one."
        )

    lines = [
        f"DocSense: {len(docs)} document(s) in index",
        "",
        f"{'doc_id':<32} {'chunks':>6}  filename",
        "─" * 72,
    ]
    for d in docs:
        lines.append(f"{d.doc_id:<32} {d.chunk_count:>6}  {d.filename}")

    lines += ["", "Filepaths:"]
    for d in docs:
        lines.append(f"  {d.doc_id}: {d.filepath}")

    return "\n".join(lines)


# ─── Tool 3: ingest_pdf ──────────────────────────────────────────────────────

@mcp.tool()
async def ingest_pdf(
    filepath: str,
    doc_id: str | None = None,
    force: bool = False,
) -> str:
    """
    Ingest a PDF hardware datasheet into the vector index.

    Three-stage pipeline:
      1. Chunking  — PyMuPDF extracts text; headings, tables, and prose are
                     chunked separately so register maps stay intact.
      2. Embedding — Every chunk is embedded via Ollama nomic-embed-text
                     (runs locally; concurrency=4). Progress logged to stderr.
      3. Storing   — Embeddings + metadata upserted into ChromaDB.

    For large datasheets (300–1000 pages) expect 2–10 minutes. Watch the
    MCP log panel in Claude Code for per-chunk progress updates.

    Args:
        filepath: Absolute path to the PDF on disk.
                  Example: "/home/user/datasheets/stm32f4_rm.pdf"
        doc_id:   Optional identifier. Defaults to a slug derived from the
                  filename (e.g. "stm32f4_rm"). Use lowercase with underscores.
        force:    Re-ingest even if already indexed (default False).

    Returns:
        Summary with doc_id, chunk count, and page count on success.
        Error string if the file is missing, not a PDF, or services are down.
    """
    path = Path(filepath)

    if not path.exists():
        return f"ERROR: File not found: {filepath}"
    if path.suffix.lower() != ".pdf":
        return f"ERROR: Only PDF files are supported (got: {path.suffix!r})"

    effective_doc_id = doc_id or _slug(path.name)
    logger.info("[%s] ingest requested: %s", effective_doc_id, filepath)

    retriever = Retriever()
    try:
        already_exists = retriever.doc_exists(effective_doc_id)
    except Exception as exc:
        return (
            f"ERROR: ChromaDB unreachable at "
            f"{settings.chroma_host}:{settings.chroma_port}\nDetail: {exc}"
        )

    if already_exists and not force:
        return (
            f"'{effective_doc_id}' is already indexed. "
            "Pass force=True to re-ingest."
        )

    if already_exists:
        deleted = retriever.delete_doc(effective_doc_id)
        logger.info("[%s] deleted %d existing chunks for re-ingest", effective_doc_id, deleted)

    # Stage 1: Chunking
    logger.info("[%s] stage 1/3 — chunking %s", effective_doc_id, path.name)
    loop = asyncio.get_event_loop()
    try:
        chunks = await loop.run_in_executor(
            None,
            HardwareDocChunker().chunk_pdf,
            str(path.resolve()),
            effective_doc_id,
        )
    except Exception as exc:
        logger.exception("[%s] chunking failed", effective_doc_id)
        return f"ERROR: Chunking failed\nDetail: {exc}"

    if not chunks:
        return f"ERROR: No text could be extracted from {filepath}"

    last_page = chunks[-1].metadata.get("page", "?")
    logger.info(
        "[%s] stage 1/3 done — %d chunks, %s pages",
        effective_doc_id, len(chunks), last_page,
    )

    # Stage 2: Embedding
    logger.info(
        "[%s] stage 2/3 — embedding %d chunks via Ollama…",
        effective_doc_id, len(chunks),
    )

    async def _log_progress(done: int, total: int) -> None:
        logger.info(
            "[%s] embedding %d/%d chunks (%d%%)",
            effective_doc_id, done, total, int(done / total * 100),
        )

    try:
        embeddings = await OllamaEmbedder().embed_batch(
            [c.text for c in chunks],
            log_prefix=effective_doc_id,
            on_progress=_log_progress,
        )
    except Exception as exc:
        logger.exception("[%s] embedding failed", effective_doc_id)
        return (
            f"ERROR: Embedding failed — is Ollama running at {settings.ollama_host}?\n"
            f"Detail: {exc}"
        )

    logger.info("[%s] stage 2/3 done", effective_doc_id)

    # Stage 3: Storing
    logger.info("[%s] stage 3/3 — storing in ChromaDB…", effective_doc_id)
    try:
        retriever.upsert_chunks(chunks, embeddings)
    except Exception as exc:
        logger.exception("[%s] upsert failed", effective_doc_id)
        return f"ERROR: ChromaDB upsert failed\nDetail: {exc}"

    logger.info("[%s] ingest complete — %d chunks stored", effective_doc_id, len(chunks))

    return (
        f"Ingested '{path.name}' successfully.\n"
        f"  doc_id:  {effective_doc_id}\n"
        f"  chunks:  {len(chunks)}\n"
        f"  pages:   {last_page}\n"
        f"\nUse doc_id='{effective_doc_id}' to restrict searches to this document."
    )


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()  # stdio transport — required for Claude Code
