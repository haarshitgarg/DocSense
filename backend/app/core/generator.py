"""Claude API streaming generator."""

from __future__ import annotations

from typing import AsyncIterator

import anthropic

from app.config import settings
from app.models.schemas import SourceChunk

SYSTEM_PROMPT = """You are a precise technical assistant for hardware documentation.

Rules:
1. Answer ONLY from the provided context. If the answer is not in the context, say explicitly: "This information is not in the provided documentation."
2. Use [N] citation notation where N corresponds to the source number listed below the context.
3. Never hallucinate or guess: pin counts, register addresses, timing values, bit widths, or opcode encodings must come verbatim from the context.
4. For register bit fields, preserve exact bit positions. For instruction encodings, preserve exact mnemonics.
5. Be concise but complete. Use markdown formatting where appropriate (tables, code blocks).
"""


def _build_context(sources: list[SourceChunk]) -> str:
    parts = []
    for i, src in enumerate(sources, start=1):
        header = f"[{i}] {src.filename} p.{src.page}"
        if src.section:
            header += f" — {src.section}"
        parts.append(f"{header}\n{src.text_preview}")
    return "\n\n---\n\n".join(parts)


async def stream_answer(
    query: str,
    sources: list[SourceChunk],
    context_text: str | None = None,
) -> AsyncIterator[str]:
    """
    Yield answer tokens from Claude.
    `context_text` is optional extra context (e.g. selected code from Neovim buffer).
    """
    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

    doc_context = _build_context(sources)

    user_parts = [f"Context from documentation:\n\n{doc_context}"]
    if context_text:
        user_parts.append(f"Additional context from my code/buffer:\n```\n{context_text}\n```")
    user_parts.append(f"Question: {query}")

    user_message = "\n\n".join(user_parts)

    async with client.messages.stream(
        model=settings.claude_model,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    ) as stream:
        async for text in stream.text_stream:
            yield text


async def get_answer(
    query: str,
    sources: list[SourceChunk],
    context_text: str | None = None,
) -> str:
    """Non-streaming version — returns full answer string."""
    parts = []
    async for token in stream_answer(query, sources, context_text):
        parts.append(token)
    return "".join(parts)
