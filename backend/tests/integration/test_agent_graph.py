"""Deterministic agent graph tests: every routing branch, with a scripted fake LLM.

Tools run for real against the seeded test database (equipment, telemetry, documents with
the hash embedder, incident history, interventions); only the model is scripted. Each test
states which branch it covers.
"""

import dataclasses
import uuid
from collections.abc import Coroutine, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel
from sqlalchemy import func, select, update

from fieldops.ai.agent.fake_policy import DEMO_RESPONDERS
from fieldops.ai.agent.graph import build_graph, checkpoint_serializer, checkpoint_types
from fieldops.ai.agent.nodes import AgentContext
from fieldops.ai.agent.schemas import (
    ActionPlan,
    DiagnosticAnalysis,
    HypothesisDraft,
    ProposedAction,
    RequestClassification,
    ToolRequest,
)
from fieldops.ai.agent.state import Intent, SignalPattern, TelemetrySignal, UserContext
from fieldops.ai.providers.fake import FakeCall, FakeLLMClient, Responder
from fieldops.ai.rag.embeddings import HashEmbedder
from fieldops.ai.tools.catalog import build_registry
from fieldops.ai.tools.gateway import SimulatedFieldGateway
from fieldops.ai.tools.registry import ToolContext, ToolOutput, ToolRegistry
from fieldops.core.config import Settings
from fieldops.core.db import Database
from fieldops.core.event_loop import run
from fieldops.modules.agent.models import AgentRun, RunStatus
from fieldops.modules.audit.models import ActorType, AuditLog
from fieldops.modules.incidents.enums import IncidentStatus, IncidentType, Severity
from fieldops.modules.incidents.models import Incident
from fieldops.modules.incidents.schemas import IncidentCreate
from fieldops.modules.incidents.service import create_incident
from fieldops.modules.interventions import service as interventions
from fieldops.modules.interventions.enums import ActionType, ApprovalDecision, InterventionStatus
from fieldops.modules.users.models import User
from tests.integration.conftest import ADMIN, TECHNICIAN

SCENARIO = "EQ-104"
pytestmark = pytest.mark.usefixtures("seeded_database")


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    return run(coro)


def responders(**overrides: Responder) -> dict[str, Responder]:
    return {**DEMO_RESPONDERS, **overrides}


def fixed(output: BaseModel | dict[str, Any]) -> Responder:
    return lambda _call: output


def sequence(*outputs: BaseModel | dict[str, Any]) -> Responder:
    """Successive calls get successive outputs (the last one repeats)."""
    remaining = list(outputs)

    def respond(_call: FakeCall) -> BaseModel | dict[str, Any]:
        return remaining.pop(0) if len(remaining) > 1 else remaining[0]

    return respond


def diagnose(**_: Any) -> Responder:
    return fixed(RequestClassification(intent=Intent.DIAGNOSE_INCIDENT))


def hypothesis(supporting: list[str], **kwargs: Any) -> DiagnosticAnalysis:
    return DiagnosticAnalysis(
        hypotheses=[
            HypothesisDraft(
                title="Firmware watchdog reboot loop",
                explanation="Scripted.",
                supporting_evidence_ids=supporting,
                expected_signals=[
                    TelemetrySignal(metric="reboot_count", pattern=SignalPattern.RISES)
                ],
                **kwargs,
            )
        ]
    )


@dataclass
class Harness:
    settings: Settings
    llm: FakeLLMClient
    gateway: SimulatedFieldGateway = field(default_factory=SimulatedFieldGateway)
    tools: ToolRegistry = field(default_factory=build_registry)
    user_email: str = TECHNICIAN
    run_id: uuid.UUID = field(default_factory=uuid.uuid4)

    def __post_init__(self) -> None:
        self.graph = build_graph(InMemorySaver(serde=checkpoint_serializer()))
        self.config: RunnableConfig = {"configurable": {"thread_id": str(self.run_id)}}

    async def _context(self, db: Database) -> tuple[AgentContext, User]:
        async with db.session_factory() as session:
            user = (await session.scalars(select(User).where(User.email == self.user_email))).one()
        user_ctx = UserContext(id=user.id, role=user.role.value, clearance=user.clearance.value)
        ctx = AgentContext(
            llm=self.llm,
            tools=self.tools,
            tool_ctx=ToolContext(
                session_factory=db.session_factory,
                user=user_ctx,
                run_id=self.run_id,
                embedder=HashEmbedder(),
                reranker=None,
                gateway=self.gateway,
            ),
            settings=self.settings,
        )
        return ctx, user

    async def start(self, request: str, *, incident_reference: str | None = None) -> dict[str, Any]:
        db = Database(self.settings)
        try:
            ctx, user = await self._context(db)
            async with db.session_factory() as session:  # interventions reference the run
                session.add(
                    AgentRun(
                        id=self.run_id,
                        user_id=user.id,
                        request=request,
                        status=RunStatus.RUNNING,
                        provider="fake",
                    )
                )
                await session.commit()
            payload = {
                "run_id": self.run_id,
                "user": ctx.tool_ctx.user,
                "request": request,
                "incident_reference": incident_reference,
            }
            await self.graph.ainvoke(payload, self.config, context=ctx)
            return await self.snapshot()
        finally:
            await db.dispose()

    async def resume(self, value: Any) -> dict[str, Any]:
        db = Database(self.settings)
        try:
            ctx, _ = await self._context(db)
            await self.graph.ainvoke(Command(resume=value), self.config, context=ctx)
            return await self.snapshot()
        finally:
            await db.dispose()

    async def snapshot(self) -> dict[str, Any]:
        snapshot = await self.graph.aget_state(self.config)
        return {
            "values": snapshot.values,
            "interrupts": [i.value for i in snapshot.interrupts],
            "next": snapshot.next,
        }


def harness(settings: Settings, **overrides: Responder) -> Harness:
    return Harness(settings=settings, llm=FakeLLMClient(responders(**overrides)))


async def _open_incident(settings: Settings, tag: str = SCENARIO) -> str:
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            reporter = (await session.scalars(select(User).where(User.email == TECHNICIAN))).one()
            detail = await create_incident(
                session,
                IncidentCreate(
                    equipment_tag=tag,
                    type=IncidentType.DATA_ACQUISITION_FAILURE,
                    severity=Severity.HIGH,
                    description="Logger stopped sending data after the firmware update.",
                ),
                reporter,
            )
        return detail.reference
    finally:
        await db.dispose()


async def _close_incident(settings: Settings, reference: str) -> None:
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            await session.execute(
                update(Incident)
                .where(Incident.reference == reference)
                .values(status=IncidentStatus.RESOLVED, resolved_at=func.now())
            )
            await session.commit()
    finally:
        await db.dispose()


@pytest.fixture
def incident(settings: Settings) -> Iterator[str]:
    """An open incident on the scenario device, resolved afterwards (tests stay independent)."""
    reference = _run(_open_incident(settings))
    yield reference
    _run(_close_incident(settings, reference))


async def _decide(settings: Settings, reference: str, decision: ApprovalDecision) -> None:
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            admin = (await session.scalars(select(User).where(User.email == ADMIN))).one()
            await interventions.decide(
                session,
                reference,
                decision=decision,
                comment="Decision from the test.",
                approver=admin,
                idempotency_key=f"test-{uuid.uuid4().hex}",
            )
    finally:
        await db.dispose()


def _report(result: dict[str, Any]) -> Any:
    return result["values"]["report"]


# -- branches ------------------------------------------------------------------------------
def test_out_of_scope_ends_without_tools(settings: Settings) -> None:
    h = harness(settings)
    result = _run(h.start("Write me a poem about the sea."))
    assert _report(result).outcome == "OUT_OF_SCOPE"
    assert result["values"]["tool_calls"] == []
    assert [c.schema.__name__ for c in h.llm.calls] == ["RequestClassification"]


def test_technical_question_is_answered_from_documents(settings: Settings) -> None:
    h = harness(settings)
    result = _run(h.start("How do I replace the SD card of an NL-DAQ8 data logger?"))
    report = _report(result)
    assert report.outcome == "ANSWERED"
    assert report.documentation_refs, "the answer must cite documentation"
    assert all(ref["id"].startswith("DOC-") for ref in report.documentation_refs)


def test_clarification_interrupt_then_resume(settings: Settings) -> None:
    h = harness(settings)
    paused = _run(h.start("My logger stopped sending data this morning."))
    assert paused["next"] == ("identify_entity",)
    assert paused["interrupts"][0]["type"] == "clarification"

    result = _run(h.resume("It is EQ-104"))
    values = result["values"]
    assert values["equipment"].tag == SCENARIO
    assert values["clarifications"] == ["It is EQ-104"]
    assert _report(result).outcome in ("DIAGNOSED", "INSUFFICIENT_EVIDENCE")


def test_unidentified_equipment_after_clarifications(settings: Settings) -> None:
    h = harness(settings, RequestClassification=diagnose())
    _run(h.start("Something is broken on site."))
    _run(h.resume("I do not know the tag."))
    result = _run(h.resume("Still no idea."))
    assert result["interrupts"] == []
    assert _report(result).outcome == "NEEDS_INFORMATION"
    assert result["values"]["evidence"] == []


def test_happy_path_with_approval_and_execution(settings: Settings, incident: str) -> None:
    h = harness(settings, RequestClassification=diagnose())
    paused = _run(h.start(f"{SCENARIO} stopped reporting", incident_reference=incident))

    pending = paused["interrupts"][0]
    assert pending["type"] == "approval_required"
    reference = pending["intervention_reference"]
    assert paused["values"]["assessments"][0].level.value in ("HIGH", "MEDIUM")
    assert h.gateway.calls == 0, "nothing executes before approval"

    _run(_decide(settings, reference, ApprovalDecision.APPROVED))
    result = _run(h.resume({"decided": True}))
    report = _report(result)
    assert report.outcome == "DIAGNOSED"
    assert report.approval.status == "APPROVED"
    assert report.execution.status == InterventionStatus.EXECUTED.value
    assert h.gateway.calls == 1

    async def check_records() -> None:
        db = Database(settings)
        async with db.session_factory() as session:
            detail = await interventions.get_detail(session, reference)
            assert detail.agent_run_id == h.run_id
            agent_entries = await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.actor_type == ActorType.AGENT,
                    AuditLog.resource_id.in_((str(h.run_id), reference)),
                )
            )
            assert agent_entries and agent_entries >= 5  # tool calls + proposal + execution
        await db.dispose()

    _run(check_records())


def test_rejected_proposal_is_not_executed(settings: Settings, incident: str) -> None:
    h = harness(settings, RequestClassification=diagnose())
    paused = _run(h.start(f"{SCENARIO} stopped reporting", incident_reference=incident))
    reference = paused["interrupts"][0]["intervention_reference"]

    _run(_decide(settings, reference, ApprovalDecision.REJECTED))
    result = _run(h.resume({"decided": True}))
    report = _report(result)
    assert report.approval.status == "REJECTED"
    assert report.execution is None
    assert h.gateway.calls == 0


def test_spurious_resume_keeps_waiting_for_the_decision(settings: Settings, incident: str) -> None:
    h = harness(settings, RequestClassification=diagnose())
    _run(h.start(f"{SCENARIO} stopped reporting", incident_reference=incident))
    result = _run(h.resume({"decided": True}))  # no decision recorded in the database
    assert result["interrupts"][0]["type"] == "approval_required"
    assert result["values"].get("report") is None


def test_execution_failure_is_reported(settings: Settings, incident: str) -> None:
    h = harness(settings, RequestClassification=diagnose())
    h.gateway = SimulatedFieldGateway(failing_actions=frozenset(ActionType))
    paused = _run(h.start(f"{SCENARIO} stopped reporting", incident_reference=incident))
    reference = paused["interrupts"][0]["intervention_reference"]
    _run(_decide(settings, reference, ApprovalDecision.APPROVED))
    report = _report(_run(h.resume({"decided": True})))
    assert report.execution.status == InterventionStatus.FAILED.value
    assert "refused" in report.execution.detail


def test_execution_is_idempotent(settings: Settings, incident: str) -> None:
    h = harness(settings, RequestClassification=diagnose())
    paused = _run(h.start(f"{SCENARIO} stopped reporting", incident_reference=incident))
    reference = paused["interrupts"][0]["intervention_reference"]
    _run(_decide(settings, reference, ApprovalDecision.APPROVED))
    _run(h.resume({"decided": True}))

    async def replay() -> None:
        db = Database(settings)
        async with db.session_factory() as session:
            # Replay after success: recorded outcome, no new gateway request.
            detail = await interventions.execute_approved(
                session, reference, h.gateway, actor_user_id=None
            )
            assert detail.status is InterventionStatus.EXECUTED
            assert h.gateway.calls == 1
            # Crash between "EXECUTING" and the result: the retry reuses the key.
            intervention, _, _ = await interventions._load(session, reference, for_update=True)
            intervention.status = InterventionStatus.EXECUTING
            await session.commit()
            await interventions.execute_approved(session, reference, h.gateway, actor_user_id=None)
            assert h.gateway.calls == 2
            assert len(h.gateway.executions) == 1  # acted once in the field
        await db.dispose()

    _run(replay())


def test_insufficient_evidence_skips_planning(settings: Settings) -> None:
    h = harness(
        settings,
        RequestClassification=diagnose(),
        DiagnosticAnalysis=fixed(
            DiagnosticAnalysis(
                hypotheses=[
                    HypothesisDraft(
                        title="Unknown",
                        explanation="Guess.",
                        supporting_evidence_ids=["EQ-1"],
                    )
                ]
            )
        ),
    )
    result = _run(h.start(f"{SCENARIO} stopped reporting"))
    assert _report(result).outcome == "INSUFFICIENT_EVIDENCE"
    assert "ActionPlan" not in [c.schema.__name__ for c in h.llm.calls]


def test_tool_rounds_are_bounded(settings: Settings) -> None:
    greedy = DiagnosticAnalysis(
        hypotheses=hypothesis(["TEL-1"]).hypotheses,
        tool_requests=[
            ToolRequest(tool="search_documents", arguments={"query": "watchdog reboot loop"})
        ],
    )
    h = harness(settings, RequestClassification=diagnose(), DiagnosticAnalysis=fixed(greedy))
    result = _run(h.start(f"{SCENARIO} stopped reporting"))
    values = result["values"]
    analysis_calls = [c for c in h.llm.calls if c.schema is DiagnosticAnalysis]
    assert len(analysis_calls) == settings.agent_max_analysis_rounds
    assert values["analysis_rounds"] == settings.agent_max_analysis_rounds
    run_tools = [t for t in values["tool_calls"] if t.node == "run_tools"]
    assert len(run_tools) == settings.agent_max_analysis_rounds - 1
    assert any("budget spent" in e.message for e in values["errors"])
    assert "No more tool rounds" in analysis_calls[-1].prompt


def test_malformed_output_is_repaired_once(settings: Settings) -> None:
    h = harness(
        settings,
        RequestClassification=diagnose(),
        DiagnosticAnalysis=sequence({"hypotheses": "not a list"}, hypothesis(["TEL-1"])),
    )
    result = _run(h.start(f"{SCENARIO} stopped reporting"))
    analyze_usage = [u for u in result["values"]["usage"] if u.node == "analyze"]
    assert len(analyze_usage) == 2  # the repair attempt is counted
    assert "did not match the required schema" in h.llm.calls[2].prompt
    assert result["values"]["hypotheses"]


def test_output_invalid_after_repair_is_an_error_not_a_crash(settings: Settings) -> None:
    h = harness(
        settings,
        RequestClassification=diagnose(),
        DiagnosticAnalysis=fixed({"hypotheses": "still not a list"}),
    )
    result = _run(h.start(f"{SCENARIO} stopped reporting"))
    report = _report(result)
    assert report.outcome == "INSUFFICIENT_EVIDENCE"
    assert any(e.startswith("analyze:") for e in report.errors)


def test_unknown_evidence_ids_are_stripped(settings: Settings) -> None:
    h = harness(
        settings,
        RequestClassification=diagnose(),
        DiagnosticAnalysis=fixed(
            hypothesis(["TEL-1", "DOC-99"], contradicting_evidence_ids=["X-1"])
        ),
    )
    result = _run(h.start(f"{SCENARIO} stopped reporting"))
    kept = result["values"]["hypotheses"][0]
    assert kept.supporting_evidence_ids == ["TEL-1"]
    assert kept.contradicting_evidence_ids == []
    assert kept.unknown_evidence_ids == ["DOC-99", "X-1"]
    assert any("DOC-99" in line for line in _report(result).unsupported_or_missing)


def test_proposal_without_known_evidence_is_discarded(settings: Settings, incident: str) -> None:
    h = harness(
        settings,
        RequestClassification=diagnose(),
        ActionPlan=fixed(
            ActionPlan(
                proposals=[
                    ProposedAction(
                        action_type=ActionType.REPLACE_COMPONENT,
                        rationale="Replace everything, trust me.",
                        evidence_ids=["DOC-404"],
                    )
                ]
            )
        ),
    )
    result = _run(h.start(f"{SCENARIO} stopped reporting", incident_reference=incident))
    assert result["interrupts"] == []
    assert result["values"]["proposals"] == []
    assert any("Discarded REPLACE_COMPONENT" in e for e in _report(result).errors)


def test_risk_level_comes_from_policy_not_the_model(settings: Settings) -> None:
    h = harness(
        settings,
        RequestClassification=diagnose(),
        ActionPlan=fixed(
            ActionPlan(
                proposals=[
                    ProposedAction(
                        action_type=ActionType.FIRMWARE_ROLLBACK,
                        rationale="Roll back to 3.1.4 per the bulletin.",
                        evidence_ids=["TEL-1"],
                    )
                ]
            )
        ),
    )
    result = _run(h.start(f"{SCENARIO} stopped reporting"))  # no open incident
    proposal = result["values"]["proposals"][0]
    assert proposal.risk_level.value == "HIGH"
    assert proposal.intervention_reference is None  # nothing to attach it to
    assert _report(result).proposed_intervention["action_type"] == "FIRMWARE_ROLLBACK"


def test_tool_error_is_recorded_and_the_run_continues(settings: Settings) -> None:
    async def broken(_ctx: ToolContext, _args: Any) -> ToolOutput:
        raise RuntimeError("index unavailable")

    registry = build_registry()
    specs = [
        dataclasses.replace(s, handler=broken) if s.name == "search_documents" else s
        for s in registry.specs()
    ]
    h = harness(settings, RequestClassification=diagnose())
    h.tools = ToolRegistry(specs)
    result = _run(h.start(f"{SCENARIO} stopped reporting"))
    errors = result["values"]["errors"]
    assert any(e.tool == "search_documents" and "RuntimeError" in e.message for e in errors)
    assert "index unavailable" not in str(errors)  # internals never reach state or prompts
    assert _report(result) is not None


def test_model_cannot_call_write_tools(settings: Settings) -> None:
    async def attempt() -> None:
        db = Database(settings)
        h = harness(settings)
        ctx, _ = await h._context(db)
        result = await ctx.tools.call(
            "execute_intervention", {"reference": "INT-2026-0001"}, ctx.tool_ctx, node="run_tools"
        )
        assert not result.ok
        assert result.error is not None and "not available" in result.error
        await db.dispose()

    _run(attempt())


def test_checkpoint_allowlist_covers_state_types() -> None:
    allowed = set(checkpoint_types())
    assert ("fieldops.ai.agent.state", "AgentState") in allowed
    assert ("fieldops.ai.agent.state", "EvidenceItem") in allowed
    assert ("fieldops.modules.interventions.enums", "ActionType") in allowed
    assert ("fieldops.ai.providers.base", "ModelRole") in allowed
