# Development Conventions

## Git workflow

- `main` is always releasable: CI green, docs consistent with code.
- Work on short-lived branches: `feat/<scope>`, `fix/<scope>`, `docs/<scope>`,
  `chore/<scope>`, merged through pull requests (squash or rebase, no merge commits on main).
- **Conventional Commits**: `feat(rag): add reciprocal rank fusion`,
  `fix(auth): revoke token family on refresh reuse`, `docs(adr): record observability choice`.
  One logical change per commit; never mix refactors with behavior changes.
- One phase ⇒ one or more PRs, each with a description listing what was tested.
- Secrets never committed. `.env` is git-ignored; `.env.example` contains placeholders only.

## Backend (Python)

- Python 3.14, dependencies managed with **uv**; `uv.lock` committed; `uv sync --locked` in
  Docker and CI.
- `src/` layout, package `fieldops`.
- **Ruff** for lint + format (line length 100), **MyPy strict** on `src/`.
- Full type annotations; Pydantic v2 models at every boundary (HTTP, tools, LLM outputs,
  agent state). No `dict[str, Any]` crossing a module boundary.
- Module layout: `models.py` (ORM) · `schemas.py` (Pydantic) · `repository.py` (DB access,
  parameterized only) · `service.py` (business rules, transactions) · `router.py` (HTTP only).
- Async where it matters (I/O: DB, LLM, HTTP). CPU-bound work (parsing, embedding with a
  local model) runs in a thread pool, not on the event loop.
- Errors: domain exceptions (`NotFoundError`, `PermissionDeniedError`, `ConflictError`…)
  mapped centrally to Problem Details. Never `except Exception: pass`.
- Logging: `structlog`, JSON in non-dev environments, `request_id` bound per request. No
  secrets or raw prompts at INFO level.
- Tests: `tests/unit` (no I/O), `tests/integration` (real Postgres), `tests/api` (HTTP).
  Test names describe behavior: `test_technician_cannot_approve_intervention`.

## Frontend (TypeScript) — Phase 5

- Next.js App Router, strict TypeScript, ESLint, Prettier.
- Server state with TanStack Query; forms validated with Zod schemas that mirror API schemas.
- shadcn/ui components, one design token set (Tailwind theme); no ad-hoc colors.
- Vitest for units, Playwright for critical flows.

## Documentation

- Any change to architecture, security behavior, or evaluation method updates the matching
  doc in the same PR.
- Significant decisions get an ADR (`docs/decisions/NNNN-title.md`, template in that folder).
  ADRs are immutable once accepted; a new ADR supersedes an old one.
- Every number in docs (metrics, latency, cost) links to the run that produced it.

## Line endings

`.gitattributes` enforces LF for source files so containers and CI behave the same as on
Windows development machines.
