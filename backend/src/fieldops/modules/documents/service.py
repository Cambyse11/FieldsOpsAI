"""Document lifecycle: upload, versioning, ingestion, archiving.

Upload validates and parses synchronously (a bad file is rejected with 422 before anything
is stored); chunking, scanning and embedding run afterwards in `ingest_version`, which the
API schedules as a background task and the seed command calls directly.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fieldops.ai.rag.chunking import chunk_document
from fieldops.ai.rag.embeddings import Embedder
from fieldops.ai.rag.inference import run_inference
from fieldops.ai.rag.parsing import InvalidUploadError, parse_document, safe_filename
from fieldops.ai.rag.scanning import scan_text
from fieldops.api.pagination import Page, PageParams
from fieldops.auth.permissions import Clearance, can_read_classification
from fieldops.core.errors import ConflictError, InvalidInputError, NotFoundError
from fieldops.modules.audit.models import ActorType
from fieldops.modules.audit.service import record_audit
from fieldops.modules.documents.enums import DocumentType, IngestionStatus
from fieldops.modules.documents.models import Document, DocumentChunk, DocumentVersion
from fieldops.modules.documents.schemas import (
    DocumentDetail,
    DocumentSummary,
    DocumentVersionOut,
)
from fieldops.modules.users.models import User

log = structlog.get_logger(__name__)
_EMBED_BATCH = 32


@dataclass(frozen=True, slots=True)
class UploadedFile:
    filename: str
    content: bytes


def readable_classifications(clearance: Clearance) -> list[Clearance]:
    return [c for c in Clearance if can_read_classification(clearance, c)]


def embedding_text(title: str, section: str, content: str) -> str:
    """Text actually embedded: the chunk plus its document/section context."""
    return f"{title}\n{section}\n{content}"


# --- reads ------------------------------------------------------------------------------


def _visible(user: User) -> Select[Document]:
    return select(Document).where(
        Document.classification.in_(readable_classifications(user.clearance))
    )


async def _versions(session: AsyncSession, document_id: uuid.UUID) -> list[DocumentVersion]:
    rows = await session.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document_id)
        .order_by(DocumentVersion.version_number.desc())
    )
    return list(rows)


def _summary(document: Document, active_number: int | None) -> DocumentSummary:
    return DocumentSummary(
        id=document.id,
        reference=document.reference,
        title=document.title,
        doc_type=document.doc_type,
        classification=document.classification,
        model_codes=document.model_codes,
        active_version=active_number,
        archived=document.archived_at is not None,
        updated_at=document.updated_at,
    )


def _version_out(version: DocumentVersion, active_id: uuid.UUID | None) -> DocumentVersionOut:
    return DocumentVersionOut(
        id=version.id,
        version_number=version.version_number,
        filename=version.filename,
        mime_type=version.mime_type,
        size_bytes=version.size_bytes,
        sha256=version.sha256,
        ingestion_status=version.ingestion_status,
        ingestion_error=version.ingestion_error,
        chunk_count=version.chunk_count,
        flagged_chunk_count=version.flagged_chunk_count,
        uploaded_at=version.uploaded_at,
        processed_at=version.processed_at,
        is_active=version.id == active_id,
    )


async def list_documents(
    session: AsyncSession,
    user: User,
    page: PageParams,
    *,
    doc_type: DocumentType | None = None,
    model_code: str | None = None,
    include_archived: bool = False,
) -> Page[DocumentSummary]:
    stmt = _visible(user)
    if doc_type is not None:
        stmt = stmt.where(Document.doc_type == doc_type)
    if model_code is not None:
        stmt = stmt.where(Document.model_codes.contains([model_code]))
    if not include_archived:
        stmt = stmt.where(Document.archived_at.is_(None))
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    active = (
        select(DocumentVersion.version_number)
        .where(DocumentVersion.id == Document.active_version_id)
        .scalar_subquery()
    )
    rows = await session.execute(
        stmt.add_columns(active).order_by(Document.reference).limit(page.limit).offset(page.offset)
    )
    items = [_summary(document, number) for document, number in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


async def get_visible(session: AsyncSession, user: User, document_id: uuid.UUID) -> Document:
    """404 (not 403) for documents above the user's clearance: existence is not disclosed."""
    document = await session.scalar(_visible(user).where(Document.id == document_id))
    if document is None:
        raise NotFoundError("Document not found.")
    return document


async def get_document(session: AsyncSession, user: User, document_id: uuid.UUID) -> DocumentDetail:
    document = await get_visible(session, user, document_id)
    versions = await _versions(session, document.id)
    active = next((v for v in versions if v.id == document.active_version_id), None)
    return DocumentDetail(
        **_summary(document, active.version_number if active else None).model_dump(),
        versions=[_version_out(v, document.active_version_id) for v in versions],
    )


# --- writes -----------------------------------------------------------------------------


def _validate(upload: UploadedFile, max_bytes: int) -> tuple[str, str]:
    """Return (safe filename, mime type) or raise 422. Parsing here catches bad files early."""
    try:
        filename = safe_filename(upload.filename)
        parsed = parse_document(filename, upload.content, max_bytes=max_bytes)
    except InvalidUploadError as exc:
        raise InvalidInputError(str(exc)) from exc
    return filename, parsed.format.value


def _check_classification(user: User, classification: Clearance) -> None:
    if not can_read_classification(user.clearance, classification):
        raise InvalidInputError("You cannot classify a document above your own clearance.")


async def _new_version(
    session: AsyncSession,
    document: Document,
    number: int,
    upload: UploadedFile,
    user: User,
    max_bytes: int,
) -> DocumentVersion:
    filename, mime_type = _validate(upload, max_bytes)
    version = DocumentVersion(
        document_id=document.id,
        version_number=number,
        filename=filename,
        mime_type=mime_type,
        size_bytes=len(upload.content),
        sha256=hashlib.sha256(upload.content).hexdigest(),
        content=upload.content,
        ingestion_status=IngestionStatus.PENDING,
        uploaded_by_id=user.id,
        uploaded_at=datetime.now(UTC),
    )
    session.add(version)
    await session.flush()
    return version


async def create_document(
    session: AsyncSession,
    user: User,
    *,
    title: str,
    doc_type: DocumentType,
    classification: Clearance,
    upload: UploadedFile,
    max_bytes: int,
    reference: str | None = None,
    actor_type: ActorType = ActorType.USER,
) -> tuple[Document, DocumentVersion]:
    _check_classification(user, classification)
    reference = reference or f"DOC-{secrets.token_hex(4).upper()}"
    if await session.scalar(select(Document.id).where(Document.reference == reference)):
        raise ConflictError(f"Document reference {reference} already exists.")
    document = Document(
        reference=reference,
        title=title,
        doc_type=doc_type,
        classification=classification,
        model_codes=[],
        created_by_id=user.id,
    )
    session.add(document)
    await session.flush()
    version = await _new_version(session, document, 1, upload, user, max_bytes)
    record_audit(
        session,
        action="document.uploaded",
        actor_type=actor_type,
        actor_user_id=user.id,
        resource_type="document",
        resource_id=reference,
        details={"version": 1, "sha256": version.sha256, "classification": classification},
    )
    return document, version


async def add_version(
    session: AsyncSession,
    user: User,
    document_id: uuid.UUID,
    upload: UploadedFile,
    max_bytes: int,
) -> tuple[Document, DocumentVersion]:
    document = await get_visible(session, user, document_id)
    if document.archived_at is not None:
        raise ConflictError("Archived documents cannot receive new versions.")
    # Row lock: concurrent uploads must not allocate the same version number.
    await session.execute(select(Document.id).where(Document.id == document.id).with_for_update())
    versions = await _versions(session, document.id)
    digest = hashlib.sha256(upload.content).hexdigest()
    if any(v.sha256 == digest for v in versions):
        raise ConflictError("This exact file was already uploaded for this document.")
    number = (versions[0].version_number if versions else 0) + 1
    version = await _new_version(session, document, number, upload, user, max_bytes)
    record_audit(
        session,
        action="document.version_uploaded",
        actor_user_id=user.id,
        resource_type="document",
        resource_id=document.reference,
        details={"version": number, "sha256": digest},
    )
    return document, version


async def archive_document(session: AsyncSession, user: User, document_id: uuid.UUID) -> None:
    document = await get_visible(session, user, document_id)
    if document.archived_at is not None:
        return  # idempotent
    document.archived_at = datetime.now(UTC)
    record_audit(
        session,
        action="document.archived",
        actor_user_id=user.id,
        resource_type="document",
        resource_id=document.reference,
    )


# --- ingestion --------------------------------------------------------------------------


async def ingest_version(
    session_factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    version_id: uuid.UUID,
) -> IngestionStatus:
    """Chunk, scan, embed and store a version; activate it on success.

    Runs in its own sessions so a failure is recorded even though the work is rolled back.
    Error messages stored on the version are generic: details go to the logs only.
    """
    async with session_factory() as session:
        version = await session.get(DocumentVersion, version_id, with_for_update=True)
        if version is None or version.ingestion_status is not IngestionStatus.PENDING:
            return version.ingestion_status if version else IngestionStatus.FAILED
        version.ingestion_status = IngestionStatus.PROCESSING
        await session.commit()

    try:
        async with session_factory() as session, session.begin():
            status = await _ingest(session, embedder, version_id)
    except Exception:
        log.exception("document_ingestion_failed", version_id=str(version_id))
        async with session_factory() as session, session.begin():
            version = await session.get(DocumentVersion, version_id)
            if version is not None:
                version.ingestion_status = IngestionStatus.FAILED
                version.ingestion_error = "Processing failed; see server logs."
                version.processed_at = datetime.now(UTC)
        return IngestionStatus.FAILED
    return status


async def _ingest(
    session: AsyncSession, embedder: Embedder, version_id: uuid.UUID
) -> IngestionStatus:
    version = await session.get(DocumentVersion, version_id, options=[])
    assert version is not None  # noqa: S101 - checked by the caller in the same flow
    document = await session.get(Document, version.document_id)
    assert document is not None  # noqa: S101
    content = await session.scalar(
        select(DocumentVersion.content).where(DocumentVersion.id == version_id)
    )
    parsed = parse_document(version.filename, content or b"", max_bytes=len(content or b"") + 1)
    chunks = chunk_document(parsed)
    scans = [scan_text(c.content) for c in chunks]
    texts = [embedding_text(document.title, c.section, c.content) for c in chunks]
    vectors: list[list[float]] = []
    for start in range(0, len(texts), _EMBED_BATCH):  # CPU-bound: keep the event loop free
        batch = texts[start : start + _EMBED_BATCH]
        vectors.extend(await run_inference(embedder.embed_documents, batch))

    session.add_all(
        DocumentChunk(
            document_version_id=version.id,
            chunk_index=chunk.index,
            page_number=chunk.page_number,
            section=chunk.section[:500],
            content=chunk.content,
            embedding=vector,
            embedding_model=embedder.model_name,
            injection_flagged=scan.injection_flagged,
            scan=scan.as_metadata(),
        )
        for chunk, scan, vector in zip(chunks, scans, vectors, strict=True)
    )
    flagged = sum(scan.injection_flagged for scan in scans)
    version.chunk_count = len(chunks)
    version.flagged_chunk_count = flagged
    version.ingestion_status = IngestionStatus.READY
    version.processed_at = datetime.now(UTC)
    document.active_version_id = version.id
    document.model_codes = sorted({code for scan in scans for code in scan.model_codes})
    record_audit(
        session,
        action="document.ingested",
        actor_type=ActorType.SYSTEM,
        resource_type="document",
        resource_id=document.reference,
        details={
            "version": version.version_number,
            "chunks": len(chunks),
            "flagged_chunks": flagged,
            "embedding_model": embedder.model_name,
        },
    )
    if flagged:
        log.warning(
            "document_chunks_flagged",
            document=document.reference,
            version=version.version_number,
            flagged=flagged,
        )
    return IngestionStatus.READY
