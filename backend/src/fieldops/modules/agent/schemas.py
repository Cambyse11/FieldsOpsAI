import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from fieldops.modules.agent.models import RunStatus


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=200)


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(min_length=3, max_length=4000)


class DiagnoseRequest(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class InputRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=500)


class AgentRunSummary(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID | None
    status: RunStatus
    outcome: str | None
    request: str
    incident_reference: str | None
    provider: str
    started_at: datetime
    completed_at: datetime | None


class AgentRunListItem(AgentRunSummary):
    user_email: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None
    active_ms: int  # execution time, excluding waits for input or approval


class AgentStepOut(BaseModel):
    sequence: int
    node: str
    details: dict[str, Any]
    created_at: datetime


class AgentRunDetail(AgentRunSummary):
    pending: dict[str, Any] | None
    report: dict[str, Any] | None
    error: str | None
    prompt_version: str | None
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None
    active_ms: int  # execution time, excluding waits for input or approval
    executing: bool
    steps: list[AgentStepOut]


class ConversationDetail(ConversationOut):
    runs: list[AgentRunSummary]
