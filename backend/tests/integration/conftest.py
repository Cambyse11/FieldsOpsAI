"""Integration test infrastructure: a real PostgreSQL test database.

- Requires TEST_DATABASE_URL (from the environment or the repository .env); the
  integration tests are skipped with a clear message when it is not configured.
- Once per session: drop and recreate the `public` schema, run Alembic migrations to head,
  load the deterministic synthetic dataset (seed 42) with a known test password.
- Tests that write data create their own records, so they stay independent.
"""

import os
from collections.abc import Coroutine, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from fieldops.ai.rag.embeddings import HashEmbedder
from fieldops.core.config import EmbeddingProvider, Environment, LLMProvider, Settings
from fieldops.core.db import Database
from fieldops.core.event_loop import loop_factory, run
from fieldops.main import create_app
from fieldops.synthetic.generator import generate_dataset
from fieldops.synthetic.seed import load_corpus, load_dataset

BACKEND_DIR = Path(__file__).resolve().parents[2]
TEST_PASSWORD = "integration-test-password"  # test-only value for seeded demo users
ADMIN = "alex.morgan@fieldops.example"
ENGINEER = "sam.rivera@fieldops.example"
ENGINEER_2 = "jordan.lee@fieldops.example"
TECHNICIAN = "taylor.kim@fieldops.example"


def _test_database_url() -> str | None:
    if url := os.environ.get("TEST_DATABASE_URL"):
        return url
    env_file = BACKEND_DIR.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("TEST_DATABASE_URL="):
                return line.split("=", 1)[1].strip() or None
    return None


@pytest.fixture(scope="session")
def database_url() -> str:
    url = _test_database_url()
    if url is None:
        pytest.skip("TEST_DATABASE_URL is not configured; skipping integration tests.")
    if not url.rsplit("/", 1)[-1].endswith("_test"):
        pytest.exit("Refusing to run: TEST_DATABASE_URL must point to a *_test database.")
    return url


def _run(coro: Coroutine[Any, Any, None]) -> None:
    run(coro)


async def _reset_schema(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


async def _seed(settings: Settings) -> None:
    db = Database(settings)
    async with db.session_factory() as session:
        data = generate_dataset(42, reference_time=datetime.now(UTC))
        await load_dataset(session, data, TEST_PASSWORD)
        await session.commit()
    await load_corpus(db.session_factory, HashEmbedder(), ADMIN, settings.max_upload_bytes)
    await db.dispose()


def run_migrations(url: str, revision: str = "head", *, downgrade: bool = False) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["database_url"] = url
    config.attributes["configure_logger"] = False
    if downgrade:
        command.downgrade(config, revision)
    else:
        command.upgrade(config, revision)


@pytest.fixture(scope="session")
def settings(database_url: str) -> Settings:
    return Settings(
        environment=Environment.TEST,
        database_url=SecretStr(database_url),
        jwt_secret=SecretStr("integration-tests-" + "x" * 40),
        cookie_secure=False,  # TestClient talks plain http
        # Deterministic, download-free retrieval stack; quality is evaluated separately.
        embedding_provider=EmbeddingProvider.HASH,
        reranker_enabled=False,
        # Never a real provider in tests, whatever the local .env says.
        llm_provider=LLMProvider.FAKE,
    )


@pytest.fixture(scope="session")
def seeded_database(database_url: str, settings: Settings) -> str:
    _run(_reset_schema(database_url))
    # Round trip: every migration must also downgrade cleanly.
    run_migrations(database_url)
    run_migrations(database_url, "base", downgrade=True)
    run_migrations(database_url)
    _run(_seed(settings))
    return database_url


@pytest.fixture
def client(seeded_database: str, settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(
        app,
        headers={"X-Requested-With": "pytest"},
        backend_options={"loop_factory": loop_factory()},
    ) as test_client:
        yield test_client


def login(client: TestClient, email: str, password: str = TEST_PASSWORD) -> None:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
