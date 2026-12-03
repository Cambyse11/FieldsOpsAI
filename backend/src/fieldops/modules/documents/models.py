import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Computed,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, deferred, mapped_column

from fieldops.ai.rag.embeddings import EMBEDDING_DIMENSION
from fieldops.auth.permissions import Clearance
from fieldops.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from fieldops.modules.documents.enums import DocumentType, IngestionStatus


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Logical document. Content lives in versions; only the active version is searched."""

    __tablename__ = "documents"

    reference: Mapped[str] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    doc_type: Mapped[DocumentType] = mapped_column(pg_enum(DocumentType, "document_type"))
    # Reuses the users' clearance enum: a user reads documents at or below their clearance.
    classification: Mapped[Clearance] = mapped_column(
        pg_enum(Clearance, "clearance_level"), index=True
    )
    # Equipment model codes found in the active version, for "documents for this device".
    model_codes: Mapped[list[str]] = mapped_column(ARRAY(String(20)), default=list)
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_versions.id", use_alter=True, ondelete="SET NULL")
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    archived_at: Mapped[datetime | None]

    __table_args__ = (Index("ix_documents_model_codes", "model_codes", postgresql_using="gin"),)


class DocumentVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version_number"),)

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    version_number: Mapped[int]
    filename: Mapped[str] = mapped_column(String(200))
    mime_type: Mapped[str] = mapped_column(String(40))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    # Original upload, kept so a version can be re-ingested (e.g. new embedding model).
    # Bounded by MAX_UPLOAD_BYTES; object storage would replace this at scale.
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    ingestion_status: Mapped[IngestionStatus] = mapped_column(
        pg_enum(IngestionStatus, "ingestion_status")
    )
    ingestion_error: Mapped[str | None] = mapped_column(String(300))
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    flagged_chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime]
    processed_at: Mapped[datetime | None]


class DocumentChunk(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_version_id", "chunk_index"),
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_document_chunks_content_tsv", "content_tsv", postgresql_using="gin"),
    )

    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), index=True
    )
    chunk_index: Mapped[int]
    page_number: Mapped[int | None]
    section: Mapped[str] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSION))
    embedding_model: Mapped[str] = mapped_column(String(100))
    # Keyword index over section path + text. 'english' config: stemming, stop words.
    content_tsv: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', section || ' ' || content)", persisted=True),
    )
    injection_flagged: Mapped[bool] = mapped_column(default=False)
    # Scanner output: injection rules hit, error/model codes, firmware versions.
    scan: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
