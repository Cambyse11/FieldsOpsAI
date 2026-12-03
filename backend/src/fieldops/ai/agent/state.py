"""Agent state and the typed objects that flow through the graph.

The state is a Pydantic model checkpointed in PostgreSQL after every node. Lists that
several parallel nodes append to use an `operator.add` reducer. Every class stored in the
state is allow-listed for checkpoint deserialization (see `graph.checkpoint_serializer`).
"""

import operator
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, Field

from fieldops.ai.providers.base import ModelRole
from fieldops.modules.incidents.enums import IncidentType, Severity
from fieldops.modules.interventions.enums import ActionType, RiskLevel


class Intent(StrEnum):
    DIAGNOSE_INCIDENT = "DIAGNOSE_INCIDENT"  # something is wrong with equipment
    TECHNICAL_QUESTION = "TECHNICAL_QUESTION"  # how-to / documentation question
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


class EvidenceKind(StrEnum):
    EQUIPMENT = "EQ"
    TELEMETRY = "TEL"
    DOCUMENT = "DOC"
    INCIDENT = "INC"


class SignalPattern(StrEnum):
    """Telemetry patterns code can check deterministically (see `telemetry.py`)."""

    STOPS = "STOPS"
    RISES = "RISES"
    DECLINES = "DECLINES"
    DROPS = "DROPS"
    DRIFTS = "DRIFTS"
    SPIKES = "SPIKES"


class ConfidenceLevel(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


class CriterionSource(StrEnum):
    RULE = "rule"  # decided by code
    MODEL = "model"  # relies on the model's judgment; shown as such


class UserContext(BaseModel):
    id: uuid.UUID
    role: str
    clearance: str


class Classification(BaseModel):
    intent: Intent
    incident_type: IncidentType | None = None
    urgency: Severity | None = None
    in_scope: bool
    reason: str = ""


class EquipmentRef(BaseModel):
    tag: str
    model_code: str
    model_name: str
    site_code: str
    status: str


class EvidenceItem(BaseModel):
    id: str  # e.g. DOC-3; stable within the run, cited by hypotheses
    kind: EvidenceKind
    title: str
    content: str  # what the model sees (untrusted for DOC/INC text)
    source: dict[str, Any] = Field(default_factory=dict)  # citation / record identifiers
    facts: dict[str, Any] = Field(default_factory=dict)  # structured values code relies on


class TelemetrySignal(BaseModel):
    metric: str
    pattern: SignalPattern


class Hypothesis(BaseModel):
    title: str
    explanation: str
    supporting_evidence_ids: list[str]
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    expected_signals: list[TelemetrySignal] = Field(default_factory=list)
    # Evidence IDs the model cited that do not exist in this run (removed by validation).
    unknown_evidence_ids: list[str] = Field(default_factory=list)


class Criterion(BaseModel):
    code: str  # C1..C5
    label: str
    met: bool
    source: CriterionSource
    detail: str


class ConfidenceAssessment(BaseModel):
    hypothesis_title: str
    level: ConfidenceLevel
    criteria: list[Criterion]


class ActionProposal(BaseModel):
    action_type: ActionType
    risk_level: RiskLevel
    rationale: str
    evidence_ids: list[str]
    intervention_reference: str | None = None  # set once persisted for approval


class ApprovalOutcome(BaseModel):
    intervention_reference: str
    status: str  # APPROVED | REJECTED | EXPIRED
    decided_by: str | None = None
    comment: str | None = None


class ExecutionResult(BaseModel):
    intervention_reference: str
    status: str  # EXECUTED | FAILED
    detail: str
    simulated: bool = True
    executed_at: datetime | None = None


class StepError(BaseModel):
    node: str
    tool: str | None = None
    message: str


class UsageRecord(BaseModel):
    node: str
    provider: str
    model: str
    role: ModelRole
    input_tokens: int
    output_tokens: int
    latency_ms: int


class ToolCallRecord(BaseModel):
    node: str
    tool: str
    arguments: dict[str, Any]
    ok: bool
    latency_ms: int
    error: str | None = None


class ReportSection(BaseModel):
    title: str
    items: list[str]


class DiagnosticReport(BaseModel):
    outcome: str  # DIAGNOSED | NEEDS_INFORMATION | OUT_OF_SCOPE | ANSWERED | FAILED
    summary: str
    equipment: EquipmentRef | None = None
    probable_causes: list[dict[str, Any]] = Field(default_factory=list)
    retrieved_evidence: list[dict[str, Any]] = Field(default_factory=list)
    model_interpretation: list[str] = Field(default_factory=list)
    unsupported_or_missing: list[str] = Field(default_factory=list)
    documentation_refs: list[dict[str, Any]] = Field(default_factory=list)
    historical_incidents: list[dict[str, Any]] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)
    proposed_intervention: dict[str, Any] | None = None
    approval: ApprovalOutcome | None = None
    execution: ExecutionResult | None = None
    errors: list[str] = Field(default_factory=list)
    generated_by: str  # provider/model or "template", for transparency


class AgentState(BaseModel):
    run_id: uuid.UUID
    user: UserContext
    request: str
    incident_reference: str | None = None
    clarifications: list[str] = Field(default_factory=list)
    prompt_version: str = ""

    classification: Classification | None = None
    equipment: EquipmentRef | None = None
    equipment_candidates: list[EquipmentRef] = Field(default_factory=list)
    clarification_question: str | None = None

    evidence: Annotated[list[EvidenceItem], operator.add] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    assessments: list[ConfidenceAssessment] = Field(default_factory=list)  # ranked
    missing_information: list[str] = Field(default_factory=list)
    analysis_rounds: int = 0
    pending_tool_requests: list[dict[str, Any]] = Field(default_factory=list)

    proposals: list[ActionProposal] = Field(default_factory=list)
    recommended_steps: list[str] = Field(default_factory=list)
    approval: ApprovalOutcome | None = None
    execution: ExecutionResult | None = None
    answer: str | None = None
    answer_evidence_ids: list[str] = Field(default_factory=list)
    report: DiagnosticReport | None = None

    errors: Annotated[list[StepError], operator.add] = Field(default_factory=list)
    usage: Annotated[list[UsageRecord], operator.add] = Field(default_factory=list)
    tool_calls: Annotated[list[ToolCallRecord], operator.add] = Field(default_factory=list)

    def evidence_ids(self) -> set[str]:
        return {item.id for item in self.evidence}

    def evidence_by_id(self) -> dict[str, EvidenceItem]:
        return {item.id: item for item in self.evidence}
