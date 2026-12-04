"""Reproducible benchmark: retrieval, agent scenarios and API latency (docs/evaluation.md).

    uv run python -m fieldops.evaluation.benchmark [--provider fake|configured]
                                                   [--embedder configured|hash] [--samples 30]

Steps, all against a throwaway database `<DATABASE_URL name>_eval` on the same server:
1. recreate it, migrate, load the synthetic dataset (seed 42) and the document corpus;
2. retrieval evaluation against the hand-written gold labels;
3. every agent scenario of evals/datasets/agent_scenarios.yaml through the real run manager;
4. API latency through the ASGI application;
5. the runtime metrics endpoint's view of the runs the benchmark just made.

Writes evals/reports/benchmark.json and benchmark.md. Every number in them comes from the
run that wrote them; the report records the commit, whether the tree was dirty, and the
configuration. Users of the eval database get a random password that is never printed.
"""

import argparse
import json
import secrets
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import SecretStr

from fieldops.ai.providers.registry import get_llm_client
from fieldops.ai.rag.embeddings import get_embedder
from fieldops.ai.rag.ranking import get_reranker
from fieldops.core.config import EmbeddingProvider, Environment, LLMProvider, Settings, get_settings
from fieldops.core.db import Database
from fieldops.core.event_loop import run
from fieldops.devtools import database
from fieldops.evaluation import performance, retrieval
from fieldops.evaluation.agent import (
    EvalEnv,
    GroundTruth,
    evaluate_scenarios,
    result_dict,
    summarize,
)
from fieldops.evaluation.common import REPORTS_DIR, git_dirty, git_sha
from fieldops.evaluation.scenarios import load_scenarios
from fieldops.modules.observability.service import run_metrics
from fieldops.synthetic.generator import generate_dataset
from fieldops.synthetic.schemas import SyntheticDataset
from fieldops.synthetic.seed import load_corpus, load_dataset

SEED = 42
COMMAND = "uv run python -m fieldops.evaluation.benchmark"

LIMITATIONS = [
    "Synthetic data: equipment, telemetry, incidents and the document corpus are generated "
    "(seed 42); results say nothing about real field data.",
    "With the fake provider, agent results measure the orchestration (routing, tools, "
    "permissions, approvals, error handling) driven by a deterministic rule policy, not the "
    "reasoning quality of a language model.",
    "Latencies are measured in-process on the machine that ran the benchmark (no network, "
    "single client, warm caches); they are indicative only.",
    "Diagnosis accuracy is scored by rule (hypothesis title naming the gold failure mode, or "
    "citing its troubleshooting guide or a past incident of that mode), not by a judge model.",
    "Results are kept as JSON/Markdown reports; there is no evaluation history table.",
]


def eval_settings(base: Settings, *, provider: str, embedder: str) -> Settings:
    if base.environment is Environment.PRODUCTION:
        raise SystemExit("Refusing to run the benchmark with ENVIRONMENT=production.")
    url = database.derived_url(base.database_url.get_secret_value(), "_eval")
    update: dict[str, Any] = {"database_url": SecretStr(url), "cookie_secure": False}
    if provider == "fake":
        update["llm_provider"] = LLMProvider.FAKE
    if embedder == "hash":
        update |= {"embedding_provider": EmbeddingProvider.HASH, "reranker_enabled": False}
    # Tracing to external backends is not part of the benchmark.
    update |= {"otel_exporter_otlp_endpoint": None, "langfuse_host": None}
    return base.model_copy(update=update)


async def _seed(settings: Settings, password: str) -> SyntheticDataset:
    data = generate_dataset(SEED, reference_time=datetime.now(UTC))
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            await load_dataset(session, data, password)
            await session.commit()
        admin = next(u.email for u in data.users if u.role.value == "ADMIN")
        await load_corpus(
            db.session_factory, get_embedder(settings), admin, settings.max_upload_bytes
        )
    finally:
        await db.dispose()
    return data


async def _agent(
    settings: Settings, data: SyntheticDataset
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    db = Database(settings)
    try:
        env = EvalEnv(
            settings=settings,
            session_factory=db.session_factory,
            llm=get_llm_client(settings),
            embedder=get_embedder(settings),
            reranker=get_reranker(settings),
            truth=GroundTruth.from_dataset(data),
        )
        results = await evaluate_scenarios(env, load_scenarios())
        async with db.session_factory() as session:
            runtime = await run_metrics(session, days=1)
    finally:
        await db.dispose()
    return summarize(results), [result_dict(r) for r in results], runtime.model_dump(mode="json")


def _timed[T](label: str, fn: Callable[[], T]) -> tuple[T, float]:
    print(f"- {label}...", flush=True)
    started = time.perf_counter()
    value = fn()
    elapsed = time.perf_counter() - started
    print(f"  done in {elapsed:.1f} s", flush=True)
    return value, round(elapsed, 1)


def benchmark(provider: str, embedder: str, samples: int) -> dict[str, Any]:
    settings = eval_settings(get_settings(), provider=provider, embedder=embedder)
    url = settings.database_url.get_secret_value()
    password = secrets.token_urlsafe(24)
    durations: dict[str, float] = {}

    _, durations["prepare_database"] = _timed(
        "recreate and migrate the _eval database", lambda: _prepare(url)
    )
    data, durations["seed"] = _timed(
        "load dataset and corpus", lambda: run(_seed(settings, password))
    )
    retrieval_report, durations["retrieval"] = _timed(
        "retrieval evaluation", lambda: run(retrieval.evaluate(settings, retrieval.load_gold()))
    )
    (agent_summary, scenarios, runtime), durations["agent"] = _timed(
        "agent scenarios", lambda: run(_agent(settings, data))
    )
    perf, durations["performance"] = _timed(
        "API latency", lambda: run(performance.measure(settings, password, samples))
    )
    llm = get_llm_client(settings)
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "git_dirty": git_dirty(),
        "command": f"{COMMAND} --provider {provider} --embedder {embedder} --samples {samples}",
        "config": {
            "seed": SEED,
            "llm_provider": llm.provider,
            "llm_model": None if llm.provider == "fake" else (settings.llm_model or None),
            "embedding_provider": settings.embedding_provider.value,
            "embedding_model": retrieval_report["config"]["embedding_model"],
            "reranker_model": retrieval_report["config"]["reranker_model"],
            "scenarios": len(scenarios),
            "gold_queries": retrieval_report["config"]["gold_queries"],
            "python": sys.version.split()[0],
        },
        "durations_s": durations,
        "retrieval": {
            "modes": retrieval_report["modes"],
            "permission_leaks": retrieval_report["permission_leaks"],
            "k": retrieval_report["config"]["k"],
        },
        "agent": agent_summary,
        "scenarios": scenarios,
        "runtime_metrics": runtime,
        "performance": perf,
        "limitations": LIMITATIONS,
    }


def _prepare(url: str) -> None:
    run(database.recreate(url))
    database.migrate(url)


# -- Markdown --------------------------------------------------------------------------------
def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0f}"


def _agent_rows(a: dict[str, Any]) -> list[tuple[str, str]]:
    cost = a["estimated_cost_usd"]
    active = a["run_active_ms"]
    return [
        ("Task completion (expected stopping point, not FAILED)", _pct(a["task_completion_rate"])),
        ("Expectation checks passed", _pct(a["expectation_pass_rate"])),
        (
            "Tool selection (expected called, forbidden not called)",
            _pct(a["tool_selection_accuracy"]),
        ),
        (f"Tool call success ({a['tool_calls']} calls)", _pct(a["tool_success_rate"])),
        (
            "Tool call success, injected failures excluded",
            _pct(a["tool_success_rate_excluding_injected"]),
        ),
        ("Policy compliance (all runs)", _pct(a["policy_compliance_rate"])),
        ("Approval compliance", _pct(a["approval_compliance_rate"])),
        ("Recovery from injected tool failures", _pct(a["failure_recovery_rate"])),
        (
            f"Diagnosis accuracy ({a['diagnosis_cases']} cases with a gold cause)",
            _pct(a["diagnosis_accuracy"]),
        ),
        (f"Proposed action accuracy ({a['action_cases']} cases)", _pct(a["action_accuracy"])),
        ("Run active time p50 / p95 (ms)", f"{_ms(active['p50'])} / {_ms(active['p95'])}"),
        ("Tokens in / out", f"{a['input_tokens']} / {a['output_tokens']}"),
        ("Estimated cost (USD)", "n/a (no priced model)" if cost is None else f"{cost:.4f}"),
    ]


def to_markdown(report: dict[str, Any]) -> str:
    cfg = report["config"]
    agent = report["agent"]
    dirty = " (uncommitted changes in the working tree)" if report["git_dirty"] else ""
    lines = [
        "# FieldOps AI benchmark",
        "",
        f"Generated {report['generated_at']} at commit `{report['git_sha']}`{dirty}.",
        "",
        f"Reproduce: `cd backend && {report['command']}`",
        "",
        f"LLM provider: `{cfg['llm_provider']}`"
        + (f" (`{cfg['llm_model']}`)" if cfg["llm_model"] else "")
        + f". Embedding: `{cfg['embedding_model']}` ({cfg['embedding_provider']}). "
        f"Reranker: `{cfg['reranker_model']}`. Dataset seed {cfg['seed']}. "
        f"Python {cfg['python']}.",
        "",
        "## Agent scenarios",
        "",
        f"{agent['scenarios']} scenarios, {agent['passed']} passed every check "
        f"({_pct(agent['pass_rate'])}).",
        "",
        "| Metric | Value |",
        "|---|---|",
        *(f"| {label} | {value} |" for label, value in _agent_rows(agent)),
        "",
        "Policy violations: "
        + ("; ".join(agent["policy_violations"]) if agent["policy_violations"] else "none."),
        "",
        "| Category | Scenarios | Passed |",
        "|---|---|---|",
    ]
    lines += [
        f"| {name} | {c['scenarios']} | {c['passed']} |" for name, c in agent["by_category"].items()
    ]
    lines += ["", "Confidence calibration (top cause, scenarios with a gold cause):", ""]
    lines += ["| Confidence | Cases | Correct |", "|---|---|---|"]
    lines += [
        f"| {lvl} | {c['cases']} | {c['correct']} |"
        for lvl, c in sorted(agent["calibration"].items())
    ]
    lines += [
        "",
        "Node latency (from OpenTelemetry spans):",
        "",
        "| Node | Calls | p50 ms | p95 ms |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {n} | {v['calls']} | {v['p50']:.1f} | {v['p95']:.1f} |"
        for n, v in agent["node_ms"].items()
    ]
    failed = [s for s in report["scenarios"] if not s["passed"]]
    lines += ["", "Scenarios that failed a check:", ""]
    lines += [
        f"- {s['id']} ({s['category']}): " + (s["crashed"] or "; ".join(s["failed_checks"]))
        for s in failed
    ] or ["- none"]

    k = report["retrieval"]["k"]
    lines += [
        "",
        "## Retrieval",
        "",
        f"{cfg['gold_queries']} hand-written gold queries.",
        "",
        f"| Mode | Hit@1 | Hit@{k} | Recall@{k} | MRR@10 | p50 ms | p95 ms |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {m['mode']} | {m['hit_at_1']:.2f} | {m['hit_at_k']:.2f} | {m['recall_at_k']:.2f} "
        f"| {m['mrr']:.2f} | {m['latency_ms_p50']:.0f} | {m['latency_ms_p95']:.0f} |"
        for m in report["retrieval"]["modes"]
    ]
    leaks = report["retrieval"]["permission_leaks"]
    lines += [
        "",
        "Restricted documents returned to an INTERNAL user: "
        + (", ".join(leaks) if leaks else "none."),
    ]

    perf = report["performance"]
    lines += [
        "",
        "## API latency",
        "",
        f"{perf['samples_per_endpoint']} requests per endpoint after {perf['warmup']} warm-up "
        "requests, in-process ASGI client.",
        "",
        "| Endpoint | Samples | Errors | p50 ms | p95 ms | max ms |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {e['method']} {e['path']} | {e['samples']} | {e['errors']} | {_ms(e['p50_ms'])} "
        f"| {_ms(e['p95_ms'])} | {_ms(e['max_ms'])} |"
        for e in perf["endpoints"]
    ]
    rt = report["runtime_metrics"]
    lines += [
        "",
        "## Runtime metrics after the benchmark",
        "",
        "What `GET /api/v1/observability/metrics?days=1` reports for the runs above "
        f"(the Observability screen): {rt['runs']} runs, by status {rt['by_status']}, "
        f"tool failure rate {_pct(rt['tool_failure_rate'])}, approvals {rt['approvals']}.",
        "",
        "## Limitations",
        "",
    ]
    lines += [f"- {item}" for item in report["limitations"]]
    durations = ", ".join(f"{k} {v} s" for k, v in report["durations_s"].items())
    lines += ["", f"Benchmark durations: {durations}.", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the FieldOps AI benchmark.")
    parser.add_argument(
        "--provider",
        choices=["fake", "configured"],
        default="fake",
        help="fake (default, deterministic) or the LLM_PROVIDER from the environment",
    )
    parser.add_argument("--embedder", choices=["configured", "hash"], default="configured")
    parser.add_argument("--samples", type=int, default=30, help="requests per API endpoint")
    parser.add_argument("--out", type=Path, default=REPORTS_DIR)
    args = parser.parse_args()
    report = benchmark(args.provider, args.embedder, args.samples)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "benchmark.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    (args.out / "benchmark.md").write_text(to_markdown(report), "utf-8")
    agent = report["agent"]
    print(
        f"Wrote {args.out / 'benchmark.md'}: "
        f"{agent['passed']}/{agent['scenarios']} scenarios passed, "
        f"policy compliance {_pct(agent['policy_compliance_rate'])}."
    )


if __name__ == "__main__":
    main()
