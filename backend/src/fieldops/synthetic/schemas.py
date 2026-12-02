"""Plain records produced by the synthetic generator.

Records reference each other by business keys (tags, references, emails); the database
loader resolves them to primary keys. Ground-truth fields used for evaluation are kept
apart from what an operator (or the agent) is allowed to see.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from fieldops.auth.permissions import Clearance, Role
from fieldops.modules.equipment.enums import EquipmentCategory, EquipmentStatus
from fieldops.modules.incidents.enums import IncidentStatus, IncidentType, Severity
from fieldops.modules.interventions.enums import (
    ActionType,
    ApprovalDecision,
    InterventionStatus,
    RiskLevel,
)


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class UserRecord(_Record):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    clearance: Clearance


class SiteRecord(_Record):
    id: uuid.UUID
    code: str
    name: str
    region: str


class EquipmentModelRecord(_Record):
    id: uuid.UUID
    code: str
    manufacturer: str
    name: str
    category: EquipmentCategory


class EquipmentRecord(_Record):
    id: uuid.UUID
    tag: str
    model_code: str
    site_code: str
    status: EquipmentStatus
    firmware_version: str
    firmware_updated_at: datetime
    installed_at: datetime
    last_seen_at: datetime
    powered_by_tag: str | None
    connected_via_tag: str | None


class TelemetryRecord(_Record):
    equipment_tag: str
    recorded_at: datetime
    metric: str
    value: float


class IncidentRecord(_Record):
    id: uuid.UUID
    reference: str
    equipment_tag: str
    type: IncidentType
    severity: Severity
    status: IncidentStatus
    description: str
    root_cause: str | None  # confirmed cause: only set once resolved
    resolution: str | None
    reported_by_email: str
    opened_at: datetime
    resolved_at: datetime | None
    # Ground truth for evaluation. Must never be persisted for unresolved incidents:
    # it would hand the answer to the agent under test.
    ground_truth_failure_mode: str


class InterventionRecord(_Record):
    id: uuid.UUID
    reference: str
    incident_reference: str
    equipment_tag: str
    action_type: ActionType
    risk_level: RiskLevel
    status: InterventionStatus
    rationale: str
    idempotency_key: str
    requested_by_email: str
    requested_at: datetime
    executed_at: datetime | None


class ApprovalRecord(_Record):
    id: uuid.UUID
    intervention_reference: str
    decided_by_email: str
    decision: ApprovalDecision
    comment: str
    decided_at: datetime


class ScenarioGroundTruth(_Record):
    """A live anomaly seeded in the data but not yet reported as an incident."""

    equipment_tag: str
    failure_mode_code: str
    onset_at: datetime
    note: str


class SyntheticDataset(_Record):
    seed: int
    reference_time: datetime
    users: tuple[UserRecord, ...]
    sites: tuple[SiteRecord, ...]
    equipment_models: tuple[EquipmentModelRecord, ...]
    equipment: tuple[EquipmentRecord, ...]
    telemetry: tuple[TelemetryRecord, ...]
    incidents: tuple[IncidentRecord, ...]
    interventions: tuple[InterventionRecord, ...]
    approvals: tuple[ApprovalRecord, ...]
    scenarios: tuple[ScenarioGroundTruth, ...]
