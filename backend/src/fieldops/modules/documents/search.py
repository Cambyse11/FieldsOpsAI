"""Hybrid retrieval (ADR-0007): dense + keyword in SQL, RRF fusion, cross-encoder rerank.

Permission and metadata filters are part of every SQL query, so passages above the user's
clearance, from archived documents, from inactive versions, or flagged by the injection
scanner never leave the database.
"""

import uuid
from dataclasses import dataclass
from typing import Final

from sqlalchemy import ColumnElement, Select, Text, and_, cast, func, literal_column, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from fieldops.ai.rag.embeddings import Embedder
from fieldops.ai.rag.inference import run_inference
from fieldops.ai.rag.ranking import Reranker, reciprocal_rank_fusion
from fieldops.auth.permissions import Clearance
from fieldops.modules.documents.enums import DocumentType, SearchMode
from fieldops.modules.documents.models import Document, DocumentChunk, DocumentVersion
from fieldops.modules.documents.schemas import Citation, SearchHit
from fieldops.modules.documents.service import readable_classifications

CANDIDATES: Final = 30  # per retriever, and the reranker's input size
_ENGLISH: ColumnElement[str] = literal_column("'english'::regconfig")


@dataclass(frozen=True, slots=True)
class SearchFilters:
    clearance: Clearance
    doc_types: tuple[DocumentType, ...] = ()
    model_code: str | None = None


def _candidates(filters: SearchFilters) -> Select[uuid.UUID]:
    """Chunk ids the user may see. Only the active version of each document is searchable."""
    conditions: list[ColumnElement[bool]] = [
        Document.classification.in_(readable_classifications(filters.clearance)),
        Document.archived_at.is_(None),
        DocumentChunk.injection_flagged.is_(False),
    ]
    if filters.doc_types:
        conditions.append(Document.doc_type.in_(filters.doc_types))
    if filters.model_code:
        conditions.append(Document.model_codes.contains([filters.model_code]))
    return (
        select(DocumentChunk.id)
        .join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id)
        .join(
            Document,
            and_(
                Document.id == DocumentVersion.document_id,
                Document.active_version_id == DocumentVersion.id,
            ),
        )
        .where(*conditions)
    )


def _or_tsquery(query: str) -> ColumnElement[str]:
    """plainto_tsquery ANDs every term, which misses most natural-language questions; its
    normalised output is re-joined with OR, and ts_rank_cd then rewards chunks matching more
    (and closer) terms."""
    plain = cast(func.plainto_tsquery(_ENGLISH, query), Text)
    return cast(func.replace(plain, " & ", " | "), TSQUERY)


async def dense_ids(
    session: AsyncSession, vector: list[float], filters: SearchFilters, limit: int = CANDIDATES
) -> list[uuid.UUID]:
    stmt = (
        _candidates(filters)
        .order_by(DocumentChunk.embedding.cosine_distance(vector), DocumentChunk.id)
        .limit(limit)
    )
    return list(await session.scalars(stmt))


async def keyword_ids(
    session: AsyncSession, query: str, filters: SearchFilters, limit: int = CANDIDATES
) -> list[uuid.UUID]:
    tsquery = _or_tsquery(query)
    stmt = (
        _candidates(filters)
        .where(DocumentChunk.content_tsv.op("@@")(tsquery))
        .order_by(func.ts_rank_cd(DocumentChunk.content_tsv, tsquery).desc(), DocumentChunk.id)
        .limit(limit)
    )
    return list(await session.scalars(stmt))


@dataclass(frozen=True, slots=True)
class _Row:
    chunk: DocumentChunk
    document: Document
    version_number: int


async def _load(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, _Row]:
    if not ids:
        return {}
    rows = await session.execute(
        select(DocumentChunk, Document, DocumentVersion.version_number)
        .join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(DocumentChunk.id.in_(ids))
    )
    return {chunk.id: _Row(chunk, document, number) for chunk, document, number in rows}


async def search(
    session: AsyncSession,
    query: str,
    filters: SearchFilters,
    *,
    embedder: Embedder,
    reranker: Reranker | None,
    mode: SearchMode = SearchMode.HYBRID_RERANK,
    top_k: int = 8,
) -> list[SearchHit]:
    dense: list[uuid.UUID] = []
    keyword: list[uuid.UUID] = []
    if mode is not SearchMode.KEYWORD:
        vector = await run_inference(embedder.embed_query, query)
        dense = await dense_ids(session, vector, filters)
    if mode is not SearchMode.DENSE:
        keyword = await keyword_ids(session, query, filters)

    fused = reciprocal_rank_fusion([r for r in (dense, keyword) if r])
    fused_scores = dict(fused)
    ordered = [chunk_id for chunk_id, _ in fused]
    rows = await _load(session, ordered[:CANDIDATES])

    rerank_scores: dict[uuid.UUID, float] = {}
    if mode is SearchMode.HYBRID_RERANK and reranker is not None and rows:
        candidates = [i for i in ordered if i in rows]
        passages = [f"{rows[i].chunk.section}\n{rows[i].chunk.content}" for i in candidates]
        scores = await run_inference(reranker.score, query, passages)
        rerank_scores = dict(zip(candidates, scores, strict=True))
        ordered = sorted(candidates, key=lambda i: -rerank_scores[i])

    dense_rank = {chunk_id: rank for rank, chunk_id in enumerate(dense, start=1)}
    keyword_rank = {chunk_id: rank for rank, chunk_id in enumerate(keyword, start=1)}
    hits: list[SearchHit] = []
    for chunk_id in ordered:
        row = rows.get(chunk_id)
        if row is None:
            continue
        hits.append(
            SearchHit(
                chunk_id=chunk_id,
                rank=len(hits) + 1,
                content=row.chunk.content,
                doc_type=row.document.doc_type,
                citation=Citation(
                    document_id=row.document.id,
                    document_reference=row.document.reference,
                    document_title=row.document.title,
                    version_number=row.version_number,
                    page_number=row.chunk.page_number,
                    section=row.chunk.section,
                ),
                dense_rank=dense_rank.get(chunk_id),
                keyword_rank=keyword_rank.get(chunk_id),
                fused_score=fused_scores.get(chunk_id) if mode is not SearchMode.DENSE else None,
                rerank_score=rerank_scores.get(chunk_id),
            )
        )
        if len(hits) == top_k:
            break
    return hits
