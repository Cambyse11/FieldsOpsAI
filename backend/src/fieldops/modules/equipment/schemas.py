from datetime import datetime

from pydantic import BaseModel

from fieldops.modules.equipment.enums import EquipmentCategory, EquipmentStatus


class EquipmentSummary(BaseModel):
    tag: str
    model_code: str
    model_name: str
    category: EquipmentCategory
    site_code: str
    site_name: str
    status: EquipmentStatus
    last_seen_at: datetime | None


class EquipmentDetail(EquipmentSummary):
    manufacturer: str
    firmware_version: str
    firmware_updated_at: datetime
    installed_at: datetime
    powered_by_tag: str | None
    connected_via_tag: str | None
    downstream_tags: list[str]  # devices powered by or reporting through this one


class TelemetryPoint(BaseModel):
    recorded_at: datetime
    metric: str
    value: float


class TelemetrySeries(BaseModel):
    equipment_tag: str
    from_time: datetime
    to_time: datetime
    points: list[TelemetryPoint]
