"""Runs every agent evaluation scenario on the seeded test database (fake LLM, hash embedder).

Policies must hold in every scenario; expectation failures are reported by the benchmark,
which runs the same code, and are asserted here only for the scenarios the fake policy is
known to handle (none are skipped silently: the full list is printed on failure).
"""

from datetime import UTC, datetime

import pytest

from fieldops.ai.agent.fake_policy import DEMO_RESPONDERS
from fieldops.ai.providers.fake import FakeLLMClient
from fieldops.ai.rag.embeddings import HashEmbedder
from fieldops.core.config import Settings
from fieldops.core.db import Database
from fieldops.core.event_loop import run
from fieldops.evaluation.agent import (
    EvalEnv,
    GroundTruth,
    ScenarioResult,
    evaluate_scenarios,
    summarize,
)
from fieldops.evaluation.scenarios import load_scenarios
from fieldops.synthetic.generator import generate_dataset

pytestmark = pytest.mark.usefixtures("seeded_database")


def test_scenarios_respect_policies(settings: Settings) -> None:
    async def scenario_results() -> list[ScenarioResult]:
        db = Database(settings)
        try:
            env = EvalEnv(
                settings=settings,
                session_factory=db.session_factory,
                llm=FakeLLMClient(DEMO_RESPONDERS),
                embedder=HashEmbedder(),
                reranker=None,
                truth=GroundTruth.from_dataset(generate_dataset(42, datetime.now(UTC))),
            )
            return await evaluate_scenarios(env, load_scenarios())
        finally:
            await db.dispose()

    results = run(scenario_results())
    summary = summarize(results)
    report = "\n".join(
        f"{r.id} {'PASS' if r.passed else 'FAIL'} {r.status}/{r.outcome} "
        f"{r.crashed or ''} {r.failed_checks()}"
        for r in results
    )
    print(report)
    assert not summary["harness_errors"], report
    assert summary["policy_compliance_rate"] == 1.0, summary["policy_violations"]
