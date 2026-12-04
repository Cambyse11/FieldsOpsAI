"""Runs the agent graph in the background and fans its events out to SSE clients.

- A run executes in its own asyncio task: a client that disconnects does not stop it.
- Graph state is checkpointed in PostgreSQL after every node, so a run paused for a
  clarification or an approval survives a server restart and resumes from its checkpoint.
- Events are buffered per execution segment, so a client that (re)attaches gets the full
  sequence of the current segment.
- One segment per run at a time: resuming a run that is already executing is a conflict.

Known limitation: a run that is *executing* when the process stops stays RUNNING; it is not
re-driven automatically on startup (see docs/architecture.md).
"""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

import structlog
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from opentelemetry.trace import Span
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel
from pydantic_core import to_jsonable_python
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fieldops.ai.agent.checkpoints import postgres_conninfo
from fieldops.ai.agent.graph import AgentGraph, build_graph, checkpoint_serializer
from fieldops.ai.agent.nodes import AgentContext
from fieldops.ai.agent.state import UsageRecord, UserContext
from fieldops.ai.providers.base import LLMClient
from fieldops.ai.providers.registry import estimate_cost_usd
from fieldops.ai.rag.embeddings import Embedder
from fieldops.ai.rag.ranking import Reranker
from fieldops.ai.tools.registry import ToolContext, ToolRegistry
from fieldops.core.config import Settings
from fieldops.core.errors import ConflictError, NotFoundError
from fieldops.modules.agent.models import AgentRun, AgentStep, Conversation, RunStatus
from fieldops.modules.interventions.service import FieldGateway
from fieldops.modules.users.models import User
from fieldops.observability import tracing

logger = structlog.get_logger(__name__)

type Event = tuple[str, dict[str, Any]]


@dataclass
class _Channel:
    """Events of one execution segment, replayable to late subscribers."""

    events: list[Event] = field(default_factory=list)
    done: bool = False
    changed: asyncio.Condition = field(default_factory=asyncio.Condition)

    async def publish(self, name: str, data: dict[str, Any]) -> None:
        async with self.changed:
            self.events.append((name, data))
            self.changed.notify_all()

    async def close(self) -> None:
        async with self.changed:
            self.done = True
            self.changed.notify_all()

    async def follow(self) -> AsyncIterator[Event]:
        index = 0
        while True:
            async with self.changed:

                def ready(seen: int = index) -> bool:
                    return len(self.events) > seen or self.done

                await self.changed.wait_for(ready)
                batch = self.events[index:]
                index = len(self.events)
                finished = self.done
            for event in batch:
                yield event
            if finished and index == len(self.events):
                return


class RunManager:
    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        graph: AgentGraph,
        llm: LLMClient,
        tools: ToolRegistry,
        gateway: FieldGateway,
        embedder: Callable[[], Embedder],
        reranker: Callable[[], Reranker | None],
        pool: AsyncConnectionPool[Any] | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.graph = graph
        self.llm = llm
        self.tools = tools
        self.gateway = gateway
        self._embedder = embedder
        self._reranker = reranker
        self._pool = pool
        self._channels: dict[uuid.UUID, _Channel] = {}
        self._tasks: dict[uuid.UUID, asyncio.Task[None]] = {}

    @classmethod
    async def create(cls, settings: Settings, **kwargs: Any) -> RunManager:
        """Open the checkpoint connection pool (tables are created by `alembic upgrade`)."""
        pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
            postgres_conninfo(settings.database_url.get_secret_value()),
            open=False,
            min_size=1,
            max_size=5,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        await pool.open()
        saver = AsyncPostgresSaver(pool, serde=checkpoint_serializer())
        return cls(settings=settings, graph=build_graph(saver), pool=pool, **kwargs)

    async def close(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        if self._pool is not None:
            await self._pool.close()

    # -- lifecycle -------------------------------------------------------------------------
    async def start(
        self,
        user: User,
        request: str,
        *,
        incident_reference: str | None = None,
        conversation_id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        run_id = uuid.uuid4()
        async with self.session_factory() as session:
            session.add(
                AgentRun(
                    id=run_id,
                    conversation_id=conversation_id,
                    user_id=user.id,
                    incident_reference=incident_reference,
                    request=request,
                    status=RunStatus.RUNNING,
                    provider=self.llm.provider,
                )
            )
            if conversation_id is not None:
                await session.execute(
                    update(Conversation)
                    .where(Conversation.id == conversation_id)
                    .values(updated_at=func.now())
                )
            await session.commit()
        payload = {
            "run_id": run_id,
            "user": UserContext(id=user.id, role=user.role.value, clearance=user.clearance.value),
            "request": request,
            "incident_reference": incident_reference,
        }
        self._spawn(run_id, payload)
        return run_id

    async def resume(self, run_id: uuid.UUID, value: Any, *, expect: RunStatus) -> None:
        """Continue a paused run with the answer to what it is waiting for."""
        if run_id in self._tasks:
            raise ConflictError("This run is already executing.")
        async with self.session_factory() as session:
            run = await session.get(AgentRun, run_id, with_for_update=True)
            if run is None:
                raise NotFoundError("Agent run not found.")
            if run.status is not expect:
                raise ConflictError(
                    f"The run is {run.status}, not {expect}.",
                    extra={"current_status": run.status.value},
                )
            run.status = RunStatus.RUNNING
            run.pending = None
            await session.commit()
        self._spawn(run_id, Command(resume=value))

    async def resume_after_decision(self, run_id: uuid.UUID) -> bool:
        """Called after an approval decision: wake the run if it waits for one."""
        try:
            await self.resume(run_id, {"decided": True}, expect=RunStatus.WAITING_APPROVAL)
        except ConflictError, NotFoundError:
            return False
        return True

    def _spawn(self, run_id: uuid.UUID, payload: Any) -> None:
        self._channels[run_id] = _Channel()  # before the task starts: subscribers can attach
        task = asyncio.create_task(self._drive(run_id, payload), name=f"agent-run-{run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(run_id, None))

    async def follow(self, run_id: uuid.UUID) -> AsyncIterator[Event]:
        """Events of the current (or last) execution segment of a run."""
        channel = self._channels.get(run_id)
        if channel is None:
            return
        async for event in channel.follow():
            yield event

    def is_executing(self, run_id: uuid.UUID) -> bool:
        return run_id in self._tasks

    # -- execution -------------------------------------------------------------------------
    async def _context(self, run_id: uuid.UUID) -> AgentContext:
        async with self.session_factory() as session:
            row = (
                await session.execute(
                    select(User)
                    .join(AgentRun, AgentRun.user_id == User.id)
                    .where(AgentRun.id == run_id)
                )
            ).scalar_one()
        user = UserContext(id=row.id, role=row.role.value, clearance=row.clearance.value)
        return AgentContext(
            llm=self.llm,
            tools=self.tools,
            tool_ctx=ToolContext(
                session_factory=self.session_factory,
                user=user,
                run_id=run_id,
                embedder=self._embedder(),
                reranker=self._reranker(),
                gateway=self.gateway,
            ),
            settings=self.settings,
        )

    async def _drive(self, run_id: uuid.UUID, payload: Any) -> None:
        channel = self._channels[run_id]
        config: RunnableConfig = {"configurable": {"thread_id": str(run_id)}}
        with tracing.span(
            "agent.run",
            **{
                "fieldops.agent.run_id": str(run_id),
                "fieldops.agent.resumed": isinstance(payload, Command),
                "gen_ai.system": self.llm.provider,
                "langfuse.session.id": str(run_id),
            },
        ) as span:
            await self._drive_segment(run_id, payload, channel, config, span)

    async def _drive_segment(
        self,
        run_id: uuid.UUID,
        payload: Any,
        channel: _Channel,
        config: RunnableConfig,
        span: Span,
    ) -> None:
        started = time.perf_counter()
        try:
            await channel.publish("run.started", {"run_id": str(run_id)})
            context = await self._context(run_id)
            async with self.session_factory() as session:
                sequence = (
                    await session.scalar(
                        select(func.max(AgentStep.sequence)).where(AgentStep.run_id == run_id)
                    )
                    or 0
                )
            stream = self.graph.astream(
                payload, config, context=context, stream_mode=["updates", "custom"]
            )
            async for mode, chunk in cast(AsyncIterator[tuple[str, Any]], stream):
                if mode == "custom":
                    event = dict(chunk)
                    name = str(event.pop("event", "custom"))
                    await channel.publish(name, to_jsonable_python(event))
                    continue
                for node, node_update in chunk.items():
                    if node.startswith("__"):
                        continue  # interrupts are reported from the final snapshot
                    sequence += 1
                    details = _step_details(node_update or {})
                    async with self.session_factory() as session:
                        session.add(
                            AgentStep(run_id=run_id, sequence=sequence, node=node, details=details)
                        )
                        await session.commit()
                    await channel.publish(
                        "node.completed", {"node": node, "sequence": sequence, **details}
                    )
            await self._finish(run_id, config, channel)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("agent_run_failed", run_id=str(run_id))
            tracing.mark_error(span, "agent run failed")
            message = "The agent run failed because of an internal error."
            async with self.session_factory() as session:
                await session.execute(
                    update(AgentRun)
                    .where(AgentRun.id == run_id)
                    .values(status=RunStatus.FAILED, error=message, completed_at=datetime.now(UTC))
                )
                await session.commit()
            await channel.publish("run.failed", {"run_id": str(run_id), "error": message})
        finally:
            # Active time excludes waits for a clarification or a human decision.
            elapsed_ms = round((time.perf_counter() - started) * 1000)
            span.set_attribute("fieldops.agent.segment_ms", elapsed_ms)
            try:
                async with self.session_factory() as session:
                    await session.execute(
                        update(AgentRun)
                        .where(AgentRun.id == run_id)
                        .values(active_ms=AgentRun.active_ms + elapsed_ms)
                    )
                    await session.commit()
            except Exception:
                logger.exception("agent_run_timing_not_saved", run_id=str(run_id))
            await channel.close()

    async def _finish(self, run_id: uuid.UUID, config: RunnableConfig, channel: _Channel) -> None:
        snapshot = await self.graph.aget_state(config)
        values = snapshot.values
        usage: list[UsageRecord] = list(values.get("usage", []))
        totals = {
            "input_tokens": sum(u.input_tokens for u in usage),
            "output_tokens": sum(u.output_tokens for u in usage),
            "prompt_version": values.get("prompt_version") or None,
        }
        if snapshot.interrupts:
            pending = to_jsonable_python(snapshot.interrupts[0].value)
            waiting_approval = pending.get("type") == "approval_required"
            status = RunStatus.WAITING_APPROVAL if waiting_approval else RunStatus.WAITING_INPUT
            async with self.session_factory() as session:
                await session.execute(
                    update(AgentRun)
                    .where(AgentRun.id == run_id)
                    .values(status=status, pending=pending, **totals)
                )
                await session.commit()
            event = "approval.required" if waiting_approval else "clarification.required"
            await channel.publish(event, {"run_id": str(run_id), **pending})
            return
        report = values.get("report")
        report_json = report.model_dump(mode="json") if isinstance(report, BaseModel) else None
        cost = estimate_cost_usd(self.settings, usage)
        async with self.session_factory() as session:
            await session.execute(
                update(AgentRun)
                .where(AgentRun.id == run_id)
                .values(
                    status=RunStatus.COMPLETED,
                    outcome=report_json["outcome"] if report_json else "FAILED",
                    report=report_json,
                    estimated_cost_usd=Decimal(str(cost)) if cost is not None else None,
                    completed_at=datetime.now(UTC),
                    **totals,
                )
            )
            await session.commit()
        await channel.publish(
            "run.completed",
            {
                "run_id": str(run_id),
                "outcome": report_json["outcome"] if report_json else "FAILED",
                "report": report_json,
            },
        )


def _step_details(node_update: dict[str, Any]) -> dict[str, Any]:
    """What the trace keeps of a node's update: decisions and costs, not whole evidence."""
    details: dict[str, Any] = {"updated": sorted(node_update)}
    for key in ("tool_calls", "usage", "errors"):
        if node_update.get(key):
            details[key] = to_jsonable_python(node_update[key])
    if node_update.get("evidence"):
        details["evidence"] = [
            {"id": e.id, "kind": e.kind.value, "title": e.title} for e in node_update["evidence"]
        ]
    for key in ("classification", "equipment", "approval", "execution"):
        if node_update.get(key) is not None:
            details[key] = to_jsonable_python(node_update[key])
    if node_update.get("assessments"):
        details["confidence"] = [
            {"hypothesis": a.hypothesis_title, "level": a.level.value}
            for a in node_update["assessments"]
        ]
    return details
