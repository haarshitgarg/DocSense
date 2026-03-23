import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.core.embedder import OllamaEmbedder
from app.core.generator import get_answer, stream_answer
from app.core.retriever import Retriever
from app.models.schemas import QueryRequest, QueryResponse

router = APIRouter()


@router.post("")
async def query(req: QueryRequest):
    # Embed the query
    embedder = OllamaEmbedder()
    q_embedding = embedder.embed_one(req.query)

    # Retrieve relevant chunks
    retriever = Retriever()
    sources = retriever.query(q_embedding, n_results=req.n_results, doc_id=req.doc_id)

    if req.stream:
        return StreamingResponse(
            _sse_stream(req.query, sources),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    answer = await get_answer(req.query, sources)
    return QueryResponse(answer=answer, sources=sources)


async def _sse_stream(query: str, sources):
    """Yield SSE events: token... → sources → done."""
    try:
        async for token in stream_answer(query, sources):
            data = json.dumps({"token": token, "done": False})
            yield f"event: token\ndata: {data}\n\n"

        sources_payload = [s.model_dump() for s in sources]
        yield f"event: sources\ndata: {json.dumps({'sources': sources_payload})}\n\n"
        yield f"event: done\ndata: {json.dumps({'done': True})}\n\n"
    except Exception as e:
        yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
