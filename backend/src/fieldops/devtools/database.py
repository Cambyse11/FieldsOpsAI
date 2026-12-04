"""Throwaway databases for end-to-end tests and evaluation runs.

Only databases whose name ends with an allowed suffix (`_e2e`, `_eval`) can be recreated,
so a misconfigured URL can never wipe the development or production database.
"""

from pathlib import Path
from typing import Final

from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND_DIR: Final = Path(__file__).resolve().parents[3]
DISPOSABLE_SUFFIXES: Final = ("_e2e", "_eval")


def derived_url(url: str, suffix: str) -> str:
    """Same server and role, database `<name><suffix>` (any `_test` suffix replaced)."""
    parsed = make_url(url)
    name = (parsed.database or "").removesuffix("_test")
    return parsed.set(database=f"{name}{suffix}").render_as_string(hide_password=False)


def check_disposable(url: str) -> None:
    name = make_url(url).database or ""
    if not name.endswith(DISPOSABLE_SUFFIXES):
        raise SystemExit(
            f"Refusing to recreate database '{name}': its name must end with "
            f"{' or '.join(DISPOSABLE_SUFFIXES)}."
        )


async def recreate(url: str) -> None:
    """Create the database if needed, then drop and recreate its public schema."""
    check_disposable(url)
    parsed = make_url(url)
    maintenance = create_async_engine(parsed.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with maintenance.connect() as connection:
        exists = await connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": parsed.database}
        )
        if not exists:
            await connection.execute(text(f'CREATE DATABASE "{parsed.database}"'))
    await maintenance.dispose()

    engine = create_async_engine(url)
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


def migrate(url: str) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["database_url"] = url
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
