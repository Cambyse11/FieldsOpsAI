"""Agent endpoints. Runs stream Server-Sent Events:

run.started, node.completed, tool.called, tool.result, clarification.required,
approval.required, run.completed, run.failed.

The stream ends when the run completes, fails or pauses. A paused run continues with
POST /agent-runs/{id}/input (clarification) or with an approval decision on the
intervention it proposed. GET /agent-runs/{id}/events re-attaches to a running segment.
"""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, status
from fastapi.responses import StreamingResponse

from fieldops.api.deps import SessionDep
from fieldops.api.pagination import Page, PageParams, page_params
from fieldops.auth.dependencies import require
from fieldops.auth.permissions import Permission, has_permission
from fieldops.core.errors import PermissionDeniedError, RateLimitedError
from fieldops.modules.agent import service
from fieldops.modules.agent.deps import RunManagerDep
from fieldops.modules.agent.models import RunStatus
from fieldops.modules.agent.runner import Event, RunManager
from fieldops.modules.agent.schemas import (
    AgentRunDetail,
    AgentRunListItem,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    DiagnoseRequest,
    InputRequest,
    MessageCreate,
)
from fieldops.modules.incidents import service as incidents_service
from fieldops.modules.users.models import User

router = APIRouter(tags=["agent"])

AgentUser = Annotated[User, Depends(require(Permission.AGENT_RUN))]
IncidentRef = Annotated[str, Path(pattern=r"^INC-\d{4}-\d{4,6}$")]

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _sse(events: AsyncIterator[Event]) -> StreamingResponse:
    async def body() -> AsyncIterator[str]:
        async for name, data in events:
            yield f"event: {name}\ndata: {json.dumps(data, default=str)}\n\n"

    return StreamingResponse(body(), media_type="text/event-stream", headers=SSE_HEADERS)


def _check_rate(request: Request, user: User) -> None:
    retry_after = request.app.state.agent_limiter.hit(str(user.id))
    if retry_after is not None:
        raise RateLimitedError(
            "Too many agent runs. Try again later.",
            extra={"retry_after_seconds": round(retry_after)},
        )


async def _start(
    runs: RunManager,
    user: User,
    text: str,
    *,
    incident_reference: str | None = None,
    conversation_id: uuid.UUID | None = None,
) -> StreamingResponse:
    run_id = await runs.start(
        user, text, incident_reference=incident_reference, conversation_id=conversation_id
    )
    return _sse(runs.follow(run_id))


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate, user: AgentUser, session: SessionDep
) -> ConversationOut:
    return await service.create_conversation(session, user, payload.title)


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(user: AgentUser, session: SessionDep) -> list[ConversationOut]:
    return await service.list_conversations(session, user)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID, user: AgentUser, session: SessionDep
) -> ConversationDetail:
    return await service.get_conversation(session, user, conversation_id)


@router.post("/conversations/{conversation_id}/messages")
async def post_message(
    conversation_id: uuid.UUID,
    payload: MessageCreate,
    request: Request,
    user: AgentUser,
    session: SessionDep,
    runs: RunManagerDep,
) -> StreamingResponse:
    """Start an agent run for this message and stream its events."""
    await service.get_own_conversation(session, user, conversation_id)
    _check_rate(request, user)
    return await _start(runs, user, payload.content, conversation_id=conversation_id)


@router.post("/incidents/{reference}/diagnose")
async def diagnose_incident(
    reference: IncidentRef,
    payload: DiagnoseRequest,
    request: Request,
    user: AgentUser,
    session: SessionDep,
    runs: RunManagerDep,
) -> StreamingResponse:
    """Diagnose an existing incident; a proposed intervention is attached to it."""
    if not has_permission(user.role, Permission.INCIDENTS_READ):
        raise PermissionDeniedError("Reading incidents is required to diagnose them.")
    incident = await incidents_service.get_detail(session, reference)
    _check_rate(request, user)
    text = (
        f"Diagnose incident {incident.reference} on {incident.equipment_tag} "
        f"({incident.type.value}, severity {incident.severity.value}): {incident.description}"
    )
    if payload.note:
        text += f"\nEngineer note: {payload.note}"
    return await _start(runs, user, text, incident_reference=incident.reference)


@router.get("/agent-runs", response_model=Page[AgentRunListItem])
async def list_runs(
    user: AgentUser,
    session: SessionDep,
    page: Annotated[PageParams, Depends(page_params)],
    status: RunStatus | None = None,
) -> Page[AgentRunListItem]:
    """Own runs; every user's runs with `observability:read`."""
    return await service.list_runs(session, user, page, status=status)


@router.get("/agent-runs/{run_id}", response_model=AgentRunDetail)
async def get_run(
    run_id: uuid.UUID, user: AgentUser, session: SessionDep, runs: RunManagerDep
) -> AgentRunDetail:
    return await service.get_run(session, user, run_id, executing=runs.is_executing(run_id))


@router.get("/agent-runs/{run_id}/events")
async def follow_run(
    run_id: uuid.UUID, user: AgentUser, session: SessionDep, runs: RunManagerDep
) -> StreamingResponse:
    """Events of the run's current (or last) execution segment since this process started."""
    await service.get_visible_run(session, user, run_id)
    return _sse(runs.follow(run_id))


@router.post("/agent-runs/{run_id}/input")
async def answer_clarification(
    run_id: uuid.UUID,
    payload: InputRequest,
    user: AgentUser,
    session: SessionDep,
    runs: RunManagerDep,
) -> StreamingResponse:
    """Answer the run's clarification question and stream the rest of the run."""
    run = await service.get_visible_run(session, user, run_id)
    if run.user_id != user.id:
        raise PermissionDeniedError("Only the user who started the run can answer it.")
    await session.commit()  # release the read transaction before the runner locks the row
    await runs.resume(run_id, payload.answer, expect=RunStatus.WAITING_INPUT)
    return _sse(runs.follow(run_id))
