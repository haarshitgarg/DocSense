"""
Generation via the claude CLI subprocess.

Pattern:
  1. Write an empty temp file — Claude will write its answer here.
  2. Build the full prompt: system rules + XML context chunks + temp file path + MustObey.
  3. Pipe the prompt to:  claude --dangerously-skip-permissions --model <model> --print
  4. On exit 0, read the temp file as the answer.
  5. Clean up the temp file.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from app.config import settings
from app.models.schemas import SourceChunk

SYSTEM_PROMPT = """You are a precise technical assistant for hardware documentation.

Rules:
1. Answer ONLY from the provided context. If the answer is not in the context, say explicitly: "This information is not in the provided documentation."
2. Use [N] citation notation where N corresponds to the <Chunk> number in the context (1-indexed).
3. Never hallucinate or guess: pin counts, register addresses, timing values, bit widths, or opcode encodings must come verbatim from the context.
4. For register bit fields, preserve exact bit positions. For instruction encodings, preserve exact mnemonics.
5. Be concise but complete. Use markdown formatting where appropriate (tables, code blocks).
"""


def _build_context_xml(sources: list[SourceChunk]) -> str:
    parts = ["<Context>"]
    for i, src in enumerate(sources, start=1):
        attr = f'n="{i}" source="{src.filename} p.{src.page}'
        if src.section:
            attr += f" \u00a7{src.section}"
        attr += '"'
        parts.append(f"<Chunk {attr}>")
        parts.append(src.text_preview)
        parts.append("</Chunk>")
    parts.append("</Context>")
    return "\n".join(parts)


def _build_prompt(
    query: str,
    sources: list[SourceChunk],
    tmppath: str,
    context_text: str | None = None,
) -> str:
    context_xml = _build_context_xml(sources)

    extra = ""
    if context_text:
        extra = f"\n<BufferContext>\n{context_text}\n</BufferContext>\n"

    return f"""{SYSTEM_PROMPT}

{context_xml}{extra}

<TEMP_FILE>{tmppath}</TEMP_FILE>
<MustObey>
Write your full response to TEMP_FILE and nowhere else.
Do not produce any conversational output.
After writing TEMP_FILE once, you are done.
</MustObey>

Question: {query}
"""


async def get_answer(
    query: str,
    sources: list[SourceChunk],
    context_text: str | None = None,
) -> str:
    """Run claude CLI, wait for exit, return the answer from the temp file."""
    # Create the temp file that Claude will write into
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        tmppath = f.name

    try:
        prompt = _build_prompt(query, sources, tmppath, context_text)

        proc = await asyncio.create_subprocess_exec(
            "claude",
            "--dangerously-skip-permissions",
            "--model", settings.claude_model,
            "--print",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate(input=prompt.encode())

        if proc.returncode != 0:
            err = stderr.decode(errors="replace").strip()
            raise RuntimeError(f"claude CLI exited {proc.returncode}: {err}")

        answer = Path(tmppath).read_text(encoding="utf-8").strip()
        if not answer:
            raise RuntimeError("claude CLI wrote nothing to the temp file")

        return answer

    finally:
        Path(tmppath).unlink(missing_ok=True)
