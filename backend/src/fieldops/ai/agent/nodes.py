"""Graph nodes (docs/architecture.md section 6).

Nodes return partial state updates. Model calls go through `LLMClient`, data access through
the tool registry; nothing here talks to an SDK or builds SQL. Deterministic steps
(entity resolution, evidence validation, confidence, approval, execution, report assembly)
are plain code so they can be tested exactly.
"""

import re
from dataclasses import dataclass
from typing import Any, Final

from langgraph.config import get_stream_writer
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from pydantic import BaseModel
from sqlalchemy import select

from fieldops.ai.agent import prompts
from fieldops.ai.agent.confidence import assess, rank, strip_unknown_evidence
from fieldops.ai.agent.schemas import (
    ActionPlan,
    DiagnosticAnalysis,
    ReportWording,
    RequestClassification,
    TechnicalAnswer,
)
from fieldops.ai.agent.state import (
    ActionProposal,
    AgentState,
    ApprovalOutcome,
    Classification,
    ConfidenceLevel,
    DiagnosticReport,
    EquipmentRef,
    EvidenceItem,
    ExecutionResult,
    Hypothesis,
    Intent,
    StepError,
    UsageRecord,
)
from fieldops.ai.providers.base import LLMClient, LLMError, Message, ModelRole, Usage
from fieldops.ai.tools.catalog import READ_TOOLS
from fieldops.ai.tools.registry import ToolContext, ToolRegistry, ToolResult
from fieldops.core.config import Settings
from fieldops.modules.equipment.models import Equipment, EquipmentModel, Site
from fieldops.modules.incidents.enums import IncidentStatus
from fieldops.modules.incidents.models import Incident
from fieldops.modules.interventions.enums import ACTION_RISK, InterventionStatus
from fieldops.observability import tracing

MAX_CLARIFICATIONS: Final = 2
MAX_HYPOTHESES: Final = 3
MAX_APPROVAL_WAITS: Final = 20
_TAG: Final = re.compile(r"\bEQ-\d{3,6}\b", re.I)
_PLANNABLE: Final = (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)


@dataclass(frozen=True, slots=True)
class AgentContext:
    """Per-run dependencies, passed to `graph.ainvoke(..., context=...)`."""

    llm: LLMClient
    tools: ToolRegistry
    tool_ctx: ToolContext
    settings: Settings


type Update = dict[str, Any]


# -- helpers -------------------------------------------------------------------------------
def _emit(event: str, **data: Any) -> None:
    """Custom stream event (no-op when the caller does not stream custom events)."""
    get_stream_writer()({"event": event, **data})


def _usage(node: str, usages: tuple[Usage, ...]) -> list[UsageRecord]:
    return [
        UsageRecord(
            node=node,
            provider=u.provider,
            model=u.model,
            role=u.role,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            latency_ms=u.latency_ms,
        )
        for u in usages
    ]


async def _generate[T: BaseModel](
    ctx: AgentContext, node: str, schema: type[T], system: str, prompt: str, role: ModelRole
) -> tuple[T | None, Update]:
    """One model call; failures become recorded errors, never exceptions in the graph."""
    with tracing.span(
        "gen_ai.generate",
        **{
            "gen_ai.operation.name": "chat",
            "gen_ai.system": ctx.llm.provider,
            "fieldops.model_role": role.value,
            "fieldops.output_schema": schema.__name__,
        },
    ) as span:
        if tracing.capture_content():
            span.set_attribute("langfuse.observation.input", tracing.content(prompt))
        try:
            result = await ctx.llm.generate_structured(
                system=system, messages=[Message("user", prompt)], schema=schema, role=role
            )
        except LLMError as exc:
            _record_usage(span, exc.usage)
            tracing.mark_error(span, "model call failed")
            return None, {
                "usage": _usage(node, exc.usage),
                "errors": [StepError(node=node, message=str(exc)[:500])],
            }
        _record_usage(span, result.usage)
        if tracing.capture_content():
            span.set_attribute(
                "langfuse.observation.output", tracing.content(result.value.model_dump_json())
            )
    return result.value, {"usage": _usage(node, result.usage)}


def _record_usage(span: Any, usages: tuple[Usage, ...]) -> None:
    if not usages:
        return
    span.set_attribute("gen_ai.request.model", usages[-1].model)
    span.set_attribute("gen_ai.usage.input_tokens", sum(u.input_tokens for u in usages))
    span.set_attribute("gen_ai.usage.output_tokens", sum(u.output_tokens for u in usages))
    span.set_attribute("fieldops.attempts", len(usages))


def _merge(*updates: Update) -> Update:
    merged: Update = {}
    for update in updates:
        for key, value in update.items():
            if key in ("usage", "errors", "tool_calls", "evidence"):
                merged[key] = [*merged.get(key, []), *value]
            else:
                merged[key] = value
    return merged


async def _tool(
    ctx: AgentContext, node: str, name: str, arguments: dict[str, Any], *, writes: bool = False
) -> tuple[ToolResult, Update]:
    _emit("tool.called", node=node, tool=name, arguments=arguments)
    result = await ctx.tools.call(name, arguments, ctx.tool_ctx, node=node, allow_writes=writes)
    _emit("tool.result", node=node, tool=name, ok=result.ok, error=result.error)
    update: Update = {"tool_calls": [result.record]}
    if not result.ok:
        update["errors"] = [StepError(node=node, tool=name, message=result.error or "failed")]
    return result, update


def assign_ids(existing: list[EvidenceItem], new: list[EvidenceItem]) -> list[EvidenceItem]:
    """Give new evidence stable per-kind ids (DOC-1, DOC-2...) and drop duplicates."""
    seen = {_identity(item) for item in existing}
    counters: dict[str, int] = {}
    for item in existing:
        counters[item.kind.value] = counters.get(item.kind.value, 0) + 1
    result = []
    for item in new:
        identity = _identity(item)
        if identity in seen:
            continue
        seen.add(identity)
        counters[item.kind.value] = counters.get(item.kind.value, 0) + 1
        result.append(
            item.model_copy(update={"id": f"{item.kind.value}-{counters[item.kind.value]}"})
        )
    return result


def _identity(item: EvidenceItem) -> str:
    source = item.source
    key = source.get("chunk_id") or source.get("reference") or source.get("tag", "")
    return f"{item.kind.value}:{key}:{source.get('hours', '')}"


# -- classification ------------------------------------------------------------------------
async def classify(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    output, update = await _generate(
        ctx,
        "classify",
        RequestClassification,
        prompts.SYSTEM_CLASSIFY,
        prompts.classify_prompt(state.request, state.clarifications),
        ModelRole.FAST,
    )
    if output is None:
        return update
    classification = Classification(
        intent=output.intent,
        incident_type=output.incident_type,
        urgency=output.urgency,
        in_scope=output.intent is not Intent.OUT_OF_SCOPE,
        reason=output.reason,
    )
    return _merge(
        update, {"classification": classification, "prompt_version": prompts.PROMPT_VERSION}
    )


def route_after_classify(state: AgentState) -> str:
    if state.classification is None or state.classification.intent is Intent.OUT_OF_SCOPE:
        return "final_report"
    if state.classification.intent is Intent.TECHNICAL_QUESTION:
        return "answer_retrieval"
    return "identify_entity"


# -- entity identification (deterministic, may ask the user) -------------------------------
async def _resolve_tags(ctx: AgentContext, tags: list[str]) -> list[EquipmentRef]:
    if not tags:
        return []
    async with ctx.tool_ctx.session_factory() as session:
        rows = await session.execute(
            select(Equipment, EquipmentModel, Site)
            .join(EquipmentModel, Equipment.model_id == EquipmentModel.id)
            .join(Site, Equipment.site_id == Site.id)
            .where(Equipment.tag.in_(tags))
            .order_by(Equipment.tag)
        )
        return [
            EquipmentRef(
                tag=e.tag,
                model_code=m.code,
                model_name=m.name,
                site_code=s.code,
                status=e.status.value,
            )
            for e, m, s in rows
        ]


async def _incident_equipment(ctx: AgentContext, reference: str) -> tuple[str | None, bool]:
    """(equipment tag, incident is still open) for an incident reference."""
    async with ctx.tool_ctx.session_factory() as session:
        row = (
            await session.execute(
                select(Equipment.tag, Incident.status)
                .join(Incident, Incident.equipment_id == Equipment.id)
                .where(Incident.reference == reference)
            )
        ).first()
    if row is None:
        return None, False
    return row[0], row[1] in (IncidentStatus.OPEN, IncidentStatus.INVESTIGATING)


async def _latest_open_incident(ctx: AgentContext, tag: str) -> str | None:
    async with ctx.tool_ctx.session_factory() as session:
        return await session.scalar(
            select(Incident.reference)
            .join(Equipment, Incident.equipment_id == Equipment.id)
            .where(
                Equipment.tag == tag,
                Incident.status.in_((IncidentStatus.OPEN, IncidentStatus.INVESTIGATING)),
            )
            .order_by(Incident.opened_at.desc())
            .limit(1)
        )


async def identify_entity(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    incident_reference = state.incident_reference
    if incident_reference is not None:
        tag, is_open = await _incident_equipment(ctx, incident_reference)
        matches = await _resolve_tags(ctx, [tag] if tag else [])
        if len(matches) == 1:
            return {
                "equipment": matches[0],
                "incident_reference": incident_reference if is_open else None,
            }

    clarifications = list(state.clarifications)
    question = ""
    candidates: list[EquipmentRef] = []
    for attempt in range(MAX_CLARIFICATIONS + 1):
        texts = [state.request, *clarifications]
        tags = list(dict.fromkeys(t.upper() for text in texts for t in _TAG.findall(text)))
        # The latest answer wins when it names equipment.
        latest = [t.upper() for t in _TAG.findall(clarifications[-1])] if clarifications else []
        candidates = await _resolve_tags(ctx, latest or tags)
        if len(candidates) == 1:
            equipment = candidates[0]
            return {
                "equipment": equipment,
                "equipment_candidates": [],
                "clarifications": clarifications,
                "clarification_question": None,
                "incident_reference": await _latest_open_incident(ctx, equipment.tag),
            }
        if candidates:
            question = (
                "Several devices match: "
                + ", ".join(c.tag for c in candidates)
                + (". Which one is affected?")
            )
        else:
            question = (
                "Which device is affected? Please give its equipment tag (for example EQ-104)."
            )
        if attempt == MAX_CLARIFICATIONS:
            break
        answer = interrupt(
            {
                "type": "clarification",
                "question": question,
                "candidates": [c.tag for c in candidates],
            }
        )
        clarifications.append(str(answer)[:500])
    return {
        "equipment": None,
        "equipment_candidates": candidates,
        "clarifications": clarifications,
        "clarification_question": question,
        "missing_information": ["The affected equipment could not be identified."],
    }


def route_after_identification(state: AgentState) -> list[str] | str:
    if state.equipment is None:
        return "final_report"
    return ["equipment_data", "document_retrieval", "incident_history"]


# -- parallel retrieval --------------------------------------------------------------------
async def equipment_data(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx, equipment = runtime.context, state.equipment
    if equipment is None:  # routing guarantees it; fail loudly if that changes
        raise RuntimeError("equipment_data reached without identified equipment")
    updates: list[Update] = []
    evidence: list[EvidenceItem] = []
    for name, arguments in (
        ("get_equipment", {"tag": equipment.tag}),
        ("get_telemetry_window", {"tag": equipment.tag}),
    ):
        result, update = await _tool(ctx, "equipment_data", name, arguments)
        updates.append(update)
        if result.output is not None:
            evidence.extend(result.output.evidence)
    return _merge(*updates, {"evidence": assign_ids([], evidence)})


def _search_query(state: AgentState) -> str:
    parts = [state.request, *state.clarifications]
    if state.equipment is not None:
        parts.append(state.equipment.model_name)
    return " ".join(parts)[:500]


async def document_retrieval(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    result, update = await _tool(
        ctx, "document_retrieval", "search_documents", {"query": _search_query(state), "top_k": 5}
    )
    evidence = result.output.evidence if result.output else []
    return _merge(update, {"evidence": assign_ids([], evidence)})


async def incident_history(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx, equipment = runtime.context, state.equipment
    if equipment is None:
        raise RuntimeError("incident_history reached without identified equipment")
    arguments: dict[str, Any] = {
        "model_code": equipment.model_code,
        "query": _search_query(state),
        "limit": 5,
    }
    if state.incident_reference:
        arguments["exclude_reference"] = state.incident_reference
    result, update = await _tool(ctx, "incident_history", "search_incident_history", arguments)
    evidence = result.output.evidence if result.output else []
    return _merge(update, {"evidence": assign_ids([], evidence)})


# -- analysis with bounded read-only tool rounds -------------------------------------------
async def analyze(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    rounds_left = ctx.settings.agent_max_analysis_rounds - state.analysis_rounds - 1
    budget_left = ctx.settings.agent_max_tool_calls - len(state.tool_calls)
    output, update = await _generate(
        ctx,
        "analyze",
        DiagnosticAnalysis,
        prompts.SYSTEM_ANALYZE,
        prompts.analyze_prompt(
            request=state.request,
            clarifications=state.clarifications,
            equipment=state.equipment,
            evidence=state.evidence,
            tool_catalog=ctx.tools.describe_read_tools(),
            rounds_left=rounds_left if budget_left > 0 else 0,
        ),
        ModelRole.MAIN,
    )
    rounds = state.analysis_rounds + 1
    if output is None:
        return _merge(update, {"analysis_rounds": rounds, "pending_tool_requests": []})
    requests = [r.model_dump() for r in output.tool_requests]
    if requests and rounds_left > 0 and budget_left > 0:
        return _merge(
            update, {"analysis_rounds": rounds, "pending_tool_requests": requests[:budget_left]}
        )
    if requests:
        update = _merge(
            update,
            {"errors": [StepError(node="analyze", message="Tool requests ignored: budget spent.")]},
        )
    hypotheses = [
        Hypothesis(**draft.model_dump()) for draft in output.hypotheses[: MAX_HYPOTHESES + 2]
    ]
    return _merge(
        update,
        {
            "analysis_rounds": rounds,
            "pending_tool_requests": [],
            "hypotheses": hypotheses,
            "missing_information": output.missing_information,
        },
    )


def route_after_analysis(state: AgentState) -> str:
    return "run_tools" if state.pending_tool_requests else "validate_evidence"


async def run_tools(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    updates: list[Update] = []
    collected: list[EvidenceItem] = []
    for request in state.pending_tool_requests:
        name = str(request.get("tool", ""))
        if name not in READ_TOOLS:  # the schema already restricts it; defence in depth
            updates.append(
                {"errors": [StepError(node="run_tools", tool=name, message="Not a read tool.")]}
            )
            continue
        result, update = await _tool(ctx, "run_tools", name, dict(request.get("arguments", {})))
        updates.append(update)
        if result.output is not None:
            collected.extend(result.output.evidence)
    new = assign_ids(state.evidence, collected)
    return _merge(*updates, {"evidence": new, "pending_tool_requests": []})


# -- deterministic evidence validation and confidence --------------------------------------
async def validate_evidence(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    known = state.evidence_ids()
    evidence = state.evidence_by_id()
    hypotheses = [strip_unknown_evidence(h, known) for h in state.hypotheses]
    assessments = [assess(h, evidence=evidence, equipment=state.equipment) for h in hypotheses]
    ranked = rank(assessments)[:MAX_HYPOTHESES]
    by_title = {h.title: h for h in hypotheses}
    ordered = [by_title[a.hypothesis_title] for a in ranked if a.hypothesis_title in by_title]
    return {"hypotheses": ordered, "assessments": ranked}


def route_after_validation(state: AgentState) -> str:
    if state.assessments and state.assessments[0].level in _PLANNABLE:
        return "plan_actions"
    return "final_report"


# -- action planning (closed catalog, validated by code) -----------------------------------
async def plan_actions(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    hypothesis, assessment = state.hypotheses[0], state.assessments[0]
    output, update = await _generate(
        ctx,
        "plan_actions",
        ActionPlan,
        prompts.SYSTEM_PLAN,
        prompts.plan_prompt(
            equipment=state.equipment,
            hypothesis=hypothesis,
            assessment=assessment,
            evidence=state.evidence,
            incident_reference=state.incident_reference,
        ),
        ModelRole.MAIN,
    )
    if output is None:
        return update
    known = state.evidence_ids()
    proposals: list[ActionProposal] = []
    errors: list[StepError] = []
    for draft in output.proposals:
        cited = [i for i in dict.fromkeys(draft.evidence_ids) if i in known]
        if not cited:
            errors.append(
                StepError(
                    node="plan_actions",
                    message=f"Discarded {draft.action_type.value}: it cites no known evidence.",
                )
            )
            continue
        if any(p.action_type is draft.action_type for p in proposals):
            continue
        proposals.append(
            ActionProposal(
                action_type=draft.action_type,
                risk_level=ACTION_RISK[draft.action_type],  # risk is policy, not model output
                rationale=draft.rationale,
                evidence_ids=cited,
            )
        )
    result_update: Update = {
        "recommended_steps": output.recommended_steps,
        "errors": errors,
    }
    if proposals and state.incident_reference:
        first = proposals[0]
        result, tool_update = await _tool(
            ctx,
            "plan_actions",
            "propose_intervention",
            {
                "incident_reference": state.incident_reference,
                "action_type": first.action_type.value,
                "rationale": first.rationale,
                "proposal": {
                    "hypothesis": hypothesis.title,
                    "confidence": assessment.level.value,
                    "evidence_ids": first.evidence_ids,
                    "prompt_version": prompts.PROMPT_VERSION,
                },
                "ttl_hours": ctx.settings.intervention_expiry_hours,
            },
            writes=True,
        )
        if result.output is not None:
            reference = str(result.output.data["reference"])
            proposals[0] = first.model_copy(update={"intervention_reference": reference})
        result_update = _merge(result_update, tool_update)
    return _merge(update, result_update, {"proposals": proposals})


def route_after_planning(state: AgentState) -> str:
    if state.proposals and state.proposals[0].intervention_reference:
        return "human_approval"
    return "final_report"


# -- human approval (interrupt; the database decision is the source of truth) ---------------
async def human_approval(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    proposal = state.proposals[0]
    reference = proposal.intervention_reference
    if reference is None:
        raise RuntimeError("human_approval reached without a submitted proposal")
    updates: list[Update] = []
    data: dict[str, Any] = {}
    for _ in range(MAX_APPROVAL_WAITS):
        result, update = await _tool(
            ctx, "human_approval", "get_intervention_status", {"reference": reference}, writes=True
        )
        updates.append(update)
        if result.output is None:
            break
        data = result.output.data
        if data["status"] != InterventionStatus.PENDING_APPROVAL.value:
            break
        interrupt(
            {
                "type": "approval_required",
                "intervention_reference": reference,
                "action_type": proposal.action_type.value,
                "risk_level": proposal.risk_level.value,
                "expires_at": data.get("expires_at"),
            }
        )
    approval = data.get("approval") or {}
    outcome = ApprovalOutcome(
        intervention_reference=reference,
        status=str(data.get("status", "UNKNOWN")),
        decided_by=approval.get("decided_by"),
        comment=approval.get("comment"),
    )
    return _merge(*updates, {"approval": outcome})


def route_after_approval(state: AgentState) -> str:
    approved = state.approval is not None and state.approval.status == "APPROVED"
    return "execute_action" if approved else "final_report"


async def execute_action(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    if state.approval is None:
        raise RuntimeError("execute_action reached without an approval")
    reference = state.approval.intervention_reference
    result, update = await _tool(
        ctx, "execute_action", "execute_intervention", {"reference": reference}, writes=True
    )
    if result.output is None:
        execution = ExecutionResult(
            intervention_reference=reference, status="FAILED", detail=result.error or "failed"
        )
    else:
        data = result.output.data
        detail = (data.get("execution_result") or {}).get("detail", "")
        execution = ExecutionResult(
            intervention_reference=reference,
            status=str(data["status"]),
            detail=str(detail),
            executed_at=data.get("executed_at"),
        )
    return _merge(update, {"execution": execution})


# -- technical questions -------------------------------------------------------------------
async def answer_retrieval(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    return await document_retrieval(state, runtime)


async def answer(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    output, update = await _generate(
        ctx,
        "answer",
        TechnicalAnswer,
        prompts.SYSTEM_ANSWER,
        prompts.answer_prompt(state.request, state.evidence),
        ModelRole.MAIN,
    )
    if output is None:
        return update
    known = state.evidence_ids()
    cited = [i for i in output.cited_evidence_ids if i in known]
    missing = ["The documentation available to you does not answer this question."]
    return _merge(
        update,
        {
            "answer": output.answer,
            "answer_evidence_ids": cited,
            "missing_information": missing if output.unanswered or not cited else [],
        },
    )


# -- final report (assembled by code; only the summary wording comes from the model) -------
def _outcome(state: AgentState) -> str:
    if state.classification is None:
        return "FAILED"
    if state.classification.intent is Intent.OUT_OF_SCOPE:
        return "OUT_OF_SCOPE"
    if state.classification.intent is Intent.TECHNICAL_QUESTION:
        return "ANSWERED" if state.answer and state.answer_evidence_ids else "NEEDS_INFORMATION"
    if state.equipment is None:
        return "NEEDS_INFORMATION"
    if not state.assessments or state.assessments[0].level is ConfidenceLevel.INSUFFICIENT:
        return "INSUFFICIENT_EVIDENCE"
    return "DIAGNOSED"


def _template_summary(outcome: str, state: AgentState) -> str:
    match outcome:
        case "OUT_OF_SCOPE":
            return "This request is outside the scope of FieldOps AI (field equipment support)."
        case "FAILED":
            return "The request could not be processed; see errors."
        case "NEEDS_INFORMATION":
            return state.clarification_question or "More information is needed."
        case "INSUFFICIENT_EVIDENCE":
            return "The evidence collected does not support a diagnosis with confidence."
        case "ANSWERED":
            return state.answer or ""
    cause = state.hypotheses[0].title if state.hypotheses else "unknown"
    level = state.assessments[0].level.value if state.assessments else "INSUFFICIENT"
    return f"Most probable cause: {cause} (confidence {level})."


async def final_report(state: AgentState, runtime: Runtime[AgentContext]) -> Update:
    ctx = runtime.context
    outcome = _outcome(state)
    evidence = state.evidence_by_id()
    proposal = state.proposals[0] if state.proposals else None
    update: Update = {}
    summary: str
    generated_by = "template"
    if outcome in ("DIAGNOSED", "INSUFFICIENT_EVIDENCE"):
        facts = prompts.ReportFacts(
            outcome=outcome,
            equipment=state.equipment,
            causes=[
                f"{h.title} (confidence {a.level.value})"
                for h, a in zip(state.hypotheses, state.assessments, strict=False)
            ],
            proposal=proposal,
            approval=state.approval.status if state.approval else None,
            execution=f"{state.execution.status}: {state.execution.detail}"
            if state.execution
            else None,
            missing=state.missing_information,
        )
        wording, update = await _generate(
            ctx,
            "final_report",
            ReportWording,
            prompts.SYSTEM_REPORT,
            prompts.report_prompt(facts),
            ModelRole.FAST,
        )
        if wording is not None:
            summary = wording.summary
            generated_by = f"{ctx.llm.provider}/{state_model(update)}"
        else:
            summary = _template_summary(outcome, state)
    elif outcome == "ANSWERED":
        summary = state.answer or ""
        generated_by = f"{ctx.llm.provider}/answer"
    else:
        summary = _template_summary(outcome, state)

    cited = {i for h in state.hypotheses for i in h.supporting_evidence_ids}
    cited |= set(state.answer_evidence_ids)
    unsupported = list(state.missing_information)
    for h in state.hypotheses:
        if h.unknown_evidence_ids:
            unsupported.append(
                f"'{h.title}' cited evidence that does not exist (removed): "
                + ", ".join(h.unknown_evidence_ids)
            )
    for a in state.assessments[:1]:
        unsupported += [f"{c.code} not met: {c.detail}" for c in a.criteria if not c.met]

    errors = [e for e in state.errors] + list(update.get("errors", []))
    report = DiagnosticReport(
        outcome=outcome,
        summary=summary,
        equipment=state.equipment,
        probable_causes=[
            {
                "title": h.title,
                "confidence": a.level.value,
                "criteria": [c.model_dump(mode="json") for c in a.criteria],
                "supporting_evidence_ids": h.supporting_evidence_ids,
                "contradicting_evidence_ids": h.contradicting_evidence_ids,
                "expected_signals": [s.model_dump(mode="json") for s in h.expected_signals],
            }
            for h, a in zip(state.hypotheses, state.assessments, strict=False)
        ],
        retrieved_evidence=[
            {"id": e.id, "kind": e.kind.value, "title": e.title, "source": e.source}
            for e in state.evidence
        ],
        model_interpretation=[f"{h.title}: {h.explanation}" for h in state.hypotheses],
        unsupported_or_missing=unsupported,
        documentation_refs=[
            {"id": i, **evidence[i].source}
            for i in sorted(cited)
            if i in evidence and evidence[i].kind.value == "DOC"
        ],
        historical_incidents=[
            {"id": i, **evidence[i].source}
            for i in sorted(cited)
            if i in evidence and evidence[i].kind.value == "INC"
        ],
        recommended_actions=state.recommended_steps,
        proposed_intervention=proposal.model_dump(mode="json") if proposal else None,
        approval=state.approval,
        execution=state.execution,
        errors=[f"{e.node}{'/' + e.tool if e.tool else ''}: {e.message}" for e in errors],
        generated_by=generated_by,
    )
    return _merge(update, {"report": report})


def state_model(update: Update) -> str:
    usage = update.get("usage") or []
    return usage[-1].model if usage else "unknown"
