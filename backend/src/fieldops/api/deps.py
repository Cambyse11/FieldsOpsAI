"""Shared FastAPI dependencies: settings, DB sessions, retrieval models."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fieldops.ai.rag.embeddings import Embedder, get_embedder
from fieldops.ai.rag.ranking import Reranker, get_reranker
from fieldops.core.config import Settings
from fieldops.core.db import Database


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    db: Database = request.app.state.db
    async with db.session_factory() as session:
        yield session


def get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    db: Database = request.app.state.db
    return db.session_factory


def app_embedder(app: FastAPI) -> Embedder:
    """Process-wide embedder, created on first use (loading a model takes seconds)."""
    state = app.state
    if getattr(state, "embedder", None) is None:
        state.embedder = get_embedder(state.settings)
    embedder: Embedder = state.embedder
    return embedder


def app_reranker(app: FastAPI) -> Reranker | None:
    state = app.state
    if not hasattr(state, "reranker"):
        state.reranker = get_reranker(state.settings)
    reranker: Reranker | None = state.reranker
    return reranker


def get_app_embedder(request: Request) -> Embedder:
    return app_embedder(request.app)


def get_app_reranker(request: Request) -> Reranker | None:
    return app_reranker(request.app)


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
SessionFactoryDep = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]
EmbedderDep = Annotated[Embedder, Depends(get_app_embedder)]
RerankerDep = Annotated[Reranker | None, Depends(get_app_reranker)]
