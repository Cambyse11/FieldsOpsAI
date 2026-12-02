# FieldOps AI — Backend

FastAPI modular monolith. See [../docs/architecture.md](../docs/architecture.md).

```bash
uv sync                      # create .venv from uv.lock (dev group included)
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests
uv run alembic upgrade head  # uses DATABASE_URL from ../.env
uv run python -m fieldops.synthetic.seed --seed 42 [--reset]
uv run pytest                # unit + integration (integration needs TEST_DATABASE_URL)
uv run python -m fieldops.serve --port 8000
```

## Layout

| Path | Content |
|---|---|
| `src/fieldops/core` | Settings, logging, security primitives, errors, DB, CSRF, rate limiting |
| `src/fieldops/auth` | Login / refresh / logout, permission model, `require(...)` dependency |
| `src/fieldops/modules/*` | Domain modules: `models`, `schemas`, `service`, `router` each |
| `src/fieldops/synthetic` | Fictional catalog, deterministic generator, seed CLI |
| `alembic/` | Migrations (a test fails if models and migrations drift) |
| `tests/unit`, `tests/integration` | Integration tests run against a real `*_test` PostgreSQL database |

## Notes

- **Windows:** psycopg's async mode needs a `SelectorEventLoop`. Every entry point uses
  `fieldops.core.event_loop`; run the dev server with `python -m fieldops.serve` rather
  than the `uvicorn` CLI. Linux, Docker and CI are unaffected.
- Integration tests drop and recreate the `public` schema of `TEST_DATABASE_URL`; they
  refuse to run unless the database name ends with `_test`.
- The seed CLI refuses to run when `ENVIRONMENT=production`.
