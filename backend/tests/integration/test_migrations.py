from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from fieldops.ai.agent.checkpoints import include_object
from fieldops.core.event_loop import run
from fieldops.models import Base


def _diff(connection: Connection) -> list[object]:
    context = MigrationContext.configure(
        connection, opts={"compare_type": True, "include_object": include_object}
    )
    return list(compare_metadata(context, Base.metadata))


async def _schema_diff(url: str) -> list[object]:
    engine = create_async_engine(url)
    async with engine.connect() as connection:
        diff = await connection.run_sync(_diff)
    await engine.dispose()
    return diff


def test_migrations_match_orm_models(seeded_database: str) -> None:
    """A model change without a migration (or vice versa) fails CI here."""
    assert run(_schema_diff(seeded_database)) == []
