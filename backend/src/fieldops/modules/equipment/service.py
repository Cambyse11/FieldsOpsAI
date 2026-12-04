"""Equipment queries. Every query is built with the SQLAlchemy expression API (bound
parameters only); user input never reaches SQL as text."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from fieldops.api.pagination import Page, PageParams
from fieldops.core.errors import NotFoundError
from fieldops.modules.equipment.enums import EquipmentCategory, EquipmentStatus
from fieldops.modules.equipment.models import Equipment, EquipmentModel, Site, TelemetryReading
from fieldops.modules.equipment.schemas import (
    EquipmentDetail,
    EquipmentSummary,
    TelemetryPoint,
    TelemetrySeries,
)

MAX_TELEMETRY_HOURS = 24 * 30


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _summary_query() -> Select[Equipment, EquipmentModel, Site]:
    return (
        select(Equipment, EquipmentModel, Site)
        .join(EquipmentModel, Equipment.model_id == EquipmentModel.id)
        .join(Site, Equipment.site_id == Site.id)
    )


def _to_summary(equipment: Equipment, model: EquipmentModel, site: Site) -> EquipmentSummary:
    return EquipmentSummary(
        tag=equipment.tag,
        model_code=model.code,
        model_name=model.name,
        category=model.category,
        site_code=site.code,
        site_name=site.name,
        status=equipment.status,
        last_seen_at=equipment.last_seen_at,
    )


async def list_equipment(
    session: AsyncSession,
    page: PageParams,
    *,
    category: EquipmentCategory | None = None,
    status: EquipmentStatus | None = None,
    site_code: str | None = None,
    query: str | None = None,
) -> Page[EquipmentSummary]:
    stmt = _summary_query()
    if category is not None:
        stmt = stmt.where(EquipmentModel.category == category)
    if status is not None:
        stmt = stmt.where(Equipment.status == status)
    if site_code is not None:
        stmt = stmt.where(Site.code == site_code)
    if query:
        pattern = f"%{escape_like(query)}%"
        stmt = stmt.where(
            or_(
                Equipment.tag.ilike(pattern, escape="\\"),
                EquipmentModel.code.ilike(pattern, escape="\\"),
                Site.name.ilike(pattern, escape="\\"),
            )
        )
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.execute(stmt.order_by(Equipment.tag).limit(page.limit).offset(page.offset))
    items = [_to_summary(*row) for row in rows]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


async def get_by_tag(session: AsyncSession, tag: str) -> Equipment:
    equipment = await session.scalar(select(Equipment).where(Equipment.tag == tag))
    if equipment is None:
        raise NotFoundError(f"Equipment {tag} does not exist.")
    return equipment


async def get_model_code(session: AsyncSession, tag: str) -> str:
    code = await session.scalar(
        select(EquipmentModel.code)
        .join(Equipment, Equipment.model_id == EquipmentModel.id)
        .where(Equipment.tag == tag)
    )
    if code is None:
        raise NotFoundError(f"Equipment {tag} does not exist.")
    return code


async def get_detail(session: AsyncSession, tag: str) -> EquipmentDetail:
    row = (await session.execute(_summary_query().where(Equipment.tag == tag))).first()
    if row is None:
        raise NotFoundError(f"Equipment {tag} does not exist.")
    equipment, model, site = row
    upstream = aliased(Equipment)
    powered_by = await session.scalar(
        select(upstream.tag).where(upstream.id == equipment.powered_by_id)
    )
    connected_via = await session.scalar(
        select(upstream.tag).where(upstream.id == equipment.connected_via_id)
    )
    downstream = await session.scalars(
        select(Equipment.tag)
        .where(
            or_(
                Equipment.powered_by_id == equipment.id,
                Equipment.connected_via_id == equipment.id,
            )
        )
        .order_by(Equipment.tag)
    )
    return EquipmentDetail(
        **_to_summary(equipment, model, site).model_dump(),
        manufacturer=model.manufacturer,
        firmware_version=equipment.firmware_version,
        firmware_updated_at=equipment.firmware_updated_at,
        installed_at=equipment.installed_at,
        powered_by_tag=powered_by,
        connected_via_tag=connected_via,
        downstream_tags=list(downstream),
    )


async def get_telemetry(
    session: AsyncSession, tag: str, *, hours: int, metric: str | None = None
) -> TelemetrySeries:
    equipment = await get_by_tag(session, tag)
    to_time = datetime.now(UTC)
    from_time = to_time - timedelta(hours=min(hours, MAX_TELEMETRY_HOURS))
    stmt = select(TelemetryReading).where(
        TelemetryReading.equipment_id == equipment.id,
        TelemetryReading.recorded_at >= from_time,
    )
    if metric is not None:
        stmt = stmt.where(TelemetryReading.metric == metric)
    readings = await session.scalars(
        stmt.order_by(TelemetryReading.metric, TelemetryReading.recorded_at)
    )
    return TelemetrySeries(
        equipment_tag=tag,
        from_time=from_time,
        to_time=to_time,
        points=[
            TelemetryPoint(recorded_at=r.recorded_at, metric=r.metric, value=r.value)
            for r in readings
        ],
    )


async def summaries_by_tags(session: AsyncSession, tags: list[str]) -> list[EquipmentSummary]:
    """Equipment matching any of `tags`, ordered by tag (unknown tags are ignored)."""
    if not tags:
        return []
    rows = await session.execute(
        _summary_query().where(Equipment.tag.in_(tags)).order_by(Equipment.tag)
    )
    return [_to_summary(e, m, s) for e, m, s in rows]
