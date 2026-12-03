import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from fieldops.auth.permissions import Clearance
from fieldops.modules.documents.enums import DocumentType, IngestionStatus, SearchMode


class DocumentVersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    ingestion_status: IngestionStatus
    ingestion_error: str | None
    chunk_count: int
    flagged_chunk_count: int
    uploaded_at: datetime
    processed_at: datetime | None
    is_active: bool


class DocumentSummary(BaseModel):
    id: uuid.UUID
    reference: str
    title: str
    doc_type: DocumentType
    classification: Clearance
    model_codes: list[str]
    active_version: int | None
    archived: bool
    updated_at: datetime


class DocumentDetail(DocumentSummary):
    versions: list[DocumentVersionOut]


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=8, ge=1, le=20)
    doc_types: list[DocumentType] | None = None
    model_code: str | None = Field(default=None, pattern=r"^[A-Z]{2}-[A-Z0-9]{3,6}$")
    mode: SearchMode = SearchMode.HYBRID_RERANK


class Citation(BaseModel):
    """Everything needed to show and verify where a passage comes from."""

    document_id: uuid.UUID
    document_reference: str
    document_title: str
    version_number: int
    page_number: int | None
    section: str


class SearchHit(BaseModel):
    chunk_id: uuid.UUID
    rank: int
    content: str
    citation: Citation
    doc_type: DocumentType
    dense_rank: int | None
    keyword_rank: int | None
    fused_score: float | None
    rerank_score: float | None


class SearchResponse(BaseModel):
    query: str
    mode: SearchMode
    embedding_model: str
    reranker_model: str | None
    hits: list[SearchHit]
