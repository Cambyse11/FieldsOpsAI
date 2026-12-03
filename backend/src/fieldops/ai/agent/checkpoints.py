"""LangGraph checkpoint tables.

LangGraph owns their schema and migrates it with `AsyncPostgresSaver.setup()`, which uses
`CREATE INDEX CONCURRENTLY`: that statement waits for every open transaction in the
database, so it must never run inside request handling. It runs as part of
`alembic upgrade` (see alembic/env.py), on its own autocommit connection.
"""

from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

LANGGRAPH_TABLES = frozenset(
    {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}
)


def include_object(
    obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any
) -> bool:
    """Alembic filter: LangGraph's tables (and their indexes) are not ours to migrate."""
    if type_ == "table":
        return name not in LANGGRAPH_TABLES
    if type_ in ("index", "unique_constraint", "foreign_key_constraint"):
        table = getattr(obj, "table", None)
        return getattr(table, "name", None) not in LANGGRAPH_TABLES
    return True


def postgres_conninfo(database_url: str) -> str:
    """SQLAlchemy URL -> libpq URL (LangGraph's saver uses psycopg directly)."""
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


async def ensure_checkpoint_tables(database_url: str) -> None:
    async with AsyncPostgresSaver.from_conn_string(postgres_conninfo(database_url)) as saver:
        await saver.setup()
