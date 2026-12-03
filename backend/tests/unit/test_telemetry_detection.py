"""Telemetry pattern detectors (criterion C2 of the confidence rubric).

Two levels: hand-built series for each pattern, and a measured detection rate against the
synthetic generator, whose ground truth (failure-mode signatures) is known.
"""

import math
import random
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from fieldops.ai.agent.state import SignalPattern
from fieldops.ai.agent.telemetry import DEFAULT_WINDOW, Reading, detect, summarize
from fieldops.synthetic.catalog import FAILURE_MODES, MODELS
from fieldops.synthetic.generator import generate_dataset

NOW = datetime(2026, 12, 3, 12, tzinfo=UTC)
HOURS = 168


def _series(values: list[float], *, end: datetime = NOW) -> list[Reading]:
    start = end - timedelta(hours=len(values))
    return [Reading(start + timedelta(hours=i + 1), v) for i, v in enumerate(values)]


def _noise(seed: int, nominal: float, jitter: float) -> list[float]:
    rng = random.Random(seed)  # noqa: S311 - reproducible test noise
    return [nominal + rng.gauss(0, jitter) for _ in range(HOURS)]


def test_no_readings_means_stops() -> None:
    assert detect([], NOW) == {SignalPattern.STOPS}


def test_silence_means_stops() -> None:
    readings = _series(_noise(1, 12.0, 0.1), end=NOW - timedelta(hours=5))
    assert SignalPattern.STOPS in detect(readings, NOW)


def test_stable_noise_shows_nothing() -> None:
    for seed in range(20):
        assert detect(_series(_noise(seed, 90.0, 5.0)), NOW) == frozenset()


def test_counter_rises() -> None:
    values = [3.0] * 120 + [3.0 + i // 4 for i in range(48)]
    assert detect(_series(values), NOW) == {SignalPattern.RISES}


def test_step_down_is_a_drop_not_a_decline() -> None:
    values = _noise(2, 120.0, 4.0)
    values[130:] = [0.0] * (HOURS - 130)
    assert detect(_series(values), NOW) == {SignalPattern.DROPS}


def test_gradual_decrease_is_a_decline() -> None:
    values = _noise(3, 12.8, 0.08)
    onset = 60
    values[onset:] = [v - 1.5 * (i + 1) / (HOURS - onset) for i, v in enumerate(values[onset:])]
    found = detect(_series(values), NOW)
    assert SignalPattern.DECLINES in found
    assert SignalPattern.DROPS not in found


def test_gradual_increase_is_a_drift() -> None:
    values = _noise(4, 150.0, 1.0)
    values[70:] = [v + 20 * (i + 1) / (HOURS - 70) for i, v in enumerate(values[70:])]
    assert detect(_series(values), NOW) == {SignalPattern.DRIFTS}


def test_isolated_outliers_are_spikes() -> None:
    values = _noise(5, 148.0, 0.6)
    for index in (150, 155, 160, 164):
        values[index] = 550.0
    assert detect(_series(values), NOW) == {SignalPattern.SPIKES}


def test_daily_cycle_is_not_a_fault() -> None:
    rng = random.Random(6)  # noqa: S311 - reproducible test noise
    start = NOW - timedelta(hours=HOURS)
    readings = []
    for i in range(HOURS):
        at = start + timedelta(hours=i + 1)
        daylight = max(0.0, math.sin(math.pi * (at.hour - 6) / 12))
        readings.append(Reading(at, max(0.0, 120 * daylight + rng.gauss(0, 25))))
    assert detect(readings, NOW) == frozenset()


def test_summarize_skips_metrics_without_readings() -> None:
    points = [(r.recorded_at, "supply_v", r.value) for r in _series(_noise(7, 12.0, 0.1))]
    summaries = summarize(points, NOW, ["supply_v", "reboot_count"])
    assert [s.metric for s in summaries] == ["supply_v"]
    assert summaries[0].count == HOURS


# -- measured against the synthetic generator ----------------------------------------------
SEEDS = range(1, 11)
# Measured on seeds 1-10 when the detectors were tuned (82/94 signatures, 4 false signals
# on 514 healthy devices). The floors below leave a small margin, not a free pass.
MIN_SIGNATURE_RECALL = 0.85
MAX_FALSE_SIGNAL_RATE = 0.015


def _measure() -> tuple[int, int, int, int]:
    detected = total = false_signals = healthy = 0
    for seed in SEEDS:
        data = generate_dataset(seed, reference_time=NOW)
        equipment = {e.tag: e for e in data.equipment}
        points: dict[str, list[tuple[datetime, str, float]]] = defaultdict(list)
        for r in data.telemetry:
            if r.recorded_at >= NOW - DEFAULT_WINDOW:
                points[r.equipment_tag].append((r.recorded_at, r.metric, r.value))
        open_incidents = [i for i in data.incidents if i.resolved_at is None]
        faulty = {i.equipment_tag for i in open_incidents}
        for incident in open_incidents:
            failure = FAILURE_MODES[incident.ground_truth_failure_mode]
            metrics = [m.name for m in MODELS[equipment[incident.equipment_tag].model_code].metrics]
            observed = {
                s.metric: s.observed
                for s in summarize(points[incident.equipment_tag], NOW, metrics)
            }
            for signature in failure.signatures:
                targets = metrics if signature.metric == "*" else [signature.metric]
                total += 1
                detected += all(
                    SignalPattern(signature.pattern.value)
                    in observed.get(metric, frozenset({SignalPattern.STOPS}))
                    for metric in targets
                )
        for tag, device in equipment.items():
            if tag in faulty or device.status.value == "OFFLINE":
                continue  # offline devices (downstream of a fault) legitimately STOP
            healthy += 1
            false_signals += sum(len(s.observed) > 0 for s in summarize(points[tag], NOW, []))
    return detected, total, false_signals, healthy


def test_detection_rate_on_synthetic_failures() -> None:
    detected, total, false_signals, healthy = _measure()
    assert total > 50
    assert detected / total >= MIN_SIGNATURE_RECALL, (detected, total)
    assert false_signals / healthy <= MAX_FALSE_SIGNAL_RATE, (false_signals, healthy)


def test_scenario_device_shows_the_expected_signals() -> None:
    """EQ-104 (the demo scenario) reboots after a firmware update, then goes silent."""
    data = generate_dataset(42, reference_time=NOW)
    points = [
        (r.recorded_at, r.metric, r.value)
        for r in data.telemetry
        if r.equipment_tag == "EQ-104" and r.recorded_at >= NOW - DEFAULT_WINDOW
    ]
    observed = {s.metric: s.observed for s in summarize(points, NOW, [])}
    assert SignalPattern.RISES in observed["reboot_count"]
    assert all(SignalPattern.STOPS in patterns for patterns in observed.values())
