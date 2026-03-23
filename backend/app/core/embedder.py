"""Ollama embedding wrapper — used only for ingest (one-time per PDF)."""

import asyncio
from functools import partial

import ollama

from app.config import settings


class OllamaEmbedder:
    def __init__(self) -> None:
        self._client = ollama.Client(host=settings.ollama_host, timeout=300)
        self.model = settings.embed_model

    def embed_one(self, text: str) -> list[float]:
        resp = self._client.embeddings(model=self.model, prompt=text)
        return resp["embedding"]

    async def embed_batch(self, texts: list[str], concurrency: int = 4) -> list[list[float]]:
        """Embed a list of texts concurrently, capped at `concurrency` in-flight requests."""
        loop = asyncio.get_event_loop()
        sem = asyncio.Semaphore(concurrency)

        async def _one(text: str) -> list[float]:
            async with sem:
                return await loop.run_in_executor(None, partial(self.embed_one, text))

        return await asyncio.gather(*[_one(t) for t in texts])

    def ping(self) -> bool:
        try:
            self._client.list()
            return True
        except Exception:
            return False
