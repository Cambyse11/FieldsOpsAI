# syntax=docker/dockerfile:1
# Multi-stage build: dependencies are resolved from the committed uv.lock only.

FROM ghcr.io/astral-sh/uv:0.13.10 AS uv

FROM python:3.14.10-slim-trixie AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Install dependencies first (cached layer), then the project itself.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY README.md alembic.ini ./
COPY alembic ./alembic
RUN uv sync --locked --no-dev

FROM python:3.14.10-slim-trixie AS runtime
# Debian security updates on top of the base image (pinned tags are not rebuilt for every
# fix). Set OS_SECURITY_UPDATES=false only where the build cannot reach the Debian mirrors.
ARG OS_SECURITY_UPDATES=true
RUN if [ "$OS_SECURITY_UPDATES" = "true" ]; then         apt-get update         && apt-get upgrade -y --no-install-recommends         && rm -rf /var/lib/apt/lists/*;     fi
# No pip at run time: the base image's pip vendors its own (older) urllib3 and msgpack,
# which image scanners report.
RUN python -m pip uninstall -y pip     && rm -f /usr/local/bin/pip*
RUN groupadd --system app && useradd --system --gid app --home /app app     && mkdir -p /var/cache/fieldops/models     && chown app:app /var/cache/fieldops/models
WORKDIR /app
COPY --from=builder --chown=app:app /app /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live')"
# Keep-alive longer than the Next.js proxy's idle connections, so the proxy never reuses a
# connection uvicorn is closing (seen as ECONNRESET under load).
CMD ["uvicorn", "fieldops.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--no-server-header", "--timeout-keep-alive", "65"]
