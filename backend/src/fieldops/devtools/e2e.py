"""End-to-end test backend (used by the frontend's Playwright suite).

    uv run python -m fieldops.devtools.e2e prepare        # recreate + migrate + seed
    uv run python -m fieldops.devtools.e2e serve --port 8100

The database is `E2E_DATABASE_URL`, or by default `TEST_DATABASE_URL` with its `_test`
suffix replaced by `_e2e` (same server and role). `prepare` deletes everything in it, so
any database whose name does not end with `_e2e` is refused. Seeded users get the password
from `E2E_USER_PASSWORD`. Both commands use the deterministic stack the integration tests
use: hash embedder, no reranker, fake LLM provider; nothing is downloaded. With
`E2E_MODELS=configured` the embedder and reranker from `.env` are used instead.
"""

import argparse
import os
import sys
from pathlib import Path

import uvicorn
from pydantic import SecretStr
from sqlalchemy import make_url

from fieldops.core.config import EmbeddingProvider, LLMProvider, Settings
from fieldops.core.event_loop import run
from fieldops.devtools import database
from fieldops.main import create_app
from fieldops.synthetic.seed import seed

BACKEND_DIR = Path(__file__).resolve().parents[3]
MIN_PASSWORD_LENGTH = 12


def _from_dotenv(key: str) -> str | None:
    env_file = BACKEND_DIR.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1].strip() or None
    return None


def e2e_database_url() -> str:
    url = os.environ.get("E2E_DATABASE_URL") or ""
    if not url:
        test_url = os.environ.get("TEST_DATABASE_URL") or _from_dotenv("TEST_DATABASE_URL")
        if test_url and test_url.endswith("_test"):
            url = test_url.removesuffix("_test") + "_e2e"
    name = make_url(url).database if url else None
    if not name or not name.endswith("_e2e"):
        sys.exit("Set E2E_DATABASE_URL (or TEST_DATABASE_URL) to a database named *_e2e.")
    return url


def e2e_settings(url: str) -> Settings:
    """Fake LLM always. Hash embeddings unless E2E_MODELS=configured, which keeps the
    embedder and reranker configured in .env (used to capture realistic screenshots)."""
    models: dict[str, object] = {}
    if os.environ.get("E2E_MODELS") != "configured":
        models = {"embedding_provider": EmbeddingProvider.HASH, "reranker_enabled": False}
    return Settings(
        database_url=SecretStr(url),
        llm_provider=LLMProvider.FAKE,
        cookie_secure=False,  # plain http on localhost
        **models,  # type: ignore[arg-type]
    )


def prepare() -> None:
    url = e2e_database_url()
    password = os.environ.get("E2E_USER_PASSWORD", "")
    if len(password) < MIN_PASSWORD_LENGTH:
        sys.exit(f"Set E2E_USER_PASSWORD (at least {MIN_PASSWORD_LENGTH} characters).")
    run(database.recreate(url))
    database.migrate(url)
    run(seed(e2e_settings(url), seed_value=42, reset=True, password=password))


def serve(host: str, port: int) -> None:
    app = create_app(e2e_settings(e2e_database_url()))
    config = uvicorn.Config(app, host=host, port=port, loop="none")
    run(uvicorn.Server(config).serve())


def main() -> None:
    parser = argparse.ArgumentParser(description="End-to-end test backend.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("prepare", help="recreate, migrate and seed the *_e2e database")
    server = sub.add_parser("serve", help="run the API against the *_e2e database")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8100)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare()
    else:
        serve(args.host, args.port)


if __name__ == "__main__":
    main()
