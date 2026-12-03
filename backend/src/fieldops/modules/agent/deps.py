"""Process-wide run manager, created on first use (it opens the checkpoint pool)."""

from typing import Annotated

from fastapi import Depends, Request

from fieldops.ai.providers.registry import get_llm_client
from fieldops.ai.tools.catalog import build_registry
from fieldops.ai.tools.gateway import SimulatedFieldGateway
from fieldops.api.deps import app_embedder, app_reranker
from fieldops.core.db import Database
from fieldops.modules.agent.runner import RunManager


async def get_run_manager(request: Request) -> RunManager:
    app = request.app
    state = app.state
    manager: RunManager | None = getattr(state, "run_manager", None)
    if manager is not None:
        return manager
    async with state.run_manager_lock:
        if getattr(state, "run_manager", None) is None:
            db: Database = state.db
            state.run_manager = await RunManager.create(
                state.settings,
                session_factory=db.session_factory,
                llm=getattr(state, "llm_client", None) or get_llm_client(state.settings),
                tools=build_registry(),
                gateway=getattr(state, "field_gateway", None) or SimulatedFieldGateway(),
                embedder=lambda: app_embedder(app),
                reranker=lambda: app_reranker(app),
            )
    created: RunManager = state.run_manager
    return created


RunManagerDep = Annotated[RunManager, Depends(get_run_manager)]
