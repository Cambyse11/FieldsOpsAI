# 0010 — uv, Python 3.14, PostgreSQL 18, single psycopg driver
- Status: Accepted
- Date: 2026-11-30

## Context
Versions available on 2026-11-30 (checked on PyPI / Docker Hub): Python 3.15.2 and 3.14.10,
PostgreSQL 19 and 18 (pgvector 0.8.7 images for both), uv 0.13.x.

## Decision
- **Python 3.14**: one year of ecosystem maturity; 3.15 is a few weeks old and binary
  wheels for the AI/ML dependency tree may lag.
- **PostgreSQL 18** (`pgvector/pgvector:0.8.7-pg18`): same reasoning versus 19.
- **uv** for dependency management: fast, standard `pyproject.toml`, cross-platform lockfile,
  dependency groups (`dev`, `eval`), Python version management.
- **psycopg 3 as the only Postgres driver** (SQLAlchemy `postgresql+psycopg` async):
  `langgraph-checkpoint-postgres` requires psycopg 3, so using asyncpg for the ORM would mean
  two drivers and two connection pools.

## Alternatives considered
- Poetry / pip-tools: mature, slower, less integrated Python version management.
- asyncpg: marginally faster raw driver, but the second-driver cost outweighs it here.

## Consequences
- + One lockfile, one driver, reproducible environments in Docker and CI.
- − Python version pinned below latest; revisit when 3.15 wheels are confirmed for all dependencies.
