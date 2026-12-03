import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status

from fieldops.api.deps import (
    EmbedderDep,
    RerankerDep,
    SessionDep,
    SessionFactoryDep,
    SettingsDep,
)
from fieldops.api.pagination import Page, PageParams, page_params
from fieldops.auth.dependencies import require
from fieldops.auth.permissions import Clearance, Permission
from fieldops.core.errors import InvalidInputError
from fieldops.modules.audit.service import record_audit
from fieldops.modules.documents import search as search_service
from fieldops.modules.documents import service
from fieldops.modules.documents.enums import DocumentType
from fieldops.modules.documents.schemas import (
    DocumentDetail,
    DocumentSummary,
    SearchRequest,
    SearchResponse,
)
from fieldops.modules.users.models import User

router = APIRouter(tags=["documents"])

Reader = Annotated[User, Depends(require(Permission.DOCUMENTS_READ))]
Uploader = Annotated[User, Depends(require(Permission.DOCUMENTS_UPLOAD))]
Manager = Annotated[User, Depends(require(Permission.DOCUMENTS_MANAGE))]
UploadField = Annotated[UploadFile, File()]


async def _read_upload(file: UploadFile, max_bytes: int) -> service.UploadedFile:
    content = await file.read(max_bytes + 1)  # never reads more than the limit + 1 byte
    if len(content) > max_bytes:
        raise InvalidInputError(f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit.")
    return service.UploadedFile(filename=file.filename or "", content=content)


@router.get("/documents", response_model=Page[DocumentSummary])
async def list_documents(
    user: Reader,
    session: SessionDep,
    page: Annotated[PageParams, Depends(page_params)],
    type: DocumentType | None = None,
    model: Annotated[str | None, Query(pattern=r"^[A-Z]{2}-[A-Z0-9]{3,6}$")] = None,
) -> Page[DocumentSummary]:
    return await service.list_documents(session, user, page, doc_type=type, model_code=model)


@router.post("/documents", response_model=DocumentDetail, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    user: Uploader,
    session: SessionDep,
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
    embedder: EmbedderDep,
    background: BackgroundTasks,
    file: UploadField,
    title: Annotated[str, Form(min_length=3, max_length=200)],
    doc_type: Annotated[DocumentType, Form()],
    classification: Annotated[Clearance, Form()] = Clearance.INTERNAL,
    reference: Annotated[str | None, Form(pattern=r"^[A-Z][A-Z0-9-]{2,39}$")] = None,
) -> DocumentDetail:
    """Accepted for processing: poll the document until its version is READY or FAILED."""
    upload = await _read_upload(file, settings.max_upload_bytes)
    document, version = await service.create_document(
        session,
        user,
        title=title,
        doc_type=doc_type,
        classification=classification,
        upload=upload,
        max_bytes=settings.max_upload_bytes,
        reference=reference,
    )
    await session.commit()
    background.add_task(service.ingest_version, session_factory, embedder, version.id)
    return await service.get_document(session, user, document.id)


@router.get("/documents/{document_id}", response_model=DocumentDetail)
async def get_document(document_id: uuid.UUID, user: Reader, session: SessionDep) -> DocumentDetail:
    return await service.get_document(session, user, document_id)


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentDetail,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_version(
    document_id: uuid.UUID,
    user: Uploader,
    session: SessionDep,
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
    embedder: EmbedderDep,
    background: BackgroundTasks,
    file: UploadField,
) -> DocumentDetail:
    upload = await _read_upload(file, settings.max_upload_bytes)
    _, version = await service.add_version(
        session, user, document_id, upload, settings.max_upload_bytes
    )
    await session.commit()
    background.add_task(service.ingest_version, session_factory, embedder, version.id)
    return await service.get_document(session, user, document_id)


@router.post("/documents/{document_id}/archive", status_code=status.HTTP_204_NO_CONTENT)
async def archive_document(document_id: uuid.UUID, user: Manager, session: SessionDep) -> None:
    await service.archive_document(session, user, document_id)
    await session.commit()


@router.post("/search", response_model=SearchResponse)
async def search_documents(
    payload: SearchRequest,
    user: Reader,
    session: SessionDep,
    embedder: EmbedderDep,
    reranker: RerankerDep,
) -> SearchResponse:
    filters = search_service.SearchFilters(
        clearance=user.clearance,
        doc_types=tuple(payload.doc_types or ()),
        model_code=payload.model_code,
    )
    hits = await search_service.search(
        session,
        payload.query,
        filters,
        embedder=embedder,
        reranker=reranker,
        mode=payload.mode,
        top_k=payload.top_k,
    )
    # Who searched for what is audited (query truncated); results are not copied.
    record_audit(
        session,
        action="documents.searched",
        actor_user_id=user.id,
        resource_type="search",
        details={"query": payload.query[:200], "mode": payload.mode, "hits": len(hits)},
    )
    await session.commit()
    return SearchResponse(
        query=payload.query,
        mode=payload.mode,
        embedding_model=embedder.model_name,
        reranker_model=reranker.model_name if reranker else None,
        hits=hits,
    )
