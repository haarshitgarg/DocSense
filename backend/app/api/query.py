from fastapi import APIRouter, HTTPException

from app.core.embedder import OllamaEmbedder
from app.core.generator import get_answer
from app.core.retriever import Retriever
from app.models.schemas import QueryRequest, QueryResponse

router = APIRouter()


@router.post("", response_model=QueryResponse)
async def query(req: QueryRequest):
    embedder = OllamaEmbedder()
    q_embedding = embedder.embed_one(req.query)

    retriever = Retriever()
    sources = retriever.query(q_embedding, n_results=req.n_results, doc_id=req.doc_id)

    try:
        answer = await get_answer(req.query, sources, context_text=req.context)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    return QueryResponse(answer=answer, sources=sources)
