"""Agent runs and their steps.

LangGraph checkpoints (the resumable graph state) live in LangGraph's own tables, created
by `AsyncPostgresSaver.setup()` and excluded from Alembic. These tables are the queryable,
user-facing record: who asked what, the outcome, the report, tokens and every step.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from fieldops.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class RunStatus(StrEnum):
    RUNNING = "RUNNING"
    WAITING_INPUT = "WAITING_INPUT"  # clarification question asked
    WAITING_APPROVAL = "WAITING_APPROVAL"  # intervention pending human decision
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "conversations"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))


class AgentRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One agent execution; its id is also the LangGraph thread id."""

    __tablename__ = "agent_runs"

    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    incident_reference: Mapped[str | None] = mapped_column(String(20))
    request: Mapped[str] = mapped_column(Text)
    status: Mapped[RunStatus] = mapped_column(pg_enum(RunStatus, "agent_run_status"), index=True)
    outcome: Mapped[str | None] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(40))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    # What the run is waiting for (question or intervention), shown to clients.
    pending: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # Wall time spent executing (sum of segments), excluding waits for input or approval.
    active_ms: Mapped[int] = mapped_column(default=0, server_default="0")
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    completed_at: Mapped[datetime | None]


class AgentStep(Base):
    """Append-only trace: one row per completed node (with its tool calls and model usage)."""

    __tablename__ = "agent_steps"
    __table_args__ = (Index("ix_agent_steps_run_sequence", "run_id", "sequence", unique=True),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    sequence: Mapped[int]
    node: Mapped[str] = mapped_column(String(40))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
