"""Intervention proposals, human approval decisions and idempotent execution.

State machine: PENDING_APPROVAL -> APPROVED | REJECTED | EXPIRED; APPROVED -> EXECUTING ->
EXECUTED | FAILED. Only an APPROVED intervention can be executed, and the database record
(not the agent) is what authorizes execution.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Protocol

from sqlalchemy import Select, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from fieldops.api.pagination import Page, PageParams
from fieldops.auth.permissions import check_approval
from fieldops.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from fieldops.modules.audit.models import ActorType
from fieldops.modules.audit.service import record_audit
from fieldops.modules.equipment.models import Equipment
from fieldops.modules.incidents.enums import IncidentStatus
from fieldops.modules.incidents.models import Incident
from fieldops.modules.interventions.enums import (
    ACTION_RISK,
    ActionType,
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
        requested_by_id=intervention.requested_by_id,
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
        agent_run_id=intervention.agent_run_id,
        execution_result=intervention.execution_result,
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
    session: AsyncSession,
    payload: InterventionCreate,
    requester: User,
    *,
    actor_type: ActorType = ActorType.USER,
    agent_run_id: uuid.UUID | None = None,
    proposal: dict[str, Any] | None = None,
    ttl: timedelta = PROPOSAL_TTL,
) -> InterventionDetail:
    """Create a PENDING_APPROVAL intervention.

    When the agent proposes, `requester` is the user who started the run (so they cannot
    approve their own request) and the audit entry records the AGENT as actor.
    """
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
        proposal=proposal or {},
        agent_run_id=agent_run_id,
        idempotency_key=uuid.uuid4().hex,
        requested_by_id=requester.id,
        requested_at=now,
        expires_at=now + ttl,
    )
    session.add(intervention)
    details: dict[str, Any] = {
        "action_type": payload.action_type.value,
        "risk": intervention.risk_level.value,
    }
    if agent_run_id is not None:
        details["agent_run_id"] = str(agent_run_id)
    record_audit(
        session,
        action="intervention.proposed",
        actor_type=actor_type,
        actor_user_id=requester.id,
        resource_type="intervention",
        resource_id=intervention.reference,
        details=details,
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


# -- execution -----------------------------------------------------------------------------
class GatewayResult(Protocol):
    @property
    def ok(self) -> bool: ...

    @property
    def detail(self) -> str: ...


class FieldGateway(Protocol):
    """Whatever performs the action in the field. Must deduplicate on `idempotency_key`."""

    async def execute(
        self, *, idempotency_key: str, action_type: ActionType, equipment_tag: str
    ) -> GatewayResult: ...


async def get_status(session: AsyncSession, reference: str) -> InterventionStatus:
    """Current status; a pending proposal past its expiry becomes EXPIRED."""
    intervention, _, _ = await _load(session, reference, for_update=True)
    now = datetime.now(UTC)
    if (
        intervention.status is InterventionStatus.PENDING_APPROVAL
        and intervention.expires_at is not None
        and intervention.expires_at <= now
    ):
        intervention.status = InterventionStatus.EXPIRED
        record_audit(
            session,
            action="intervention.expired",
            actor_type=ActorType.SYSTEM,
            resource_type="intervention",
            resource_id=reference,
        )
    status = intervention.status
    await session.commit()
    return status


async def execute_approved(
    session: AsyncSession,
    reference: str,
    gateway: FieldGateway,
    *,
    actor_user_id: uuid.UUID | None,
) -> InterventionDetail:
    """Execute an APPROVED intervention exactly once.

    1. Lock the row; EXECUTED / FAILED: return the recorded outcome (replay, no new call).
    2. APPROVED -> EXECUTING is committed *before* the gateway call.
    3. The gateway receives the intervention's idempotency key, so a retry after a crash
       between steps 2 and 4 (status still EXECUTING) cannot act twice in the field.
    4. EXECUTED / FAILED with the gateway's answer.
    """
    intervention, _, tag = await _load(session, reference, for_update=True)
    if intervention.status in (InterventionStatus.EXECUTED, InterventionStatus.FAILED):
        await session.commit()
        return await get_detail(session, reference)
    if intervention.status not in (InterventionStatus.APPROVED, InterventionStatus.EXECUTING):
        status = intervention.status
        await session.commit()
        raise ConflictError(
            f"Intervention is {status}, not approved.",
            extra={"current_status": status.value},
        )
    intervention.status = InterventionStatus.EXECUTING
    key, action_type = intervention.idempotency_key, intervention.action_type
    await session.commit()

    try:
        result = await gateway.execute(
            idempotency_key=key, action_type=action_type, equipment_tag=tag
        )
        ok, detail = result.ok, result.detail
    except Exception as exc:  # the outcome must be recorded whatever the gateway does
        ok, detail = False, f"Gateway error: {type(exc).__name__}"

    intervention, _, _ = await _load(session, reference, for_update=True)
    intervention.status = InterventionStatus.EXECUTED if ok else InterventionStatus.FAILED
    intervention.executed_at = datetime.now(UTC) if ok else None
    intervention.execution_result = {"ok": ok, "detail": detail, "simulated": True}
    record_audit(
        session,
        action="intervention.executed" if ok else "intervention.execution_failed",
        actor_type=ActorType.AGENT,
        actor_user_id=actor_user_id,
        resource_type="intervention",
        resource_id=reference,
        details={"detail": detail[:500]},
    )
    await session.commit()
    return await get_detail(session, reference)
