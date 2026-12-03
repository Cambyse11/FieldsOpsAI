"""documents and retrieval

Documents, versions and chunks with a pgvector embedding (HNSW, cosine) and a generated
tsvector (GIN) for hybrid retrieval. The embedding dimension is part of the schema: a model
with another dimension needs a new migration and a re-embedding job.

Revision ID: 87cf1b8591cf
Revises: 96b44146104e
Create Date: 2026-12-03 12:02:56.779900

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "87cf1b8591cf"
down_revision: str | Sequence[str] | None = "96b44146104e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIMENSION = 384  # frozen here on purpose: migrations must not follow code changes


def upgrade() -> None:
    # Needs a role allowed to create the extension (the Docker image's owner role is).
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "documents",
        sa.Column("reference", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column(
            "doc_type",
            sa.Enum("MANUAL", "PROCEDURE", "TROUBLESHOOTING", "BULLETIN", name="document_type"),
            nullable=False,
        ),
        sa.Column(
            "classification",
            # Shared with users.clearance: the type already exists.
            postgresql.ENUM("INTERNAL", "RESTRICTED", name="clearance_level", create_type=False),
            nullable=False,
        ),
        sa.Column("model_codes", postgresql.ARRAY(sa.String(length=20)), nullable=False),
        sa.Column("active_version_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_documents_created_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("reference", name=op.f("uq_documents_reference")),
    )
    op.create_index(
        op.f("ix_documents_classification"), "documents", ["classification"], unique=False
    )
    op.create_index(
        "ix_documents_model_codes", "documents", ["model_codes"], postgresql_using="gin"
    )

    op.create_table(
        "document_versions",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=200), nullable=False),
        sa.Column("mime_type", sa.String(length=40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column(
            "ingestion_status",
            sa.Enum("PENDING", "PROCESSING", "READY", "FAILED", name="ingestion_status"),
            nullable=False,
        ),
        sa.Column("ingestion_error", sa.String(length=300), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("flagged_chunk_count", sa.Integer(), nullable=False),
        sa.Column("uploaded_by_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_versions_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by_id"], ["users.id"], name=op.f("fk_document_versions_uploaded_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_versions")),
        sa.UniqueConstraint(
            "document_id", "version_number", name=op.f("uq_document_versions_document_id")
        ),
    )
    op.create_index(op.f("ix_document_versions_document_id"), "document_versions", ["document_id"])
    # Circular reference documents <-> versions: added once both tables exist.
    op.create_foreign_key(
        op.f("fk_documents_active_version_id_document_versions"),
        "documents",
        "document_versions",
        ["active_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "document_chunks",
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("section", sa.String(length=500), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(EMBEDDING_DIMENSION), nullable=False),
        sa.Column("embedding_model", sa.String(length=100), nullable=False),
        sa.Column(
            "content_tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', section || ' ' || content)", persisted=True),
            nullable=False,
        ),
        sa.Column("injection_flagged", sa.Boolean(), nullable=False),
        sa.Column("scan", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_version_id"],
            ["document_versions.id"],
            name=op.f("fk_document_chunks_document_version_id_document_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_chunks")),
        sa.UniqueConstraint(
            "document_version_id",
            "chunk_index",
            name=op.f("uq_document_chunks_document_version_id"),
        ),
    )
    op.create_index(
        "ix_document_chunks_content_tsv", "document_chunks", ["content_tsv"], postgresql_using="gin"
    )
    op.create_index(
        op.f("ix_document_chunks_document_version_id"), "document_chunks", ["document_version_id"]
    )
    op.create_index(
        "ix_document_chunks_embedding_hnsw",
        "document_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_table("document_chunks")
    op.drop_constraint(
        op.f("fk_documents_active_version_id_document_versions"), "documents", type_="foreignkey"
    )
    op.drop_table("document_versions")
    op.drop_table("documents")
    op.execute("DROP TYPE ingestion_status")
    op.execute("DROP TYPE document_type")
    # The `vector` extension is left installed: other databases objects may use it.
