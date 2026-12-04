"""Agent run metrics from the application's own tables (ADR-0008).

Everything is computed from `agent_runs`, `agent_steps` (tool calls and model usage are
recorded per node) and `interventions`, so the Observability screen works without any
external tracing backend. Latencies are percentiles over the window, not averages.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from fieldops.modules.observability.schemas import (
    ApprovalMetrics,
    Percentiles,
    RunMetrics,
    ToolMetrics,
)

_COUNTS = text(
    """
    SELECT status::text AS status, coalesce(outcome, '') AS outcome, provider,
           count(*) AS runs,
           coalesce(sum(input_tokens), 0) AS input_tokens,
           coalesce(sum(output_tokens), 0) AS output_tokens,
           count(estimated_cost_usd) AS priced,
           sum(estimated_cost_usd) AS cost
    FROM agent_runs WHERE started_at >= :since
    GROUP BY 1, 2, 3
    """
)

_ACTIVE = text(
    """
    SELECT count(*) AS n,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY active_ms) AS p50,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY active_ms) AS p95
    FROM agent_runs
    WHERE started_at >= :since AND status = 'COMPLETED' AND active_ms > 0
    """
)

_MODEL_LATENCY = text(
    """
    SELECT count(*) AS n,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY (u->>'latency_ms')::float) AS p50,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY (u->>'latency_ms')::float) AS p95
    FROM agent_steps s
    JOIN agent_runs r ON r.id = s.run_id
    CROSS JOIN LATERAL jsonb_array_elements(coalesce(s.details->'usage', '[]'::jsonb)) AS u
    WHERE r.started_at >= :since
    """
)

_TOOLS = text(
    """
    SELECT t->>'tool' AS tool, count(*) AS calls,
           count(*) FILTER (WHERE (t->>'ok')::boolean IS NOT TRUE) AS failures,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY (t->>'latency_ms')::float) AS p95
    FROM agent_steps s
    JOIN agent_runs r ON r.id = s.run_id
    CROSS JOIN LATERAL jsonb_array_elements(coalesce(s.details->'tool_calls', '[]'::jsonb)) AS t
    WHERE r.started_at >= :since
    GROUP BY 1 ORDER BY calls DESC, tool
    """
)

_APPROVALS = text(
    """
    SELECT i.status::text AS status, a.decision::text AS decision, count(*) AS n
    FROM interventions i
    LEFT JOIN approvals a ON a.intervention_id = i.id
    WHERE i.agent_run_id IS NOT NULL AND i.requested_at >= :since
    GROUP BY 1, 2
    """
)


def _percentiles(row: Any) -> Percentiles:
    return Percentiles(
        count=int(row.n),
        p50_ms=round(float(row.p50), 1) if row.p50 is not None else None,
        p95_ms=round(float(row.p95), 1) if row.p95 is not None else None,
    )


async def run_metrics(session: AsyncSession, days: int, now: datetime | None = None) -> RunMetrics:
    since = (now or datetime.now(UTC)) - timedelta(days=days)
    params = {"since": since}

    by_status: dict[str, int] = {}
    by_outcome: dict[str, int] = {}
    by_provider: dict[str, int] = {}
    runs = input_tokens = output_tokens = priced = 0
    cost = 0.0
    for row in await session.execute(_COUNTS, params):
        n = int(row.runs)
        runs += n
        by_status[row.status] = by_status.get(row.status, 0) + n
        if row.outcome:
            by_outcome[row.outcome] = by_outcome.get(row.outcome, 0) + n
        by_provider[row.provider] = by_provider.get(row.provider, 0) + n
        input_tokens += int(row.input_tokens)
        output_tokens += int(row.output_tokens)
        priced += int(row.priced)
        cost += float(row.cost or 0)

    active = _percentiles((await session.execute(_ACTIVE, params)).one())
    model = _percentiles((await session.execute(_MODEL_LATENCY, params)).one())

    tools = [
        ToolMetrics(
            tool=row.tool,
            calls=int(row.calls),
            failures=int(row.failures),
            failure_rate=round(int(row.failures) / int(row.calls), 4),
            p95_ms=round(float(row.p95), 1) if row.p95 is not None else None,
        )
        for row in await session.execute(_TOOLS, params)
    ]
    tool_calls = sum(t.calls for t in tools)

    counts: dict[str, int] = {}
    decisions = {"APPROVED": 0, "REJECTED": 0}
    for row in await session.execute(_APPROVALS, params):
        counts[row.status] = counts.get(row.status, 0) + int(row.n)
        if row.decision in decisions:
            decisions[row.decision] += int(row.n)
    decided = decisions["APPROVED"] + decisions["REJECTED"]

    return RunMetrics(
        window_days=days,
        since=since,
        runs=runs,
        by_status=by_status,
        by_outcome=by_outcome,
        by_provider=by_provider,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        priced_runs=priced,
        estimated_cost_usd=round(cost, 6) if priced else None,
        run_active_time=active,
        model_call_latency=model,
        tool_calls=tool_calls,
        tool_failure_rate=(
            round(sum(t.failures for t in tools) / tool_calls, 4) if tool_calls else None
        ),
        tools=tools,
        approvals=ApprovalMetrics(
            proposed=sum(counts.values()),
            approved=decisions["APPROVED"],
            rejected=decisions["REJECTED"],
            expired=counts.get("EXPIRED", 0),
            pending=counts.get("PENDING_APPROVAL", 0),
            executed=counts.get("EXECUTED", 0),
            approval_rate=round(decisions["APPROVED"] / decided, 4) if decided else None,
        ),
    )
