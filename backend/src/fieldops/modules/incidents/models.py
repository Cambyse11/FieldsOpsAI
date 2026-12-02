import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from fieldops.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from fieldops.modules.equipment.models import Equipment
from fieldops.modules.incidents.enums import IncidentStatus, IncidentType, Severity


class Incident(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "incidents"

    reference: Mapped[str] = mapped_column(String(20), unique=True)
    equipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("equipment.id"), index=True)
    type: Mapped[IncidentType] = mapped_column(pg_enum(IncidentType, "incident_type"))
    severity: Mapped[Severity] = mapped_column(pg_enum(Severity, "incident_severity"), index=True)
    status: Mapped[IncidentStatus] = mapped_column(
        pg_enum(IncidentStatus, "incident_status"), index=True
    )
    description: Mapped[str] = mapped_column(Text)
    root_cause: Mapped[str | None] = mapped_column(Text)  # confirmed cause only
    resolution: Mapped[str | None] = mapped_column(Text)
    reported_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    opened_at: Mapped[datetime] = mapped_column(index=True)
    resolved_at: Mapped[datetime | None]

    equipment: Mapped[Equipment] = relationship(lazy="raise")
