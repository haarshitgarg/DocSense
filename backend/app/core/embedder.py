"""Ollama embedding wrapper — used only for ingest (one-time per PDF)."""

import asyncio
import logging
from functools import partial
from typing import Awaitable, Callable

import ollama

from app.config import settings

logger = logging.getLogger("docsense.embedder")

ProgressCallback = Callable[[int, int], Awaitable[None]]


class OllamaEmbedder:
    def __init__(self) -> None:
        self._client = ollama.Client(host=settings.ollama_host, timeout=300)
        self.model = settings.embed_model

    def embed_one(self, text: str) -> list[float]:
        resp = self._client.embeddings(model=self.model, prompt=text)
        return resp["embedding"]

    async def embed_batch(
        self,
        texts: list[str],
        concurrency: int = 4,
        log_prefix: str = "",
        log_every: int = 50,
        on_progress: ProgressCallback | None = None,
    ) -> list[list[float]]:
        """
        Embed texts concurrently.

        on_progress(done, total) is awaited every `log_every` chunks and at 100%.
        Also logs to the docsense.embedder logger at the same interval.
        """
        total = len(texts)
        done = 0
        loop = asyncio.get_event_loop()
        sem = asyncio.Semaphore(concurrency)
        prefix = f"[{log_prefix}] " if log_prefix else ""

        async def _one(i: int, text: str) -> tuple[int, list[float]]:
            nonlocal done
            async with sem:
                vec = await loop.run_in_executor(None, partial(self.embed_one, text))
                done += 1
                if done % log_every == 0 or done == total:
                    logger.info("%sembedding progress: %d/%d chunks (%.0f%%)",
                                prefix, done, total, done / total * 100)
                    if on_progress:
                        await on_progress(done, total)
                return i, vec

        results = await asyncio.gather(*[_one(i, t) for i, t in enumerate(texts)])
        results.sort(key=lambda x: x[0])
        return [vec for _, vec in results]

    def ping(self) -> bool:
        try:
            self._client.list()
            return True
        except Exception:
            return False
