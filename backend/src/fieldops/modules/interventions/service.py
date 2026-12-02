"""Intervention proposals and human approval decisions.

Execution (the field gateway call) is added with the agent in Phase 3; in Phase 1 an
approval moves the intervention to APPROVED and nothing is executed.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import Select, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from fieldops.api.pagination import Page, PageParams
from fieldops.auth.permissions import check_approval
from fieldops.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from fieldops.modules.audit.service import record_audit
from fieldops.modules.equipment.models import Equipment
from fieldops.modules.incidents.enums import IncidentStatus
from fieldops.modules.incidents.models import Incident
from fieldops.modules.interventions.enums import (
    ACTION_RISK,
    ApprovalDecision,
    InterventionStatus,
)
from fieldops.modules.interventions.models import Approval, Intervention
from fieldops.modules.interventions.schemas import (
    ApprovalOut,
    InterventionCreate,
    InterventionDetail,
    InterventionSummary,
)
from fieldops.modules.users.models import User

PROPOSAL_TTL: Final = timedelta(hours=24)
_REFERENCE_LOCK_KEY: Final = 7_100_002


def _base_query() -> Select[Intervention, str, str]:
    return (
        select(Intervention, Incident.reference, Equipment.tag)
        .join(Incident, Intervention.incident_id == Incident.id)
        .join(Equipment, Intervention.equipment_id == Equipment.id)
    )


def _to_summary(intervention: Intervention, incident_ref: str, tag: str) -> InterventionSummary:
    return InterventionSummary(
        reference=intervention.reference,
        incident_reference=incident_ref,
        equipment_tag=tag,
        action_type=intervention.action_type,
        risk_level=intervention.risk_level,
        status=intervention.status,
        requested_at=intervention.requested_at,
    )


async def list_interventions(
    session: AsyncSession, page: PageParams, *, status: InterventionStatus | None = None
) -> Page[InterventionSummary]:
    stmt = _base_query()
    if status is not None:
        stmt = stmt.where(Intervention.status == status)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.execute(
        stmt.order_by(Intervention.requested_at.desc()).limit(page.limit).offset(page.offset)
    )
    items = [_to_summary(*row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


async def _load(
    session: AsyncSession, reference: str, *, for_update: bool = False
) -> tuple[Intervention, str, str]:
    stmt = _base_query().where(Intervention.reference == reference)
    if for_update:
        stmt = stmt.with_for_update(of=Intervention)
    row = (await session.execute(stmt)).first()
    if row is None:
        raise NotFoundError(f"Intervention {reference} does not exist.")
    return row


async def get_detail(session: AsyncSession, reference: str) -> InterventionDetail:
    intervention, incident_ref, tag = await _load(session, reference)
    requester = await session.scalar(
        select(User.full_name).where(User.id == intervention.requested_by_id)
    )
    decider = aliased(User)
    approval_row = (
        await session.execute(
            select(Approval, decider.full_name)
            .join(decider, Approval.decided_by_id == decider.id)
            .where(Approval.intervention_id == intervention.id)
        )
    ).first()
    approval = None
    if approval_row is not None:
        record, name = approval_row
        approval = ApprovalOut(
            decided_by=name,
            decision=record.decision,
            comment=record.comment,
            decided_at=record.decided_at,
        )
    return InterventionDetail(
        **_to_summary(intervention, incident_ref, tag).model_dump(),
        rationale=intervention.rationale,
        requested_by=requester or "unknown",
        expires_at=intervention.expires_at,
        executed_at=intervention.executed_at,
        approval=approval,
    )


async def _next_reference(session: AsyncSession, year: int) -> str:
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _REFERENCE_LOCK_KEY})
    prefix = f"INT-{year}-"
    last = await session.scalar(
        select(func.max(Intervention.reference)).where(Intervention.reference.startswith(prefix))
    )
    number = int(last.removeprefix(prefix)) + 1 if last else 1
    return f"{prefix}{number:04d}"


async def propose(
    session: AsyncSession, payload: InterventionCreate, requester: User
) -> InterventionDetail:
    incident = await session.scalar(
        select(Incident).where(Incident.reference == payload.incident_reference)
    )
    if incident is None:
        raise NotFoundError(f"Incident {payload.incident_reference} does not exist.")
    if incident.status in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED):
        raise ConflictError("Interventions can only be proposed for unresolved incidents.")
    now = datetime.now(UTC)
    intervention = Intervention(
        reference=await _next_reference(session, now.year),
        incident_id=incident.id,
        equipment_id=incident.equipment_id,
        action_type=payload.action_type,
        risk_level=ACTION_RISK[payload.action_type],
        status=InterventionStatus.PENDING_APPROVAL,
        rationale=payload.rationale,
        proposal={},
        idempotency_key=uuid.uuid4().hex,
        requested_by_id=requester.id,
        requested_at=now,
        expires_at=now + PROPOSAL_TTL,
    )
    session.add(intervention)
    record_audit(
        session,
        action="intervention.proposed",
        actor_user_id=requester.id,
        resource_type="intervention",
        resource_id=intervention.reference,
        details={"action_type": payload.action_type.value, "risk": intervention.risk_level.value},
    )
    await session.commit()
    return await get_detail(session, intervention.reference)


async def decide(
    session: AsyncSession,
    reference: str,
    *,
    decision: ApprovalDecision,
    comment: str,
    approver: User,
    idempotency_key: str,
) -> InterventionDetail:
    # Replay of an identical request: return the recorded outcome, change nothing.
    previous = await session.scalar(
        select(Approval).where(Approval.idempotency_key == idempotency_key)
    )
    if previous is not None:
        same_request = previous.decided_by_id == approver.id and previous.decision is decision
        intervention_id = await session.scalar(
            select(Intervention.id).where(Intervention.reference == reference)
        )
        if not same_request or previous.intervention_id != intervention_id:
            raise ConflictError("Idempotency-Key was already used for a different request.")
        return await get_detail(session, reference)

    intervention, _, _ = await _load(session, reference, for_update=True)
    requester_id = intervention.requested_by_id
    denial = check_approval(
        approver_id=approver.id,
        approver_role=approver.role,
        requester_id=requester_id,
        risk_level=intervention.risk_level,
    )
    if denial is not None:
        record_audit(
            session,
            action="intervention.decision_denied",
            actor_user_id=approver.id,
            resource_type="intervention",
            resource_id=reference,
            details={"reason": denial.value},
        )
        await session.commit()
        raise PermissionDeniedError(
            "You are not allowed to decide on this intervention.", extra={"reason": denial.value}
        )

    now = datetime.now(UTC)
    if intervention.status is InterventionStatus.PENDING_APPROVAL and (
        intervention.expires_at is not None and intervention.expires_at <= now
    ):
        intervention.status = InterventionStatus.EXPIRED
        await session.commit()
    if intervention.status is not InterventionStatus.PENDING_APPROVAL:
        raise ConflictError(
            f"Intervention is {intervention.status}, not pending approval.",
            extra={"current_status": intervention.status.value},
        )

    session.add(
        Approval(
            intervention_id=intervention.id,
            decided_by_id=approver.id,
            decision=decision,
            comment=comment,
            decided_at=now,
            idempotency_key=idempotency_key,
        )
    )
    intervention.status = (
        InterventionStatus.APPROVED
        if decision is ApprovalDecision.APPROVED
        else InterventionStatus.REJECTED
    )
    record_audit(
        session,
        action=f"intervention.{decision.value.lower()}",
        actor_user_id=approver.id,
        resource_type="intervention",
        resource_id=reference,
        details={"risk": intervention.risk_level.value},
    )
    await session.commit()
    return await get_detail(session, reference)
