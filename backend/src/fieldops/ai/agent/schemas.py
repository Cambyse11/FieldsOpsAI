"""Structured outputs the model must produce (one schema per LLM step).

Field descriptions are part of the contract: they are sent to the provider as the tool's
JSON schema. Everything the model returns is validated again by code downstream (evidence
IDs, action catalog, risk levels).
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

from fieldops.ai.agent.state import Intent, TelemetrySignal
from fieldops.modules.incidents.enums import IncidentType, Severity
from fieldops.modules.interventions.enums import ActionType

ReadTool = Literal[
    "get_equipment", "get_telemetry_window", "search_documents", "search_incident_history"
]


class RequestClassification(BaseModel):
    """Classify the operator's request."""

    intent: Intent = Field(
        description="DIAGNOSE_INCIDENT: equipment misbehaves; TECHNICAL_QUESTION: how-to or "
        "documentation question; OUT_OF_SCOPE: anything unrelated to field equipment."
    )
    incident_type: IncidentType | None = Field(
        default=None, description="Best matching incident type when diagnosing."
    )
    urgency: Severity | None = Field(default=None, description="Urgency stated or implied.")
    reason: str = Field(default="", max_length=500, description="One sentence.")


class ToolRequest(BaseModel):
    tool: ReadTool
    arguments: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="", max_length=300)


class HypothesisDraft(BaseModel):
    title: str = Field(max_length=160)
    explanation: str = Field(max_length=2000)
    supporting_evidence_ids: list[str] = Field(
        description="IDs of evidence items (e.g. TEL-1, DOC-2) that support this cause."
    )
    contradicting_evidence_ids: list[str] = Field(
        default_factory=list, description="IDs of evidence items that argue against it."
    )
    expected_signals: list[TelemetrySignal] = Field(
        default_factory=list,
        description="Telemetry patterns this cause would produce; code checks them.",
    )


class DiagnosticAnalysis(BaseModel):
    """Submit ranked probable causes grounded in the evidence, or ask for more evidence."""

    hypotheses: list[HypothesisDraft] = Field(default_factory=list, max_length=5)
    tool_requests: list[ToolRequest] = Field(
        default_factory=list,
        max_length=4,
        description="Read-only tool calls needed before concluding (leave empty to conclude).",
    )
    missing_information: list[str] = Field(default_factory=list, max_length=8)


class ProposedAction(BaseModel):
    action_type: ActionType
    rationale: str = Field(min_length=10, max_length=1500)
    evidence_ids: list[str] = Field(description="Evidence IDs that justify this action.")


class ActionPlan(BaseModel):
    """Propose interventions from the closed action catalog, plus non-executable steps."""

    proposals: list[ProposedAction] = Field(default_factory=list, max_length=3)
    recommended_steps: list[str] = Field(default_factory=list, max_length=8)


class ReportWording(BaseModel):
    """Write the summary of the diagnostic report from the facts given."""

    summary: str = Field(max_length=1500)


class TechnicalAnswer(BaseModel):
    """Answer the technical question from the documentation excerpts only."""

    answer: str = Field(max_length=3000)
    cited_evidence_ids: list[str] = Field(default_factory=list)
    unanswered: bool = Field(
        default=False, description="True when the excerpts do not contain the answer."
    )
