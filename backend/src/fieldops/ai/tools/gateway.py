"""Simulated field gateway (no real device is ever touched in this project).

It behaves like a well-designed remote-operations API: every request carries an
idempotency key and a repeated key returns the first answer without acting again.
"""

import asyncio
from dataclasses import dataclass, field

from fieldops.modules.interventions.enums import ActionType


@dataclass(frozen=True, slots=True)
class SimulatedResult:
    ok: bool
    detail: str


@dataclass
class SimulatedFieldGateway:
    # Actions that fail, to exercise the failure path in tests and demos.
    failing_actions: frozenset[ActionType] = frozenset()
    latency_seconds: float = 0.0
    executions: dict[str, SimulatedResult] = field(default_factory=dict)
    calls: int = 0  # every request, including deduplicated replays

    async def execute(
        self, *, idempotency_key: str, action_type: ActionType, equipment_tag: str
    ) -> SimulatedResult:
        self.calls += 1
        if idempotency_key in self.executions:
            return self.executions[idempotency_key]
        if self.latency_seconds:
            await asyncio.sleep(self.latency_seconds)
        if action_type in self.failing_actions:
            result = SimulatedResult(
                ok=False, detail=f"Simulated gateway refused {action_type} on {equipment_tag}."
            )
        else:
            result = SimulatedResult(
                ok=True, detail=f"Simulated {action_type} accepted for {equipment_tag}."
            )
        self.executions[idempotency_key] = result
        return result
