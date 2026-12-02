import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from fieldops.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from fieldops.modules.equipment.enums import EquipmentCategory, EquipmentStatus


class Site(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "sites"

    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    region: Mapped[str] = mapped_column(String(60))


class EquipmentModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "equipment_models"

    code: Mapped[str] = mapped_column(String(40), unique=True)
    manufacturer: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[EquipmentCategory] = mapped_column(
        pg_enum(EquipmentCategory, "equipment_category")
    )


class Equipment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "equipment"

    tag: Mapped[str] = mapped_column(String(20), unique=True)
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("equipment_models.id"), index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id"), index=True)
    status: Mapped[EquipmentStatus] = mapped_column(
        pg_enum(EquipmentStatus, "equipment_status"), index=True
    )
    firmware_version: Mapped[str] = mapped_column(String(20))
    firmware_updated_at: Mapped[datetime]
    installed_at: Mapped[datetime]
    last_seen_at: Mapped[datetime | None]
    powered_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("equipment.id"))
    connected_via_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("equipment.id"))
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    model: Mapped[EquipmentModel] = relationship(lazy="raise")
    site: Mapped[Site] = relationship(lazy="raise")
    powered_by: Mapped[Equipment | None] = relationship(
        foreign_keys=[powered_by_id], remote_side="Equipment.id", lazy="raise"
    )
    connected_via: Mapped[Equipment | None] = relationship(
        foreign_keys=[connected_via_id], remote_side="Equipment.id", lazy="raise"
    )


class TelemetryReading(Base):
    __tablename__ = "telemetry_readings"
    __table_args__ = (
        Index("ix_telemetry_equipment_metric_time", "equipment_id", "metric", "recorded_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    equipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"))
    recorded_at: Mapped[datetime]
    metric: Mapped[str] = mapped_column(String(40))
    value: Mapped[float]
