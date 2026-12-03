import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from fieldops.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from fieldops.modules.interventions.enums import (
    ActionType,
    ApprovalDecision,
    InterventionStatus,
    RiskLevel,
)


class Intervention(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "interventions"

    reference: Mapped[str] = mapped_column(String(20), unique=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incidents.id"), index=True)
    equipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("equipment.id"), index=True)
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    action_type: Mapped[ActionType] = mapped_column(pg_enum(ActionType, "intervention_action"))
    risk_level: Mapped[RiskLevel] = mapped_column(pg_enum(RiskLevel, "risk_level"))
    status: Mapped[InterventionStatus] = mapped_column(
        pg_enum(InterventionStatus, "intervention_status"), index=True
    )
    rationale: Mapped[str] = mapped_column(Text)
    proposal: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # evidence ids etc.
    # Unique key passed to the field gateway so a retried execution cannot run twice.
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    requested_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    requested_at: Mapped[datetime]
    expires_at: Mapped[datetime | None]
    executed_at: Mapped[datetime | None]
    execution_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class Approval(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "approvals"

    # One decision per intervention: the state machine is also enforced by the database.
    intervention_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("interventions.id"), unique=True)
    decided_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[ApprovalDecision] = mapped_column(
        pg_enum(ApprovalDecision, "approval_decision")
    )
    comment: Mapped[str] = mapped_column(Text)
    decided_at: Mapped[datetime]
    # Client-supplied Idempotency-Key: replaying the same request returns the same outcome.
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True)
