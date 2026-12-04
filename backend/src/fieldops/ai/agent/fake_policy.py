"""Rule-based demo responders for the fake LLM provider.

This is not a model. It lets the whole application run without an API key by applying
simple, documented rules to the same prompts a real model receives:

- classification: keywords;
- analysis: one hypothesis citing the telemetry, the top-ranked document and the top
  resolved incident, expecting exactly the telemetry patterns code already detected;
- planning: the action named in the cited material (rollback, replace, restart, visit),
  else a work order;
- report and answers: templates over the facts and excerpts.

Reports produced this way are labelled `fake/fake-main` so nobody mistakes them for model
output. Quality is measured with real providers in the evaluation suite, never with this.
"""

import re

from fieldops.ai.agent.prompts import parse_evidence, parse_hypothesis, parse_requests
from fieldops.ai.agent.schemas import (
    ActionPlan,
    DiagnosticAnalysis,
    HypothesisDraft,
    ProposedAction,
    ReportWording,
    RequestClassification,
    TechnicalAnswer,
)
from fieldops.ai.agent.state import Intent, SignalPattern, TelemetrySignal
from fieldops.ai.providers.fake import FakeCall, Responder
from fieldops.modules.incidents.enums import IncidentType
from fieldops.modules.interventions.enums import ActionType

_FAULT = re.compile(
    r"\b(EQ-\d+|INC-\d{4}-\d+|stopp\w*|offline|no data|not (?:sending|reporting)|fail\w*|"
    r"fault\w*|error\w*|broken|down|dead|drop\w*|battery|reboot\w*|gap\w*|alarm\w*|drift\w*|spik\w*)\b",
    re.I,
)
_QUESTION = re.compile(r"\b(how|what|which|when|why|procedure|steps?|explain|torque|spec)\b", re.I)
_DOMAIN = re.compile(
    r"\b(logger|sensor|gateway|firmware|battery|solar|modem|antenna|piezometer|"
    r"inclinometer|rain gauge|daq|telemetry|sd card|calibrat\w*|install\w*|equipment)s?\b",
    re.I,
)
_TYPES = (
    (re.compile(r"battery|solar|charg", re.I), IncidentType.BATTERY_FAILURE),
    (re.compile(r"mains|power|supply", re.I), IncidentType.POWER_INTERRUPTION),
    (
        re.compile(r"gateway|modem|signal|rssi|antenna|network", re.I),
        IncidentType.COMMUNICATION_FAILURE,
    ),
    (re.compile(r"drift|spike|reading|value", re.I), IncidentType.ABNORMAL_MEASUREMENT),
    (
        re.compile(r"logger|data|record|reboot|firmware|stopp", re.I),
        IncidentType.DATA_ACQUISITION_FAILURE,
    ),
)
_ACTIONS = (
    (re.compile(r"roll[ -]?back|rolled \w+ back", re.I), ActionType.FIRMWARE_ROLLBACK),
    (re.compile(r"replac", re.I), ActionType.REPLACE_COMPONENT),
    (re.compile(r"restart|power[- ]cycle", re.I), ActionType.REMOTE_RESTART),
    (re.compile(r"clean|inspect|site visit", re.I), ActionType.SCHEDULE_SITE_VISIT),
)
_PATTERNS = re.compile(r"^(?P<metric>[\w.]+): .*detected patterns: (?P<patterns>[A-Z, ]+)$", re.M)


def classify(call: FakeCall) -> RequestClassification:
    text = " ".join(parse_requests(call.prompt))
    if _FAULT.search(text):
        incident_type = next((t for rx, t in _TYPES if rx.search(text)), None)
        return RequestClassification(
            intent=Intent.DIAGNOSE_INCIDENT,
            incident_type=incident_type,
            reason="Demo rule: the request describes an equipment problem.",
        )
    if _QUESTION.search(text) and _DOMAIN.search(text):
        return RequestClassification(
            intent=Intent.TECHNICAL_QUESTION, reason="Demo rule: technical how-to question."
        )
    return RequestClassification(
        intent=Intent.OUT_OF_SCOPE, reason="Demo rule: no field-equipment topic recognized."
    )


def analyze(call: FakeCall) -> DiagnosticAnalysis:
    evidence = parse_evidence(call.prompt)
    signals: list[TelemetrySignal] = []
    telemetry_ids = []
    for item in evidence:
        if item.kind != "TEL":
            continue
        telemetry_ids.append(item.id)
        for match in _PATTERNS.finditer(item.content):
            for pattern in match["patterns"].split(", "):
                if pattern in SignalPattern.__members__ and len(signals) < 3:
                    signals.append(
                        TelemetrySignal(metric=match["metric"], pattern=SignalPattern(pattern))
                    )
    document = next((e for e in evidence if e.kind == "DOC"), None)
    incident = next((e for e in evidence if e.kind == "INC"), None)
    if not signals and document is None and incident is None:
        return DiagnosticAnalysis(
            missing_information=["No abnormal telemetry, documentation or similar incident found."]
        )
    if incident is not None:
        cause = re.search(r"Confirmed root cause: (.+)", incident.content)
        title = cause.group(1)[:160] if cause else incident.title[:160]
    elif document is not None:
        title = document.title.split(" - ")[-1][:160]
    else:
        title = "Abnormal telemetry without documented cause"
    supporting = [
        *[e.id for e in evidence if e.kind == "EQ"][:1],
        *(telemetry_ids if signals else []),
        *([document.id] if document else []),
        *([incident.id] if incident else []),
    ]
    return DiagnosticAnalysis(
        hypotheses=[
            HypothesisDraft(
                title=title,
                explanation=(
                    "Demo rule: combines the patterns detected in telemetry with the "
                    "top-ranked documentation and the most similar resolved incident."
                ),
                supporting_evidence_ids=supporting,
                expected_signals=signals,
            )
        ]
    )


def plan(call: FakeCall) -> ActionPlan:
    parsed = parse_hypothesis(call.prompt)
    if parsed is None:
        return ActionPlan()
    title, supporting, _ = parsed
    cited = [e for e in parse_evidence(call.prompt) if e.id in supporting]
    text = " ".join([title, *(e.content for e in cited if e.kind in ("INC", "DOC"))])
    action = next((a for rx, a in _ACTIONS if rx.search(text)), ActionType.CREATE_WORK_ORDER)
    return ActionPlan(
        proposals=[
            ProposedAction(
                action_type=action,
                rationale=f"Demo rule: '{action.value}' is the action named in the cited "
                f"material for: {title}",
                evidence_ids=supporting,
            )
        ],
        recommended_steps=["Confirm the diagnosis on site before closing the incident."],
    )


def report(call: FakeCall) -> ReportWording:
    facts = re.search(r"<facts>\n(.*?)\n</facts>", call.prompt, re.S)
    lines = facts.group(1).splitlines() if facts else []
    return ReportWording(summary=" ".join(lines)[:1500] or "No facts available.")


def answer(call: FakeCall) -> TechnicalAnswer:
    documents = [e for e in parse_evidence(call.prompt) if e.kind == "DOC"]
    if not documents:
        return TechnicalAnswer(
            answer="The available documentation does not cover this question.", unanswered=True
        )
    top = documents[0]
    excerpt = " ".join(top.content.split()[:80])
    return TechnicalAnswer(
        answer=f"According to {top.title}: {excerpt}", cited_evidence_ids=[top.id]
    )


DEMO_RESPONDERS: dict[str, Responder] = {
    RequestClassification.__name__: classify,
    DiagnosticAnalysis.__name__: analyze,
    ActionPlan.__name__: plan,
    ReportWording.__name__: report,
    TechnicalAnswer.__name__: answer,
}
