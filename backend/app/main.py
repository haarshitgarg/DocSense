from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health, ingest, query


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup checks — log warnings but don't block startup
    from app.core.embedder import OllamaEmbedder
    from app.core.retriever import Retriever
    import logging

    logger = logging.getLogger("docsense")
    if not Retriever().ping():
        logger.warning("ChromaDB not reachable — check docker-compose")
    if not OllamaEmbedder().ping():
        logger.warning("Ollama not reachable — check 'ollama serve'")
    yield


app = FastAPI(title="DocSense", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/health", tags=["health"])
app.include_router(ingest.router, prefix="/ingest", tags=["ingest"])
app.include_router(query.router, prefix="/query", tags=["query"])
