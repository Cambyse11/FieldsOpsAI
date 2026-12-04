from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class Percentiles(BaseModel):
    count: int
    p50_ms: float | None
    p95_ms: float | None


class ToolMetrics(BaseModel):
    tool: str
    calls: int
    failures: int
    failure_rate: float
    p95_ms: float | None


class ApprovalMetrics(BaseModel):
    """Interventions proposed by the agent, over the window."""

    proposed: int
    approved: int
    rejected: int
    expired: int
    pending: int
    executed: int
    approval_rate: float | None  # approved / decided; None when nothing was decided


class RunMetrics(BaseModel):
    data_origin: Literal["runtime"] = "runtime"  # computed from recorded agent runs
    window_days: int
    since: datetime
    runs: int
    by_status: dict[str, int]
    by_outcome: dict[str, int]
    by_provider: dict[str, int]
    input_tokens: int
    output_tokens: int
    priced_runs: int  # runs with a cost estimate (prices configured at run time)
    estimated_cost_usd: float | None
    run_active_time: Percentiles  # completed runs, excluding waits for input or approval
    model_call_latency: Percentiles
    tool_calls: int
    tool_failure_rate: float | None
    tools: list[ToolMetrics]
    approvals: ApprovalMetrics
