"""Deterministic telemetry pattern detection.

The model may *claim* that a failure would show a given signal (e.g. `reboot_count RISES`);
code decides whether the data actually shows it. This is a documented rule check, not
anomaly detection, and it is tuned for hourly readings:

- the **baseline** is the oldest third of the window in whole days, so the window must reach
  back before the onset of the fault (the agent fetches 7 days by default);
- with at least two baseline days, an **hour-of-day profile** is removed first, so daily
  cycles (solar power) do not look like faults;
- a **level shift** is tested on the median of the last day (z-test) and of the last 6
  readings (beyond the baseline spread), with a minimum relative change;
- a shift is a **step** (DROPS) or **gradual** (DECLINES / DRIFTS) depending on which of a
  two-level or a hinge-ramp least-squares model fits better;
- the spread is the baseline standard deviation; block levels are medians, so spikes in
  recent data are reported as SPIKES rather than as a shift.

Detection rates against the synthetic failure catalog are measured in
`tests/unit/test_telemetry_detection.py`; weak signals on noisy sensors are missed by design
rather than guessed.
"""

import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

from fieldops.ai.agent.state import SignalPattern

SILENCE_THRESHOLD = timedelta(hours=2)  # hourly reporting: 2 missed readings
DEFAULT_WINDOW = timedelta(days=7)
MIN_READINGS = 12
HOURS_PER_DAY = 24
LONG_BLOCK = 24  # last day, z-tested against the baseline
SHIFT_Z = 3.0
SHORT_BLOCK = 6  # last hours, must sit beyond the baseline spread
SHORT_SHIFT_SIGMAS = 4.0
MIN_RELATIVE_SHIFT = 0.05  # every shift must also exceed 5 % of the baseline level
SPIKE_SIGMAS = 8.0
MIN_RELATIVE_SPIKE = 0.25
MIN_SPIKES = 2
TRIM = 0.1  # trimmed mean: drop 10 % at each end


@dataclass(frozen=True, slots=True)
class Reading:
    recorded_at: datetime
    value: float


@dataclass(frozen=True, slots=True)
class MetricSummary:
    metric: str
    count: int
    first: float
    last: float
    minimum: float
    maximum: float
    last_at: datetime
    observed: frozenset[SignalPattern]


def _trimmed_mean(values: list[float]) -> float:
    ordered = sorted(values)
    cut = int(len(ordered) * TRIM)
    return statistics.fmean(ordered[cut : len(ordered) - cut] or ordered)


def _spread(values: list[float]) -> float:
    # Plain standard deviation of the baseline: if a fault already started inside the
    # baseline, the spread grows and the detector becomes more conservative, not less.
    return statistics.pstdev(values)


def _baseline_length(count: int) -> int:
    """Oldest third of the window, in whole days when possible."""
    third = count // 3
    if third >= HOURS_PER_DAY:
        return third // HOURS_PER_DAY * HOURS_PER_DAY
    return max(MIN_READINGS // 2, third)


def _deseasonalize(readings: list[Reading], baseline_length: int) -> tuple[list[float], float]:
    """Residuals after removing the baseline's hour-of-day profile, and their spread.

    Without two full baseline days the profile is a constant (the baseline median).
    """
    baseline = readings[:baseline_length]
    days = baseline_length // HOURS_PER_DAY
    by_hour: dict[int, list[float]] = defaultdict(list)
    for reading in baseline:
        by_hour[reading.recorded_at.hour].append(reading.value)
    if days >= 2 and len(by_hour) == HOURS_PER_DAY:
        profile = {hour: statistics.fmean(values) for hour, values in by_hour.items()}
        residuals = [r.value - profile[r.recorded_at.hour] for r in readings]
        # Baseline residuals are measured against a profile they contributed to: correct
        # the spread for the k samples averaged per hour.
        sigma = _spread(residuals[:baseline_length]) / math.sqrt(1 - 1 / days)
        return residuals, sigma
    center = statistics.median(r.value for r in baseline)
    residuals = [r.value - center for r in readings]
    return residuals, _spread(residuals[:baseline_length])


def _level_shift(residuals: list[float], sigma: float, level: float) -> float:
    """Shift of the recent level from the baseline, or 0.0 when not significant."""
    candidates = (
        (LONG_BLOCK, SHIFT_Z * 1.25 * sigma / math.sqrt(LONG_BLOCK)),  # SE of a median
        (SHORT_BLOCK, SHORT_SHIFT_SIGMAS * sigma),
    )
    for n, threshold in candidates:
        if len(residuals) < n * 2:
            continue
        shift = statistics.median(residuals[-n:])  # robust to spikes
        if abs(shift) > threshold and abs(shift) > MIN_RELATIVE_SHIFT * level:
            return shift
    return 0.0


def _step_error(values: list[float]) -> float:
    """Least-squares error of the best two-level model (constant, then another constant)."""
    n = len(values)
    total, total_sq = sum(values), sum(v * v for v in values)
    best = math.inf
    prefix = prefix_sq = 0.0
    for k in range(1, n):
        prefix += values[k - 1]
        prefix_sq += values[k - 1] ** 2
        left = prefix_sq - prefix**2 / k
        right = (total_sq - prefix_sq) - (total - prefix) ** 2 / (n - k)
        best = min(best, left + right)
    return best


def _ramp_error(values: list[float]) -> float:
    """Least-squares error of the best hinge model (constant, then a linear ramp)."""
    n = len(values)
    mean_y = statistics.fmean(values)
    best = math.inf
    for k in range(n - 2):
        xs = [max(0, i - k) for i in range(n)]
        mean_x = statistics.fmean(xs)
        sxx = sum((x - mean_x) ** 2 for x in xs)
        sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, values, strict=True))
        slope = sxy / sxx
        error = sum(
            (y - mean_y - slope * (x - mean_x)) ** 2 for x, y in zip(xs, values, strict=True)
        )
        best = min(best, error)
    return best


def _is_step(values: list[float]) -> bool:
    """A sudden change explains the data better than a gradual one."""
    return _step_error(values) <= _ramp_error(values)


def detect(readings: list[Reading], now: datetime) -> frozenset[SignalPattern]:
    """Patterns visible in time-ordered readings of one metric."""
    if not readings:
        return frozenset({SignalPattern.STOPS})
    found: set[SignalPattern] = set()
    if now - readings[-1].recorded_at > SILENCE_THRESHOLD:
        found.add(SignalPattern.STOPS)
    values = [r.value for r in readings]
    if len(values) < MIN_READINGS:
        return frozenset(found)

    baseline_length = _baseline_length(len(values))
    baseline = values[:baseline_length]
    # Counter that keeps increasing (e.g. reboot_count).
    if values[-1] - max(baseline) >= 1 and all(b >= a for a, b in pairwise(values)):
        found.add(SignalPattern.RISES)
        return frozenset(found)

    level = abs(_trimmed_mean(baseline))
    residuals, sigma = _deseasonalize(readings, baseline_length)
    sigma = max(sigma, level * 0.005, 1e-6)
    shift = _level_shift(residuals, sigma, level)
    if shift < 0 and _is_step(residuals):
        found.add(SignalPattern.DROPS)
    elif shift < 0:
        found.update({SignalPattern.DECLINES, SignalPattern.DRIFTS})
    elif shift > 0:
        found.add(SignalPattern.DRIFTS)

    # Isolated readings far from the expected level (only meaningful without a shift).
    spike_limit = max(SPIKE_SIGMAS * sigma, MIN_RELATIVE_SPIKE * level)
    if not shift and sum(abs(r) > spike_limit for r in residuals) >= MIN_SPIKES:
        found.add(SignalPattern.SPIKES)
    return frozenset(found)


def summarize(
    points: list[tuple[datetime, str, float]], now: datetime, expected_metrics: list[str]
) -> list[MetricSummary]:
    """One summary per metric that has readings (missing metrics are reported by callers)."""
    by_metric: dict[str, list[Reading]] = defaultdict(list)
    for recorded_at, metric, value in points:
        by_metric[metric].append(Reading(recorded_at, value))
    summaries = []
    for metric in sorted(set(by_metric) | set(expected_metrics)):
        readings = sorted(by_metric.get(metric, []), key=lambda r: r.recorded_at)
        if not readings:
            continue
        values = [r.value for r in readings]
        summaries.append(
            MetricSummary(
                metric=metric,
                count=len(values),
                first=values[0],
                last=values[-1],
                minimum=min(values),
                maximum=max(values),
                last_at=readings[-1].recorded_at,
                observed=detect(readings, now),
            )
        )
    return summaries
