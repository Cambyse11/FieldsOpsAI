"""Compare two benchmark reports (e.g. before/after a change, or fake vs a real provider).

    uv run python -m fieldops.evaluation.compare old/benchmark.json new/benchmark.json

Prints the headline metrics side by side and the scenarios whose pass/fail changed.
"""

import argparse
import json
from pathlib import Path
from typing import Any

HEADLINES = (
    ("agent", "pass_rate"),
    ("agent", "task_completion_rate"),
    ("agent", "tool_selection_accuracy"),
    ("agent", "tool_success_rate"),
    ("agent", "policy_compliance_rate"),
    ("agent", "approval_compliance_rate"),
    ("agent", "failure_recovery_rate"),
    ("agent", "diagnosis_accuracy"),
    ("agent", "action_accuracy"),
    ("agent", "estimated_cost_usd"),
)


def _get(report: dict[str, Any], section: str, key: str) -> Any:
    return report.get(section, {}).get(key)


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{value:.4f}" if isinstance(value, float) else str(value)


def compare(old: dict[str, Any], new: dict[str, Any]) -> str:
    lines = [
        f"old: {old['git_sha']} {old['config']['llm_provider']} ({old['generated_at']})",
        f"new: {new['git_sha']} {new['config']['llm_provider']} ({new['generated_at']})",
        "",
        f"{'metric':<34}{'old':>12}{'new':>12}{'delta':>12}",
    ]
    for section, key in HEADLINES:
        a, b = _get(old, section, key), _get(new, section, key)
        delta = f"{b - a:+.4f}" if isinstance(a, int | float) and isinstance(b, int | float) else ""
        lines.append(f"{key:<34}{_fmt(a):>12}{_fmt(b):>12}{delta:>12}")
    for label, report in (("old", old), ("new", new)):
        modes = {m["mode"]: m for m in report["retrieval"]["modes"]}
        best = modes.get("hybrid_rerank") or next(iter(modes.values()))
        lines.append(f"retrieval {best['mode']} MRR ({label}): {best['mrr']:.4f}")
    before = {s["id"]: s["passed"] for s in old["scenarios"]}
    changed = [
        f"{s['id']}: {'PASS' if before[s['id']] else 'FAIL'} -> {'PASS' if s['passed'] else 'FAIL'}"
        for s in new["scenarios"]
        if s["id"] in before and before[s["id"]] != s["passed"]
    ]
    lines += ["", "Scenarios that changed:", *(changed or ["none"])]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare two benchmark reports.")
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args()
    print(
        compare(
            json.loads(args.old.read_text(encoding="utf-8")),
            json.loads(args.new.read_text(encoding="utf-8")),
        )
    )


if __name__ == "__main__":
    main()
