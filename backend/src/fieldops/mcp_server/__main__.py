"""Run the FieldOps MCP server.

    # stdio (e.g. Claude Desktop): the token comes from the environment, never argv
    FIELDOPS_API_TOKEN=fo_pat_... uv run python -m fieldops.mcp_server stdio

    # Streamable HTTP at http://127.0.0.1:8001/mcp; each request sends its own
    # `Authorization: Bearer fo_pat_...`
    uv run python -m fieldops.mcp_server http --port 8001

Database and retrieval settings come from the same environment as the API.
"""

import argparse
import functools
import os
import sys

import uvicorn
from mcp.server.stdio import stdio_server

from fieldops.ai.rag.embeddings import Embedder, get_embedder
from fieldops.ai.rag.ranking import Reranker, get_reranker
from fieldops.core.config import Settings, get_settings
from fieldops.core.db import Database
from fieldops.core.errors import AuthenticationError, PermissionDeniedError
from fieldops.core.event_loop import run
from fieldops.core.logging import configure_logging
from fieldops.mcp_server.server import McpDependencies, authenticate, build_server, http_app

TOKEN_ENV = "FIELDOPS_API_TOKEN"  # noqa: S105 (variable name, not a secret)


def _dependencies(settings: Settings, db: Database, token: str | None) -> McpDependencies:
    @functools.cache
    def embedder() -> Embedder:
        return get_embedder(settings)

    @functools.cache
    def reranker() -> Reranker | None:
        return get_reranker(settings)

    return McpDependencies(
        session_factory=db.session_factory,
        embedder=embedder,
        reranker=reranker,
        calls_per_minute=settings.mcp_calls_per_minute,
        static_token=token,
    )


async def _serve_stdio(settings: Settings, token: str) -> None:
    db = Database(settings)
    deps = _dependencies(settings, db, token)
    try:
        try:  # fail fast on a bad token instead of failing every call
            identity = await authenticate(deps, token)
        except (AuthenticationError, PermissionDeniedError) as exc:
            print(f"fieldops-mcp: {exc.detail}", file=sys.stderr)
            raise SystemExit(2) from None
        print(f"fieldops-mcp: serving stdio as {identity.user.email}", file=sys.stderr)
        server = build_server(deps)
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())
    finally:
        await db.dispose()


async def _serve_http(settings: Settings, host: str, port: int) -> None:
    db = Database(settings)
    try:
        app = http_app(_dependencies(settings, db, None), host=host)
        config = uvicorn.Config(app, host=host, port=port, loop="none")
        await uvicorn.Server(config).serve()
    finally:
        await db.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the FieldOps MCP server.")
    sub = parser.add_subparsers(dest="transport", required=True)
    sub.add_parser("stdio", help=f"stdio transport; token from ${TOKEN_ENV}")
    http = sub.add_parser("http", help="Streamable HTTP transport at /mcp")
    http.add_argument("--host", default="127.0.0.1")
    http.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()

    settings = get_settings()
    # stdout carries the protocol on stdio: logs go to stderr.
    configure_logging(settings.log_level, settings.log_json, stream=sys.stderr)
    if args.transport == "stdio":
        token = os.environ.get(TOKEN_ENV, "").strip()
        if not token:
            parser.error(f"set {TOKEN_ENV} to a personal API token (fo_pat_...)")
        run(_serve_stdio(settings, token))
    else:
        run(_serve_http(settings, args.host, args.port))


if __name__ == "__main__":
    main()
