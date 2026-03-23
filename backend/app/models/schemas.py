from pydantic import BaseModel


class IngestRequest(BaseModel):
    filepath: str
    doc_id: str | None = None
    force: bool = False


class IngestResponse(BaseModel):
    doc_id: str
    chunk_count: int
    status: str = "ok"


class QueryRequest(BaseModel):
    query: str
    doc_id: str | None = None
    n_results: int = 6
    context: str | None = None  # optional buffer selection from Neovim


class SourceChunk(BaseModel):
    doc_id: str
    filename: str
    filepath: str
    page: int
    section: str
    chunk_type: str
    distance: float
    text_preview: str


class QueryResponse(BaseModel):
    answer: str
    sources: list[SourceChunk]


class DocumentInfo(BaseModel):
    doc_id: str
    filename: str
    filepath: str
    chunk_count: int


class DocumentsResponse(BaseModel):
    documents: list[DocumentInfo]


class HealthResponse(BaseModel):
    status: str
    chroma: str
    ollama: str
