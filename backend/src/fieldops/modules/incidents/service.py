from datetime import UTC, datetime
from typing import Final

from sqlalchemy import Select, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from fieldops.api.pagination import Page, PageParams
from fieldops.core.errors import ConflictError, NotFoundError
from fieldops.modules.audit.service import record_audit
from fieldops.modules.equipment.models import Equipment
from fieldops.modules.equipment.service import escape_like, get_by_tag
from fieldops.modules.incidents.enums import IncidentStatus, IncidentType, Severity
from fieldops.modules.incidents.models import Incident
from fieldops.modules.incidents.schemas import (
    IncidentCreate,
    IncidentDetail,
    IncidentSummary,
    IncidentUpdate,
)
from fieldops.modules.users.models import User

ALLOWED_TRANSITIONS: Final[dict[IncidentStatus, frozenset[IncidentStatus]]] = {
    IncidentStatus.OPEN: frozenset({IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED}),
    IncidentStatus.INVESTIGATING: frozenset({IncidentStatus.OPEN, IncidentStatus.RESOLVED}),
    IncidentStatus.RESOLVED: frozenset({IncidentStatus.CLOSED, IncidentStatus.INVESTIGATING}),
    IncidentStatus.CLOSED: frozenset(),
}
# Serializes reference allocation (INC-YYYY-NNNN) across concurrent requests.
_REFERENCE_LOCK_KEY: Final = 7_100_001


def _base_query() -> Select[Incident, str]:
    return select(Incident, Equipment.tag).join(Equipment, Incident.equipment_id == Equipment.id)


def _to_summary(incident: Incident, tag: str) -> IncidentSummary:
    return IncidentSummary(
        reference=incident.reference,
        equipment_tag=tag,
        type=incident.type,
        severity=incident.severity,
        status=incident.status,
        opened_at=incident.opened_at,
        resolved_at=incident.resolved_at,
    )


async def list_incidents(
    session: AsyncSession,
    page: PageParams,
    *,
    status: IncidentStatus | None = None,
    severity: Severity | None = None,
    incident_type: IncidentType | None = None,
    equipment_tag: str | None = None,
    query: str | None = None,
) -> Page[IncidentSummary]:
    stmt = _base_query()
    if status is not None:
        stmt = stmt.where(Incident.status == status)
    if severity is not None:
        stmt = stmt.where(Incident.severity == severity)
    if incident_type is not None:
        stmt = stmt.where(Incident.type == incident_type)
    if equipment_tag is not None:
        stmt = stmt.where(Equipment.tag == equipment_tag)
    if query:
        stmt = stmt.where(Incident.description.ilike(f"%{escape_like(query)}%", escape="\\"))
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.execute(
        stmt.order_by(Incident.opened_at.desc()).limit(page.limit).offset(page.offset)
    )
    items = [_to_summary(*row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


async def _load(session: AsyncSession, reference: str) -> tuple[Incident, str]:
    row = (await session.execute(_base_query().where(Incident.reference == reference))).first()
    if row is None:
        raise NotFoundError(f"Incident {reference} does not exist.")
    return row


async def get_detail(session: AsyncSession, reference: str) -> IncidentDetail:
    incident, tag = await _load(session, reference)
    reporter = await session.scalar(
        select(User.full_name).where(User.id == incident.reported_by_id)
    )
    return IncidentDetail(
        **_to_summary(incident, tag).model_dump(),
        description=incident.description,
        root_cause=incident.root_cause,
        resolution=incident.resolution,
        reported_by=reporter or "unknown",
    )


async def _next_reference(session: AsyncSession, year: int) -> str:
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _REFERENCE_LOCK_KEY})
    prefix = f"INC-{year}-"
    last = await session.scalar(
        select(func.max(Incident.reference)).where(Incident.reference.startswith(prefix))
    )
    number = int(last.removeprefix(prefix)) + 1 if last else 1
    return f"{prefix}{number:04d}"


async def create_incident(
    session: AsyncSession, payload: IncidentCreate, reporter: User
) -> IncidentDetail:
    equipment = await get_by_tag(session, payload.equipment_tag)
    now = datetime.now(UTC)
    incident = Incident(
        reference=await _next_reference(session, now.year),
        equipment_id=equipment.id,
        type=payload.type,
        severity=payload.severity,
        status=IncidentStatus.OPEN,
        description=payload.description,
        reported_by_id=reporter.id,
        opened_at=now,
    )
    session.add(incident)
    record_audit(
        session,
        action="incident.created",
        actor_user_id=reporter.id,
        resource_type="incident",
        resource_id=incident.reference,
    )
    await session.commit()
    return await get_detail(session, incident.reference)


async def update_incident(
    session: AsyncSession, reference: str, payload: IncidentUpdate, actor: User
) -> IncidentDetail:
    incident, _ = await _load(session, reference)
    if payload.status not in ALLOWED_TRANSITIONS[incident.status]:
        raise ConflictError(
            f"Cannot move incident from {incident.status} to {payload.status}.",
            extra={"current_status": incident.status.value},
        )
    previous = incident.status
    incident.status = payload.status
    if payload.status is IncidentStatus.RESOLVED:
        incident.root_cause = payload.root_cause
        incident.resolution = payload.resolution
        incident.resolved_at = datetime.now(UTC)
    elif payload.status in (IncidentStatus.OPEN, IncidentStatus.INVESTIGATING):
        incident.resolved_at = None
    record_audit(
        session,
        action="incident.status_changed",
        actor_user_id=actor.id,
        resource_type="incident",
        resource_id=reference,
        details={"from": previous.value, "to": payload.status.value},
    )
    await session.commit()
    return await get_detail(session, reference)


_ACTIVE: Final = (IncidentStatus.OPEN, IncidentStatus.INVESTIGATING)


async def equipment_of(session: AsyncSession, reference: str) -> tuple[str | None, bool]:
    """(equipment tag, incident still open or investigating) for an incident reference."""
    row = (
        await session.execute(
            select(Equipment.tag, Incident.status)
            .join(Incident, Incident.equipment_id == Equipment.id)
            .where(Incident.reference == reference)
        )
    ).first()
    if row is None:
        return None, False
    return row[0], row[1] in _ACTIVE


async def latest_active_reference(session: AsyncSession, tag: str) -> str | None:
    """Reference of the most recent open or investigating incident on `tag`."""
    return await session.scalar(
        select(Incident.reference)
        .join(Equipment, Incident.equipment_id == Equipment.id)
        .where(Equipment.tag == tag, Incident.status.in_(_ACTIVE))
        .order_by(Incident.opened_at.desc())
        .limit(1)
    )
