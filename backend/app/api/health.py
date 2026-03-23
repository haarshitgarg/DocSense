from fastapi import APIRouter

from app.core.embedder import OllamaEmbedder
from app.core.retriever import Retriever
from app.models.schemas import HealthResponse

router = APIRouter()


@router.get("", response_model=HealthResponse)
async def health():
    chroma_ok = "ok"
    ollama_ok = "ok"

    try:
        Retriever().ping()
    except Exception:
        chroma_ok = "error"

    try:
        OllamaEmbedder().ping()
    except Exception:
        ollama_ok = "error"

    overall = "ok" if chroma_ok == "ok" and ollama_ok == "ok" else "degraded"
    return HealthResponse(status=overall, chroma=chroma_ok, ollama=ollama_ok)
