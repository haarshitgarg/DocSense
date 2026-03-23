import asyncio
import json
import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.core.chunker import HardwareDocChunker
from app.core.embedder import OllamaEmbedder
from app.core.retriever import Retriever
from app.models.schemas import (
    DocumentsResponse,
    IngestRequest,
    IngestResponse,
)

logger = logging.getLogger("docsense.ingest")
router = APIRouter()


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _ingest_stream(req: IngestRequest):
    """SSE generator: streams progress events while ingesting, keeps connection alive."""
    path = Path(req.filepath)
    if not path.exists():
        yield _sse("error", {"detail": f"File not found: {req.filepath}"})
        return
    if path.suffix.lower() != ".pdf":
        yield _sse("error", {"detail": "Only PDF files are supported"})
        return

    from app.core.chunker import _slug
    effective_doc_id = req.doc_id or _slug(path.name)

    try:
        retriever = Retriever()

        if retriever.doc_exists(effective_doc_id):
            if not req.force:
                deleted = retriever.delete_doc(effective_doc_id)
                logger.info("[%s] deleted %d existing chunks before re-ingest",
                            effective_doc_id, deleted)

        # --- Stage 1: Chunking ---
        yield _sse("progress", {"stage": "chunking", "message": f"chunking {path.name}…"})
        logger.info("[%s] step 1/3 — chunking %s", effective_doc_id, path.name)

        loop = asyncio.get_event_loop()
        chunker = HardwareDocChunker()
        chunks = await loop.run_in_executor(None, chunker.chunk_pdf, req.filepath, req.doc_id)

        if not chunks:
            yield _sse("error", {"detail": "No text could be extracted from PDF"})
            return

        last_page = chunks[-1].metadata.get("page", "?")
        logger.info("[%s] step 1/3 — done: %d chunks across %d pages",
                    effective_doc_id, len(chunks), last_page)
        yield _sse("progress", {
            "stage": "chunking",
            "message": f"{len(chunks)} chunks across {last_page} pages",
        })

        # --- Stage 2: Embedding ---
        # Use a Queue to bridge the on_progress callback → async generator
        total_chunks = len(chunks)
        progress_queue: asyncio.Queue = asyncio.Queue()

        async def on_embed_progress(done: int, total: int) -> None:
            await progress_queue.put((done, total))

        logger.info("[%s] step 2/3 — embedding %d chunks via Ollama…",
                    effective_doc_id, total_chunks)
        yield _sse("progress", {
            "stage": "embedding",
            "done": 0,
            "total": total_chunks,
            "pct": 0,
            "message": f"embedding {total_chunks} chunks via Ollama…",
        })

        embedder = OllamaEmbedder()
        texts = [c.text for c in chunks]

        # Run embed_batch as a task so we can interleave progress yields
        embed_task = asyncio.create_task(
            embedder.embed_batch(
                texts,
                log_prefix=effective_doc_id,
                on_progress=on_embed_progress,
            )
        )

        while not embed_task.done():
            try:
                done, total = await asyncio.wait_for(progress_queue.get(), timeout=0.5)
                pct = int(done / total * 100)
                yield _sse("progress", {
                    "stage": "embedding",
                    "done": done,
                    "total": total,
                    "pct": pct,
                    "message": f"embedding {done}/{total} chunks ({pct}%)",
                })
            except asyncio.TimeoutError:
                # No progress update yet — send a keep-alive comment so the
                # connection doesn't look stalled to proxies/clients
                yield ": keep-alive\n\n"

        embeddings = await embed_task  # raises if embed_batch threw

        # Drain any remaining progress events that arrived after task completed
        while not progress_queue.empty():
            done, total = progress_queue.get_nowait()
            pct = int(done / total * 100)
            yield _sse("progress", {
                "stage": "embedding",
                "done": done,
                "total": total,
                "pct": pct,
                "message": f"embedding {done}/{total} chunks ({pct}%)",
            })

        logger.info("[%s] step 2/3 — done: all chunks embedded", effective_doc_id)

        # --- Stage 3: Storing ---
        yield _sse("progress", {"stage": "storing", "message": "storing in ChromaDB…"})
        logger.info("[%s] step 3/3 — storing in ChromaDB…", effective_doc_id)

        retriever.upsert_chunks(chunks, embeddings)
        logger.info("[%s] step 3/3 — done. ingest complete.", effective_doc_id)

        doc_id_out = chunks[0].metadata["doc_id"]
        yield _sse("done", {"doc_id": doc_id_out, "chunk_count": len(chunks)})

    except Exception as e:
        logger.exception("[%s] ingest failed", effective_doc_id)
        yield _sse("error", {"detail": str(e)})


@router.post("")
async def ingest(req: IngestRequest):
    return StreamingResponse(
        _ingest_stream(req),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/documents", response_model=DocumentsResponse)
async def list_documents():
    retriever = Retriever()
    docs = retriever.list_documents()
    return DocumentsResponse(documents=docs)


@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str):
    retriever = Retriever()
    deleted = retriever.delete_doc(doc_id)
    return {"deleted_chunks": deleted}
