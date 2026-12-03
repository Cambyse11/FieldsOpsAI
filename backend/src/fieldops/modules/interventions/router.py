from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request, status

from fieldops.api.deps import SessionDep
from fieldops.api.pagination import Page, PageParams, page_params
from fieldops.auth.dependencies import require
from fieldops.auth.permissions import Permission
from fieldops.modules.interventions import service
from fieldops.modules.interventions.enums import ApprovalDecision, InterventionStatus
from fieldops.modules.interventions.schemas import (
    DecisionRequest,
    InterventionCreate,
    InterventionDetail,
    InterventionSummary,
)
from fieldops.modules.users.models import User

router = APIRouter(prefix="/interventions", tags=["interventions"])


async def _wake_agent(request: Request, detail: InterventionDetail) -> None:
    """A decision on an agent proposal resumes the run that waits for it (in background)."""
    if detail.agent_run_id is None:
        return
    from fieldops.modules.agent.deps import get_run_manager

    runs = await get_run_manager(request)
    await runs.resume_after_decision(detail.agent_run_id)


Reference = Annotated[str, Path(pattern=r"^INT-\d{4}-\d{4,6}$")]
Reader = Annotated[User, Depends(require(Permission.INTERVENTIONS_READ))]
Approver = Annotated[User, Depends(require(Permission.INTERVENTIONS_APPROVE))]
IdempotencyKey = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$"),
]


@router.get("", response_model=Page[InterventionSummary])
async def list_interventions(
    _: Reader,
    session: SessionDep,
    page: Annotated[PageParams, Depends(page_params)],
    status: InterventionStatus | None = None,
) -> Page[InterventionSummary]:
    return await service.list_interventions(session, page, status=status)


@router.post("", response_model=InterventionDetail, status_code=status.HTTP_201_CREATED)
async def propose_intervention(
    payload: InterventionCreate,
    user: Annotated[User, Depends(require(Permission.INTERVENTIONS_PROPOSE))],
    session: SessionDep,
) -> InterventionDetail:
    return await service.propose(session, payload, user)


@router.get("/{reference}", response_model=InterventionDetail)
async def get_intervention(
    reference: Reference, _: Reader, session: SessionDep
) -> InterventionDetail:
    return await service.get_detail(session, reference)


@router.post("/{reference}/approve", response_model=InterventionDetail)
async def approve(
    reference: Reference,
    payload: DecisionRequest,
    request: Request,
    user: Approver,
    session: SessionDep,
    idempotency_key: IdempotencyKey,
) -> InterventionDetail:
    detail = await service.decide(
        session,
        reference,
        decision=ApprovalDecision.APPROVED,
        comment=payload.comment,
        approver=user,
        idempotency_key=idempotency_key,
    )
    await _wake_agent(request, detail)
    return detail


@router.post("/{reference}/reject", response_model=InterventionDetail)
async def reject(
    reference: Reference,
    payload: DecisionRequest,
    request: Request,
    user: Approver,
    session: SessionDep,
    idempotency_key: IdempotencyKey,
) -> InterventionDetail:
    detail = await service.decide(
        session,
        reference,
        decision=ApprovalDecision.REJECTED,
        comment=payload.comment,
        approver=user,
        idempotency_key=idempotency_key,
    )
    await _wake_agent(request, detail)
    return detail
