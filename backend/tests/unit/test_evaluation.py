"""Scoring helpers of the evaluation runners (pure functions, no database)."""

from fieldops.evaluation.agent import GroundTruth, cause_matches, mode_of_title
from fieldops.evaluation.common import percentile
from fieldops.evaluation.compare import compare
from fieldops.synthetic.catalog import FAILURE_MODES

WATCHDOG = "FM-DAQ-FW-WATCHDOG"
SD = "FM-DAQ-SD-CORRUPT"


def test_percentile_is_nearest_rank() -> None:
    assert percentile([], 50) is None
    assert percentile([5.0], 95) == 5.0
    assert percentile([float(v) for v in range(1, 101)], 95) == 95.0
    assert percentile([3.0, 1.0, 2.0], 50) == 2.0


def test_a_title_naming_a_mode_is_scored_by_that_mode() -> None:
    mode = FAILURE_MODES[WATCHDOG]
    assert mode_of_title(mode.name.upper()) == WATCHDOG
    truth = GroundTruth({})
    assert cause_matches({"title": mode.root_cause}, {}, WATCHDOG, truth)
    # Naming another mode is wrong even when the gold guide is cited.
    cites_gold = {"DOC-1": {"document_reference": "TS-DAQ-SD-CORRUPT"}}
    cause = {"title": mode.name, "supporting_evidence_ids": ["DOC-1"]}
    assert not cause_matches(cause, cites_gold, SD, truth)


def test_an_untyped_title_is_scored_by_its_citations() -> None:
    truth = GroundTruth({"INC-2026-0001": SD})
    cause = {"title": "Something odd", "supporting_evidence_ids": ["INC-1"]}
    incident = {"INC-1": {"type": "incident", "reference": "INC-2026-0001"}}
    assert cause_matches(cause, incident, SD, truth)
    assert not cause_matches(cause, incident, WATCHDOG, truth)
    assert not cause_matches({"title": "Something odd"}, {}, SD, truth)


def _report(passed: dict[str, bool], rate: float) -> dict[str, object]:
    return {
        "git_sha": "abc",
        "generated_at": "now",
        "config": {"llm_provider": "fake"},
        "agent": {"pass_rate": rate},
        "retrieval": {"modes": [{"mode": "hybrid_rerank", "mrr": 0.5}]},
        "scenarios": [{"id": k, "passed": v} for k, v in passed.items()],
    }


def test_compare_lists_changed_scenarios() -> None:
    text = compare(_report({"A": False, "B": True}, 0.5), _report({"A": True, "B": True}, 1.0))
    assert "A: FAIL -> PASS" in text
    assert "B:" not in text
    assert "+0.5000" in text
