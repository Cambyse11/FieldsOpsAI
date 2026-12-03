import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from fieldops.modules.interventions.enums import (
    ActionType,
    ApprovalDecision,
    InterventionStatus,
    RiskLevel,
)


class ApprovalOut(BaseModel):
    decided_by: str
    decision: ApprovalDecision
    comment: str
    decided_at: datetime


class InterventionSummary(BaseModel):
    reference: str
    incident_reference: str
    equipment_tag: str
    action_type: ActionType
    risk_level: RiskLevel
    status: InterventionStatus
    requested_at: datetime


class InterventionDetail(InterventionSummary):
    rationale: str
    requested_by: str
    expires_at: datetime | None
    executed_at: datetime | None
    approval: ApprovalOut | None
    agent_run_id: uuid.UUID | None = None
    execution_result: dict[str, Any] | None = None


class InterventionCreate(BaseModel):
    incident_reference: str = Field(pattern=r"^INC-\d{4}-\d{4,6}$")
    action_type: ActionType
    rationale: str = Field(min_length=10, max_length=4000)


class DecisionRequest(BaseModel):
    comment: str = Field(min_length=3, max_length=2000)
