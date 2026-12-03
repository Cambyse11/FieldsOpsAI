"""Evidence-based confidence rubric (ADR-0006, docs/architecture.md "Confidence model").

The model never outputs a probability. It proposes hypotheses that cite evidence IDs and
the telemetry signals it expects; this module decides, criterion by criterion, what the
cited evidence actually supports. Every criterion records whether code decided it or
whether it rests on the model's judgment.

Evidence `facts` contract (filled by the retrieval nodes, never by the model):

- TEL: `{"observed": {metric: [SignalPattern, ...]}}` (a metric without readings: STOPS)
- DOC: `{"model_codes": [model code, ...]}`
- INC: `{"resolved": bool, "model_code": str, "root_cause": str | None}`
"""

from fieldops.ai.agent.state import (
    ConfidenceAssessment,
    ConfidenceLevel,
    Criterion,
    CriterionSource,
    EquipmentRef,
    EvidenceItem,
    EvidenceKind,
    Hypothesis,
)


def strip_unknown_evidence(hypothesis: Hypothesis, known_ids: set[str]) -> Hypothesis:
    """Remove cited IDs that do not exist in this run (and record them for the report)."""
    cited = [*hypothesis.supporting_evidence_ids, *hypothesis.contradicting_evidence_ids]
    unknown = sorted(
        {i for i in cited if i not in known_ids} | set(hypothesis.unknown_evidence_ids)
    )
    return hypothesis.model_copy(
        update={
            "supporting_evidence_ids": _known(hypothesis.supporting_evidence_ids, known_ids),
            "contradicting_evidence_ids": _known(hypothesis.contradicting_evidence_ids, known_ids),
            "unknown_evidence_ids": unknown,
        }
    )


def _known(ids: list[str], known_ids: set[str]) -> list[str]:
    return list(dict.fromkeys(i for i in ids if i in known_ids))  # dedupe, keep order


def _cited(
    hypothesis: Hypothesis, evidence: dict[str, EvidenceItem], kind: EvidenceKind
) -> list[EvidenceItem]:
    return [
        evidence[i]
        for i in hypothesis.supporting_evidence_ids
        if i in evidence and evidence[i].kind is kind
    ]


def _c1(equipment: EquipmentRef | None) -> Criterion:
    met = equipment is not None
    detail = (
        f"{equipment.tag} ({equipment.model_code}) resolved from the request"
        if equipment is not None
        else "No single equipment record matches the request"
    )
    return Criterion(
        code="C1",
        label="Equipment unambiguously identified",
        met=met,
        source=CriterionSource.RULE,
        detail=detail,
    )


def _c2(hypothesis: Hypothesis, evidence: dict[str, EvidenceItem]) -> Criterion:
    label = "Observed telemetry consistent with the cause"
    telemetry = _cited(hypothesis, evidence, EvidenceKind.TELEMETRY)
    if not hypothesis.expected_signals:
        detail = "The hypothesis names no telemetry signal that could be checked"
        return Criterion(
            code="C2", label=label, met=False, source=CriterionSource.RULE, detail=detail
        )
    if not telemetry:
        detail = "No telemetry evidence is cited"
        return Criterion(
            code="C2", label=label, met=False, source=CriterionSource.RULE, detail=detail
        )
    observed: dict[str, set[str]] = {}
    for item in telemetry:
        for metric, patterns in item.facts.get("observed", {}).items():
            observed.setdefault(metric, set()).update(str(p) for p in patterns)
    checks = []
    for signal in hypothesis.expected_signals:
        seen = signal.pattern.value in observed.get(signal.metric, set())
        checks.append((f"{signal.metric} {signal.pattern.value}", seen))
    met = all(seen for _, seen in checks)
    detail = "; ".join(f"{name}: {'observed' if seen else 'not observed'}" for name, seen in checks)
    return Criterion(
        code="C2",
        label=label,
        met=met,
        source=CriterionSource.RULE,
        detail=f"Signals proposed by the model, checked by code: {detail}",
    )


def _c3(
    hypothesis: Hypothesis, evidence: dict[str, EvidenceItem], equipment: EquipmentRef | None
) -> Criterion:
    model_code = equipment.model_code if equipment else None
    documents = _cited(hypothesis, evidence, EvidenceKind.DOCUMENT)
    matching = [d for d in documents if model_code in d.facts.get("model_codes", [])]
    if matching:
        detail = f"Cited documentation for model {model_code}: " + ", ".join(d.id for d in matching)
    elif documents:
        detail = f"Cited documents do not cover model {model_code}"
    else:
        detail = "No documentation is cited"
    return Criterion(
        code="C3",
        label="Documentation describes this failure mode for this equipment model",
        met=bool(matching),
        source=CriterionSource.RULE,
        detail=detail,
    )


def _c4(
    hypothesis: Hypothesis, evidence: dict[str, EvidenceItem], equipment: EquipmentRef | None
) -> Criterion:
    model_code = equipment.model_code if equipment else None
    incidents = _cited(hypothesis, evidence, EvidenceKind.INCIDENT)
    confirmed = [
        i
        for i in incidents
        if i.facts.get("resolved")
        and i.facts.get("root_cause")
        and i.facts.get("model_code") == model_code
    ]
    if confirmed:
        detail = (
            "Resolved incident(s) with a confirmed root cause on the same model: "
            + ", ".join(i.id for i in confirmed)
            + ". That the root cause is the same one is the model's judgment."
        )
    elif incidents:
        detail = "Cited incidents are unresolved, have no confirmed root cause, or another model"
    else:
        detail = "No historical incident is cited"
    return Criterion(
        code="C4",
        label="Historical incident with the same confirmed root cause on the same model",
        met=bool(confirmed),
        source=CriterionSource.MODEL if confirmed else CriterionSource.RULE,
        detail=detail,
    )


def _c5(hypothesis: Hypothesis) -> Criterion:
    contradicting = hypothesis.contradicting_evidence_ids
    detail = (
        "Contradicting evidence: " + ", ".join(contradicting)
        if contradicting
        else "No cited evidence contradicts the hypothesis"
    )
    return Criterion(
        code="C5",
        label="No contradicting evidence",
        met=not contradicting,
        # The model decides what contradicts; code only checks that the IDs exist.
        source=CriterionSource.MODEL,
        detail=detail,
    )


def level_for(criteria: dict[str, bool], *, supported: bool) -> ConfidenceLevel:
    c1, c2, c3, c4, c5 = (criteria[c] for c in ("C1", "C2", "C3", "C4", "C5"))
    if not (c1 and supported):
        return ConfidenceLevel.INSUFFICIENT
    if c2 and (c3 or c4) and c5:
        return ConfidenceLevel.HIGH
    if (c2 or c3 or c4) and c5:
        return ConfidenceLevel.MEDIUM
    if c2 or c3 or c4:
        return ConfidenceLevel.LOW  # some support, but contradictions exist
    return ConfidenceLevel.INSUFFICIENT


def assess(
    hypothesis: Hypothesis,
    *,
    evidence: dict[str, EvidenceItem],
    equipment: EquipmentRef | None,
) -> ConfidenceAssessment:
    """Score one hypothesis. Unknown evidence IDs must already be stripped."""
    criteria = [
        _c1(equipment),
        _c2(hypothesis, evidence),
        _c3(hypothesis, evidence, equipment),
        _c4(hypothesis, evidence, equipment),
        _c5(hypothesis),
    ]
    supported = any(i in evidence for i in hypothesis.supporting_evidence_ids)
    level = level_for({c.code: c.met for c in criteria}, supported=supported)
    return ConfidenceAssessment(hypothesis_title=hypothesis.title, level=level, criteria=criteria)


_ORDER = list(ConfidenceLevel)  # HIGH, MEDIUM, LOW, INSUFFICIENT


def rank(assessments: list[ConfidenceAssessment]) -> list[ConfidenceAssessment]:
    """Most confident first (stable for equal levels, so the model's order breaks ties)."""
    return sorted(assessments, key=lambda a: _ORDER.index(a.level))
