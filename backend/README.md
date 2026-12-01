# FieldOps AI — Backend

FastAPI modular monolith. See [../docs/architecture.md](../docs/architecture.md).

```bash
uv sync                      # create .venv from uv.lock (dev group included)
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest
uv run uvicorn fieldops.main:create_app --factory --reload
```
