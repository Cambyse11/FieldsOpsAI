"""Tool registry: the only way the agent and MCP clients touch data or the field.

Every call goes through `ToolRegistry.call`, which enforces, in this order:

1. the tool exists and is allowed for the caller (read tools for the model, write tools
   for planning/execution nodes, and for MCP only the write tools it explicitly exposes);
2. the user holds the tool's permission (the same RBAC matrix as the HTTP API);
3. the arguments validate against the tool's Pydantic input model;
4. a timeout;
5. an audit entry (actor AGENT or MCP, on behalf of the user), whatever the outcome.

Tool errors are returned as data, never raised into the graph: a failed tool becomes a
recorded step error and the run continues with less evidence.
"""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fieldops.ai.agent.state import EvidenceItem, ToolCallRecord, UserContext
from fieldops.ai.rag.embeddings import Embedder
from fieldops.ai.rag.ranking import Reranker
from fieldops.auth.permissions import ROLE_PERMISSIONS, Permission, Role
from fieldops.core.errors import DomainError
from fieldops.modules.audit.models import ActorType
from fieldops.modules.audit.service import record_audit
from fieldops.modules.interventions.service import FieldGateway
from fieldops.observability import tracing

MAX_LOGGED_ARGUMENT_CHARS = 200


@dataclass(frozen=True, slots=True)
class ToolContext:
    session_factory: async_sessionmaker[AsyncSession]
    user: UserContext
    run_id: uuid.UUID | None  # None outside an agent run (MCP)
    embedder: Embedder
    reranker: Reranker | None
    gateway: FieldGateway
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    actor_type: ActorType = ActorType.AGENT
    api_token_id: uuid.UUID | None = None  # MCP: the token the call was made with

    @property
    def audit_resource(self) -> tuple[str, str | None]:
        if self.run_id is not None:
            return "agent_run", str(self.run_id)
        return "api_token", str(self.api_token_id) if self.api_token_id else None


@dataclass(frozen=True, slots=True)
class ToolOutput:
    data: dict[str, Any]
    evidence: list[EvidenceItem] = field(default_factory=list)  # ids assigned by the node


type Handler = Callable[[ToolContext, Any], Awaitable[ToolOutput]]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str  # shown to the model for read tools
    input_model: type[BaseModel]
    handler: Handler
    # None: authorized by a database record instead (execution needs an APPROVED approval).
    permission: Permission | None
    writes: bool = False
    timeout_seconds: float = 20.0
    agent_visible: bool = True  # False: never described to the model (MCP-only tools)


@dataclass(frozen=True, slots=True)
class ToolResult:
    ok: bool
    output: ToolOutput | None
    error: str | None
    record: ToolCallRecord


class ToolRegistry:
    def __init__(self, specs: list[ToolSpec]) -> None:
        self._specs = {spec.name: spec for spec in specs}

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    def specs(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def read_tools(self) -> list[ToolSpec]:
        return [spec for spec in self._specs.values() if not spec.writes and spec.agent_visible]

    def describe_read_tools(self) -> str:
        """Tool catalog shown to the model (names, purpose, argument schema)."""
        lines = []
        for spec in self.read_tools():
            properties = spec.input_model.model_json_schema().get("properties", {})
            arguments = ", ".join(
                f"{name}: {schema.get('type', 'any')}" for name, schema in properties.items()
            )
            lines.append(f"- {spec.name}({arguments}): {spec.description}")
        return "\n".join(lines)

    async def call(
        self,
        name: str,
        arguments: dict[str, Any],
        ctx: ToolContext,
        *,
        node: str,
        allow_writes: bool = False,
    ) -> ToolResult:
        with tracing.span(
            f"agent.tool {name}",
            **{
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": name,
                "fieldops.agent.node": node,
                "fieldops.actor_type": ctx.actor_type.value,
                "fieldops.tool.argument_names": sorted(str(k) for k in arguments)[:10],
            },
        ) as span:
            result = await self._call(name, arguments, ctx, node=node, allow_writes=allow_writes)
            span.set_attribute("fieldops.tool.ok", result.ok)
            span.set_attribute("fieldops.tool.latency_ms", result.record.latency_ms)
            if not result.ok:
                tracing.mark_error(span, result.error or "tool failed")
            return result

    async def _call(
        self,
        name: str,
        arguments: dict[str, Any],
        ctx: ToolContext,
        *,
        node: str,
        allow_writes: bool,
    ) -> ToolResult:
        started = time.perf_counter()
        spec = self._specs.get(name)
        output: ToolOutput | None = None
        error: str | None = None
        if spec is None:
            error = f"Unknown tool '{name}'."
        elif spec.writes and not allow_writes:
            error = f"Tool '{name}' is not available at this step."
        elif spec.permission is not None and spec.permission not in ROLE_PERMISSIONS.get(
            Role(ctx.user.role), frozenset()
        ):
            error = f"Permission '{spec.permission.value}' is required for '{name}'."
        else:
            try:
                parsed = spec.input_model.model_validate(arguments)
            except ValidationError as exc:
                error = f"Invalid arguments: {exc.error_count()} error(s): " + "; ".join(
                    f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
                )
            else:
                try:
                    async with asyncio.timeout(spec.timeout_seconds):
                        output = await spec.handler(ctx, parsed)
                except TimeoutError:
                    error = f"Tool '{name}' timed out after {spec.timeout_seconds:.0f} s."
                except DomainError as exc:  # domain errors (not found, conflict) are expected
                    error = exc.detail
                except Exception as exc:  # never leak internals to the model
                    error = f"Tool '{name}' failed: {type(exc).__name__}."
        latency_ms = round((time.perf_counter() - started) * 1000)
        record = ToolCallRecord(
            node=node,
            tool=name,
            arguments=_loggable(arguments),
            ok=error is None,
            latency_ms=latency_ms,
            error=error,
        )
        await self._audit(ctx, record, writes=bool(spec and spec.writes))
        return ToolResult(ok=error is None, output=output, error=error, record=record)

    @staticmethod
    async def _audit(ctx: ToolContext, record: ToolCallRecord, *, writes: bool) -> None:
        prefix = "mcp" if ctx.actor_type is ActorType.MCP else "agent"
        resource_type, resource_id = ctx.audit_resource
        async with ctx.session_factory() as session:
            record_audit(
                session,
                action=f"{prefix}.tool.{record.tool}"[:80],
                actor_type=ctx.actor_type,
                actor_user_id=ctx.user.id,
                resource_type=resource_type,
                resource_id=resource_id,
                details={
                    "node": record.node,
                    "ok": record.ok,
                    "writes": writes,
                    "arguments": record.arguments,
                    "latency_ms": record.latency_ms,
                    "error": record.error,
                },
            )
            await session.commit()


def _loggable(arguments: dict[str, Any]) -> dict[str, Any]:
    """Arguments as stored in audit and state: scalars only, truncated."""
    result: dict[str, Any] = {}
    for key, value in list(arguments.items())[:10]:
        if isinstance(value, bool | int | float) or value is None:
            result[str(key)[:40]] = value
        else:
            result[str(key)[:40]] = str(value)[:MAX_LOGGED_ARGUMENT_CHARS]
    return result
