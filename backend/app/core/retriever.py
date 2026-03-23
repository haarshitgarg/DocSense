"""ChromaDB retriever — single shared collection with doc_id metadata filtering."""

from __future__ import annotations

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.config import settings
from app.core.chunker import Chunk
from app.models.schemas import DocumentInfo, SourceChunk

COLLECTION_NAME = "docsense_chunks"


def _get_client() -> chromadb.HttpClient:
    return chromadb.HttpClient(
        host=settings.chroma_host,
        port=settings.chroma_port,
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def _get_collection(client: chromadb.HttpClient):
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


class Retriever:
    def __init__(self) -> None:
        self._client = _get_client()
        self._col = _get_collection(self._client)

    def upsert_chunks(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        ids = [f"{c.metadata['doc_id']}_{c.metadata['chunk_index']}" for c in chunks]
        docs = [c.text for c in chunks]
        metas = [c.metadata for c in chunks]

        # ChromaDB upsert in batches of 1000
        batch_size = 1000
        for i in range(0, len(ids), batch_size):
            self._col.upsert(
                ids=ids[i: i + batch_size],
                documents=docs[i: i + batch_size],
                embeddings=embeddings[i: i + batch_size],
                metadatas=metas[i: i + batch_size],
            )

    def delete_doc(self, doc_id: str) -> int:
        results = self._col.get(where={"doc_id": doc_id}, include=[])
        ids = results.get("ids", [])
        if ids:
            self._col.delete(ids=ids)
        return len(ids)

    def doc_exists(self, doc_id: str) -> bool:
        results = self._col.get(where={"doc_id": doc_id}, include=[], limit=1)
        return bool(results.get("ids"))

    def query(
        self,
        embedding: list[float],
        n_results: int = 6,
        doc_id: str | None = None,
    ) -> list[SourceChunk]:
        where = {"doc_id": doc_id} if doc_id else None
        kwargs: dict = dict(
            query_embeddings=[embedding],
            n_results=n_results,
            include=["documents", "metadatas", "distances"],
        )
        if where:
            kwargs["where"] = where

        results = self._col.query(**kwargs)

        sources = []
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]

        for doc, meta, dist in zip(docs, metas, dists):
            sources.append(SourceChunk(
                doc_id=meta.get("doc_id", ""),
                filename=meta.get("filename", ""),
                filepath=meta.get("filepath", ""),
                page=meta.get("page", 0),
                section=meta.get("section", ""),
                chunk_type=meta.get("chunk_type", "prose"),
                distance=round(float(dist), 4),
                text_preview=doc[:300],
            ))

        return sources

    def list_documents(self) -> list[DocumentInfo]:
        results = self._col.get(include=["metadatas"])
        metas = results.get("metadatas", [])

        doc_map: dict[str, DocumentInfo] = {}
        for meta in metas:
            did = meta.get("doc_id", "")
            if did not in doc_map:
                doc_map[did] = DocumentInfo(
                    doc_id=did,
                    filename=meta.get("filename", ""),
                    filepath=meta.get("filepath", ""),
                    chunk_count=0,
                )
            doc_map[did].chunk_count += 1

        return list(doc_map.values())

    def ping(self) -> bool:
        try:
            self._client.heartbeat()
            return True
        except Exception:
            return False
