"""Conversations and agent runs as seen by users.

Users see their own conversations and runs; holders of `observability:read` (engineers,
administrators) can inspect any run. Anything else is reported as "not found" so
identifiers cannot be probed.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fieldops.api.pagination import Page, PageParams
from fieldops.auth.permissions import Permission, has_permission
from fieldops.core.errors import NotFoundError
from fieldops.modules.agent.models import AgentRun, AgentStep, Conversation, RunStatus
from fieldops.modules.agent.schemas import (
    AgentRunDetail,
    AgentRunListItem,
    AgentRunSummary,
    AgentStepOut,
    ConversationDetail,
    ConversationOut,
)
from fieldops.modules.users.models import User

MAX_CONVERSATIONS = 100


def _conversation_out(conversation: Conversation) -> ConversationOut:
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


def _run_summary(run: AgentRun) -> AgentRunSummary:
    return AgentRunSummary(
        id=run.id,
        conversation_id=run.conversation_id,
        status=run.status,
        outcome=run.outcome,
        request=run.request,
        incident_reference=run.incident_reference,
        provider=run.provider,
        started_at=run.started_at,
        completed_at=run.completed_at,
    )


async def create_conversation(session: AsyncSession, user: User, title: str) -> ConversationOut:
    conversation = Conversation(user_id=user.id, title=title)
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return _conversation_out(conversation)


async def list_conversations(session: AsyncSession, user: User) -> list[ConversationOut]:
    rows = await session.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(MAX_CONVERSATIONS)
    )
    return [_conversation_out(c) for c in rows]


async def get_own_conversation(
    session: AsyncSession, user: User, conversation_id: uuid.UUID
) -> Conversation:
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user.id:
        raise NotFoundError("Conversation not found.")
    return conversation


async def get_conversation(
    session: AsyncSession, user: User, conversation_id: uuid.UUID
) -> ConversationDetail:
    conversation = await get_own_conversation(session, user, conversation_id)
    runs = await session.scalars(
        select(AgentRun)
        .where(AgentRun.conversation_id == conversation.id)
        .order_by(AgentRun.started_at)
    )
    return ConversationDetail(
        **_conversation_out(conversation).model_dump(), runs=[_run_summary(r) for r in runs]
    )


async def list_runs(
    session: AsyncSession, user: User, page: PageParams, *, status: RunStatus | None = None
) -> Page[AgentRunListItem]:
    """Own runs, or every run for holders of `observability:read`; newest first."""
    stmt = select(AgentRun, User.email).join(User, AgentRun.user_id == User.id)
    if not has_permission(user.role, Permission.OBSERVABILITY_READ):
        stmt = stmt.where(AgentRun.user_id == user.id)
    if status is not None:
        stmt = stmt.where(AgentRun.status == status)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.execute(
        stmt.order_by(AgentRun.started_at.desc()).limit(page.limit).offset(page.offset)
    )
    items = [
        AgentRunListItem(
            **_run_summary(run).model_dump(),
            user_email=email,
            input_tokens=run.input_tokens,
            output_tokens=run.output_tokens,
            estimated_cost_usd=float(run.estimated_cost_usd)
            if run.estimated_cost_usd is not None
            else None,
            active_ms=run.active_ms,
        )
        for run, email in rows
    ]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


async def get_visible_run(session: AsyncSession, user: User, run_id: uuid.UUID) -> AgentRun:
    run = await session.get(AgentRun, run_id)
    if run is None or (
        run.user_id != user.id and not has_permission(user.role, Permission.OBSERVABILITY_READ)
    ):
        raise NotFoundError("Agent run not found.")
    return run


async def get_run(
    session: AsyncSession, user: User, run_id: uuid.UUID, *, executing: bool
) -> AgentRunDetail:
    run = await get_visible_run(session, user, run_id)
    steps = await session.scalars(
        select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.sequence)
    )
    return AgentRunDetail(
        **_run_summary(run).model_dump(),
        pending=run.pending,
        report=run.report,
        error=run.error,
        prompt_version=run.prompt_version,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        estimated_cost_usd=float(run.estimated_cost_usd)
        if run.estimated_cost_usd is not None
        else None,
        active_ms=run.active_ms,
        executing=executing,
        steps=[
            AgentStepOut(
                sequence=s.sequence, node=s.node, details=s.details, created_at=s.created_at
            )
            for s in steps
        ],
    )
