import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from fieldops.auth.permissions import ApprovalDenial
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


class ViewerRights(BaseModel):
    """What the current user may do with this intervention (computed per request).

    The server enforces the same rule on approve/reject; this only lets clients hide
    actions that would be refused.
    """

    can_decide: bool
    reason: ApprovalDenial | None = None  # why not, when the intervention is pending


class InterventionSummary(BaseModel):
    reference: str
    incident_reference: str
    equipment_tag: str
    action_type: ActionType
    risk_level: RiskLevel
    status: InterventionStatus
    requested_at: datetime
    requested_by_id: uuid.UUID
    viewer: ViewerRights | None = None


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
