import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException

from app.core.chunker import HardwareDocChunker
from app.core.embedder import OllamaEmbedder
from app.core.retriever import Retriever
from app.models.schemas import (
    DocumentsResponse,
    IngestRequest,
    IngestResponse,
)

router = APIRouter()


@router.post("", response_model=IngestResponse)
async def ingest(req: IngestRequest):
    path = Path(req.filepath)
    if not path.exists():
        raise HTTPException(status_code=400, detail=f"File not found: {req.filepath}")
    if path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    retriever = Retriever()
    doc_id = req.doc_id or None  # chunker will derive from filename if None

    # Determine effective doc_id before chunking so we can check existence
    from app.core.chunker import _slug
    effective_doc_id = doc_id or _slug(path.name)

    if retriever.doc_exists(effective_doc_id):
        if not req.force:
            # Re-ingest: delete existing chunks
            retriever.delete_doc(effective_doc_id)

    chunker = HardwareDocChunker()
    chunks = await asyncio.get_event_loop().run_in_executor(
        None, chunker.chunk_pdf, req.filepath, doc_id
    )

    if not chunks:
        raise HTTPException(status_code=422, detail="No text could be extracted from PDF")

    embedder = OllamaEmbedder()
    texts = [c.text for c in chunks]
    embeddings = await embedder.embed_batch(texts)

    retriever.upsert_chunks(chunks, embeddings)

    return IngestResponse(
        doc_id=chunks[0].metadata["doc_id"],
        chunk_count=len(chunks),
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
