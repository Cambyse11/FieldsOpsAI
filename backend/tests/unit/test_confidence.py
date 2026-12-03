"""Confidence rubric: every level and every criterion, decided from evidence facts."""

import pytest

from fieldops.ai.agent.confidence import assess, level_for, rank, strip_unknown_evidence
from fieldops.ai.agent.state import (
    ConfidenceLevel,
    CriterionSource,
    EquipmentRef,
    EvidenceItem,
    EvidenceKind,
    Hypothesis,
    SignalPattern,
    TelemetrySignal,
)

EQUIPMENT = EquipmentRef(
    tag="EQ-104", model_code="TS-DAQ-200", model_name="DAQ", site_code="SITE-A", status="OFFLINE"
)


def _item(id_: str, kind: EvidenceKind, **facts: object) -> EvidenceItem:
    return EvidenceItem(id=id_, kind=kind, title=id_, content="...", facts=dict(facts))


EVIDENCE = {
    item.id: item
    for item in (
        _item("EQ-1", EvidenceKind.EQUIPMENT),
        _item(
            "TEL-1",
            EvidenceKind.TELEMETRY,
            observed={"reboot_count": ["RISES", "STOPS"], "supply_v": ["STOPS"]},
        ),
        _item("DOC-1", EvidenceKind.DOCUMENT, model_codes=["TS-DAQ-200"]),
        _item("DOC-2", EvidenceKind.DOCUMENT, model_codes=["TS-PZ-110"]),
        _item(
            "INC-1",
            EvidenceKind.INCIDENT,
            resolved=True,
            model_code="TS-DAQ-200",
            root_cause="Firmware 3.2.0 watchdog loop",
        ),
        _item("INC-2", EvidenceKind.INCIDENT, resolved=False, model_code="TS-DAQ-200"),
    )
}
REBOOTS = [TelemetrySignal(metric="reboot_count", pattern=SignalPattern.RISES)]


def _hypothesis(
    supporting: list[str],
    *,
    contradicting: list[str] | None = None,
    signals: list[TelemetrySignal] | None = None,
) -> Hypothesis:
    return Hypothesis(
        title="Firmware watchdog reboot loop",
        explanation="...",
        supporting_evidence_ids=supporting,
        contradicting_evidence_ids=contradicting or [],
        expected_signals=REBOOTS if signals is None else signals,
    )


def _met(h: Hypothesis, equipment: EquipmentRef | None = EQUIPMENT) -> dict[str, bool]:
    return {c.code: c.met for c in assess(h, evidence=EVIDENCE, equipment=equipment).criteria}


def test_high_needs_telemetry_plus_documentation_or_history() -> None:
    h = _hypothesis(["TEL-1", "DOC-1"])
    assert assess(h, evidence=EVIDENCE, equipment=EQUIPMENT).level is ConfidenceLevel.HIGH
    h = _hypothesis(["TEL-1", "INC-1"])
    assert assess(h, evidence=EVIDENCE, equipment=EQUIPMENT).level is ConfidenceLevel.HIGH


def test_medium_with_documentation_only() -> None:
    h = _hypothesis(["DOC-1"], signals=[])
    assessment = assess(h, evidence=EVIDENCE, equipment=EQUIPMENT)
    assert assessment.level is ConfidenceLevel.MEDIUM


def test_low_when_supported_but_contradicted() -> None:
    h = _hypothesis(["TEL-1", "DOC-1"], contradicting=["INC-2"])
    assert assess(h, evidence=EVIDENCE, equipment=EQUIPMENT).level is ConfidenceLevel.LOW


def test_insufficient_without_identified_equipment() -> None:
    h = _hypothesis(["TEL-1", "DOC-1"])
    assert assess(h, evidence=EVIDENCE, equipment=None).level is ConfidenceLevel.INSUFFICIENT


def test_insufficient_without_any_cited_support() -> None:
    h = _hypothesis(["EQ-1"], signals=[])
    assert assess(h, evidence=EVIDENCE, equipment=EQUIPMENT).level is ConfidenceLevel.INSUFFICIENT


def test_c2_fails_when_claimed_signal_is_not_in_the_data() -> None:
    h = _hypothesis(
        ["TEL-1"], signals=[TelemetrySignal(metric="supply_v", pattern=SignalPattern.DECLINES)]
    )
    assessment = assess(h, evidence=EVIDENCE, equipment=EQUIPMENT)
    c2 = next(c for c in assessment.criteria if c.code == "C2")
    assert not c2.met
    assert "supply_v DECLINES: not observed" in c2.detail


def test_c2_fails_without_cited_telemetry_or_signals() -> None:
    assert not _met(_hypothesis(["DOC-1"]))["C2"]  # signals claimed, telemetry not cited
    assert not _met(_hypothesis(["TEL-1"], signals=[]))["C2"]  # nothing to check


def test_c3_requires_documentation_for_this_model() -> None:
    assert _met(_hypothesis(["DOC-1"]))["C3"]
    assert not _met(_hypothesis(["DOC-2"]))["C3"]


def test_c4_requires_a_resolved_incident_with_root_cause_on_the_same_model() -> None:
    criteria = assess(_hypothesis(["INC-1"]), evidence=EVIDENCE, equipment=EQUIPMENT).criteria
    c4 = next(c for c in criteria if c.code == "C4")
    assert c4.met
    assert c4.source is CriterionSource.MODEL  # "same root cause" is a judgment
    assert not _met(_hypothesis(["INC-2"]))["C4"]


def test_contradicting_ids_only_count_when_they_exist() -> None:
    h = strip_unknown_evidence(
        _hypothesis(["TEL-1", "DOC-1", "DOC-99"], contradicting=["INC-404"]), set(EVIDENCE)
    )
    assert h.supporting_evidence_ids == ["TEL-1", "DOC-1"]
    assert h.contradicting_evidence_ids == []
    assert h.unknown_evidence_ids == ["DOC-99", "INC-404"]
    assert assess(h, evidence=EVIDENCE, equipment=EQUIPMENT).level is ConfidenceLevel.HIGH


def test_strip_deduplicates_cited_ids() -> None:
    h = strip_unknown_evidence(_hypothesis(["DOC-1", "DOC-1", "TEL-1"]), set(EVIDENCE))
    assert h.supporting_evidence_ids == ["DOC-1", "TEL-1"]


@pytest.mark.parametrize(
    ("met", "expected"),
    [
        ("11111", ConfidenceLevel.HIGH),
        ("11011", ConfidenceLevel.HIGH),
        ("11101", ConfidenceLevel.HIGH),
        ("11001", ConfidenceLevel.MEDIUM),
        ("10101", ConfidenceLevel.MEDIUM),
        ("10011", ConfidenceLevel.MEDIUM),
        ("11110", ConfidenceLevel.LOW),
        ("10100", ConfidenceLevel.LOW),
        ("10001", ConfidenceLevel.INSUFFICIENT),
        ("01111", ConfidenceLevel.INSUFFICIENT),
    ],
)
def test_level_table(met: str, expected: ConfidenceLevel) -> None:
    criteria = {f"C{i + 1}": flag == "1" for i, flag in enumerate(met)}
    assert level_for(criteria, supported=True) is expected


def test_rank_puts_most_confident_first() -> None:
    low = assess(
        _hypothesis(["TEL-1"], contradicting=["INC-2"]), evidence=EVIDENCE, equipment=EQUIPMENT
    )
    high = assess(_hypothesis(["TEL-1", "DOC-1"]), evidence=EVIDENCE, equipment=EQUIPMENT)
    assert [a.level for a in rank([low, high])] == [ConfidenceLevel.HIGH, ConfidenceLevel.LOW]
