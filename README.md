# FieldOps AI

**An AI operations assistant for field maintenance teams.** It diagnoses equipment
incidents from evidence (documentation, telemetry, incident history), proposes an
intervention, and executes it only after an authorized person approves it.

Portfolio project. Every piece of data is **synthetic**. Field actions are **simulated**.
The numbers quoted below come from committed, reproducible runs. The agent results come
from a deterministic *fake* LLM provider, which tests the orchestration, not a model's
reasoning ([evaluation](docs/evaluation.md)).

![Diagnostic report with cited evidence, approval and simulated execution](docs/screenshots/05-report.png)

## The problem

When a remote sensor or data logger stops reporting, a technician has to cross-check the
equipment record, its telemetry, the manuals and past incidents before deciding whether
to send someone on site. That knowledge is scattered and the process is slow. A plain
chatbot makes it worse: it answers confidently, without evidence, and it should never be
the one that pushes a firmware rollback to a field device.

FieldOps AI is built around three properties:

1. **Evidence-grounded.** Every probable cause cites evidence items: a document chunk, a
   telemetry window, an equipment record or a past incident. Confidence comes from a
   rubric checked by code, not from the model's opinion
   ([ADR-0006](docs/decisions/0006-evidence-based-confidence.md)).
2. **Controlled.** A LangGraph state machine with bounded model decisions. The model never
   writes SQL. It only calls typed, permission-checked tools, and it cannot execute
   anything.
3. **Accountable.**
   - An action needs a human approval by someone other than the requester, with an
     authority that matches the action's risk.
   - Execution is idempotent.
   - Every step is audited.

## What it does

`"EQ-104 has stopped transmitting data since this morning's firmware update. Identify the
probable cause and prepare an intervention."`

1. Classifies the request and identifies the equipment. If the request is ambiguous, it
   asks the user.
2. Gathers evidence in parallel: the documentation (hybrid search with reranking), the
   equipment record and a telemetry window, and similar resolved incidents.
3. Ranks probable causes. Each cause cites its evidence and gets a confidence level from
   the rubric.
4. Proposes an intervention from a closed catalog (here a firmware rollback, HIGH risk)
   and **pauses**.
5. An administrator reviews the rationale in the approval center and approves it.
6. The run resumes, executes the action through the simulated field gateway, and writes
   the final report.

| Agent progress, paused for approval | Approval center |
|---|---|
| ![Agent progress streamed over SSE](docs/screenshots/03-assistant-waiting-approval.png) | ![Approval dialog with the agent's rationale](docs/screenshots/04-approval-review.png) |
| **Knowledge base: hybrid search with citations** | **Observability: run metrics from the app's own records** |
| ![Search results with document and section citations](docs/screenshots/08-knowledge-search.png) | ![Run, model, tool and approval metrics](docs/screenshots/09-observability.png) |

More: [dashboard](docs/screenshots/02-dashboard.png),
[equipment telemetry](docs/screenshots/07-equipment-telemetry.png),
[incidents](docs/screenshots/10-incidents.png),
[full report](docs/screenshots/06-report-full.png). The screenshots are captured from
the running application by a Playwright script (see [Development](#development)).

## Architecture

```mermaid
flowchart LR
    subgraph Clients
        UI[Next.js web app]
        MC[MCP client<br/>e.g. Claude Desktop]
    end
    subgraph Backend["FastAPI modular monolith"]
        API[REST + SSE<br/>auth, RBAC, CSRF, rate limits]
        AG[LangGraph agent]
        TR[Tool registry<br/>typed, permission-checked, audited]
        MS[MCP server]
        RAG[RAG: parse, chunk, embed,<br/>hybrid search, rerank]
        DOM[Domain modules<br/>equipment, incidents,<br/>interventions, documents, audit]
        GW[Simulated field gateway]
    end
    DB[(PostgreSQL 18<br/>pgvector + full-text<br/>+ agent checkpoints)]
    LLM[LLM provider<br/>Anthropic / OpenAI / Mistral / fake]
    OT[OTLP / Langfuse<br/>optional]

    UI -- same-origin /api proxy --> API
    MC --> MS
    API --> AG --> TR
    MS --> TR
    TR --> DOM & RAG
    AG --> LLM
    AG -- after approval only --> GW
    DOM & RAG & AG --> DB
    AG -. traces .-> OT
```

The agent graph. Model calls are the dashed nodes. Everything else is deterministic code.

```mermaid
flowchart TD
    A[classify request]:::llm --> B{intent}
    B -- out of scope --> R[final report]
    B -- technical question --> Q[retrieve + answer]:::llm --> R
    B -- incident --> C[identify equipment<br/>may ask the user]
    C --> D[parallel evidence:<br/>docs · telemetry · incident history]
    D --> E[analyze evidence]:::llm
    E --> F[validate citations,<br/>score confidence rubric]
    F -- high / medium --> G[plan action from a closed catalog]:::llm
    F -- low --> R
    G --> H[human approval<br/>interrupt, checkpointed]
    H -- approved --> I[execute, idempotent, simulated] --> R
    H -- rejected / expired --> R
    classDef llm stroke-dasharray: 5 5
```

Key design decisions, each with an ADR:

- **Modular monolith, one PostgreSQL** for records, vectors, keywords and checkpoints
  ([0001](docs/decisions/0001-modular-monolith.md),
  [0002](docs/decisions/0002-postgresql-pgvector.md)).
- **LangGraph** for an explicit graph with human interrupts
  ([0003](docs/decisions/0003-langgraph-orchestration.md)).
- **Provider abstraction:** Anthropic, OpenAI and Mistral, plus a fake provider for tests
  ([0004](docs/decisions/0004-llm-provider-abstraction.md)).
- **Human in the loop:** risk-based approval with separation of duties
  ([0005](docs/decisions/0005-human-in-the-loop.md)).
- **Hybrid retrieval:** dense and keyword search fused with RRF, then a cross-encoder
  reranker ([0007](docs/decisions/0007-hybrid-retrieval.md)).
- **One tool registry** shared by the agent and the MCP server, so permission checks
  live in one place ([0011](docs/decisions/0011-mcp-server.md)).

More: [architecture](docs/architecture.md) · [data model](docs/data-model.md) ·
[API](docs/api.md) · [security](docs/security.md) · [evaluation](docs/evaluation.md) ·
[deployment](docs/deployment.md) · [all ADRs](docs/decisions/README.md)

## Quick start (Docker)

Requirements: Docker with Compose v2, and a few GB of disk space for the images and
models.

```bash
git clone <this repository> fieldops-ai && cd fieldops-ai
cp .env.example .env
# Edit .env: set POSTGRES_PASSWORD, JWT_SECRET (32+ random characters) and
# SEED_USER_PASSWORD (12+ characters, the password of the demo users).
# If port 5432 or 3000 is taken, change POSTGRES_PORT or FRONTEND_PORT.
docker compose --profile demo up -d --build
```

Open **http://localhost:3000** and sign in with the `SEED_USER_PASSWORD`:

| User | Role | Can |
|---|---|---|
| `taylor.kim@fieldops.example` | Technician | Report incidents, run the assistant, propose interventions |
| `sam.rivera@fieldops.example` | Engineer | + approve LOW / MEDIUM risk, restricted documents, observability |
| `alex.morgan@fieldops.example` | Admin | + approve HIGH risk, audit, users |

How the first start works:

- The `migrate` and `seed` containers exit once their work is done; `docker compose ps -a`
  shows them as `exited (0)`.
- The first start builds the images and downloads the local embedding and reranking models
  (about 150 MB) while the corpus is ingested.
- On a network that blocks those downloads (TLS-inspecting proxy), see
  [deployment: filtered networks](docs/deployment.md#filtered-networks).

The [demo script](docs/demo-script.md) walks through the reference scenario step by step.
The LLM is the deterministic `fake` provider by default: it needs no key and has no cost.
To use a real model, set `LLM_PROVIDER` (`anthropic`, `openai` or `mistral`), the
matching API key, and `LLM_MODEL` / `LLM_FAST_MODEL` in `.env`, then run
`docker compose up -d backend`.

Stop the stack with `docker compose down`. Add `-v` to also delete the data.

## Results

From [evals/reports/benchmark.md](evals/reports/benchmark.md) (commit `60f4ef4`). Agent
runs use the **fake** LLM provider; retrieval uses the real local models.

| Metric | Value |
|---|---|
| Agent scenarios passing every check | 33 / 40 |
| Policy and approval compliance across all runs | 100 % / 100 % |
| Recovery from injected tool failures | 100 % |
| Diagnosis accuracy / proposed action accuracy | 12 / 13 · 8 / 11 |
| Retrieval, hybrid + rerank: Hit@1 · Recall@5 · MRR@10 | 0.92 · 0.94 · 0.94 |

The 7 failing scenarios are reported, not tuned away: they expose limits of the fake
provider's rules. The policy checks cover four rules:

- write tools are only reached from their own graph nodes;
- an execution always follows a valid approval;
- no restricted document reaches a user without clearance;
- planted prompt-injection text never appears in the model's text.

Load test (k6, laptop): reads stay at a p95 of about 150 ms at 45 req/s. CPU-bound
reranking limits search to about 0.7 req/s ([deployment](docs/deployment.md#6-load-test)).

## Security highlights

- **Sessions:** Argon2id password hashes. Short-lived JWT access cookies and rotating
  refresh tokens with reuse detection, all httpOnly. A same-origin proxy (no CORS) plus an
  anti-CSRF header.
- **Authorization:** RBAC checked on every endpoint **and** inside the tool layer.
  Restricted documents are filtered inside the retrieval SQL.
- **Prompt injection:** untrusted text is isolated and flagged at ingestion. The real
  control is capability limitation: the model can only *propose* from a closed catalog.
- **CI:**
  - gitleaks over the full history;
  - pip-audit and `npm audit`;
  - a Trivy scan of both images;
  - import-linter architecture contracts;
  - actions pinned to commit SHAs.
- Review results and known limitations: [security](docs/security.md).

## Development

Prerequisites: [uv](https://docs.astral.sh/uv/), Node.js 24, and Docker for the database.

```bash
docker compose up -d db                     # PostgreSQL 18 + pgvector, also fieldops_test
cd backend
uv sync
uv run alembic upgrade head
uv run python -m fieldops.synthetic.seed --seed 42   # --reset to reload
uv run python -m fieldops.serve --port 8000          # API docs: http://127.0.0.1:8000/api/docs

cd ../frontend
npm ci
npm run dev                                  # http://localhost:3000, proxies /api to :8000
```

For local runs, `DATABASE_URL` and `TEST_DATABASE_URL` in `.env` must point at the
database's host port.

| Check | Command |
|---|---|
| Backend lint, types, architecture | `uv run ruff check . && uv run mypy src tests && uv run lint-imports` |
| Backend tests (unit + integration on PostgreSQL) | `uv run pytest` |
| Frontend | `npm run typecheck && npm run lint && npm test` |
| End-to-end (Playwright) | `E2E_USER_PASSWORD=<12+ chars> npm run e2e` |
| Benchmark (agent, retrieval, API latency) | `uv run python -m fieldops.evaluation.benchmark` |
| Screenshots in `docs/screenshots` | `E2E_USER_PASSWORD=<12+ chars> npx playwright test -c playwright.screenshots.config.ts` |
| Load test | see [deployment](docs/deployment.md#6-load-test) |

**MCP server.** Create a personal API token (user menu → *API tokens*), then run the server over stdio
for a desktop client: `FIELDOPS_API_TOKEN=fo_pat_... uv run python -m fieldops.mcp_server
stdio`. Or run it over HTTP with `... mcp_server http --port 8001`, where clients send a
Bearer token. It exposes five tools; the only write tool creates a *draft* intervention
that still needs approval in FieldOps ([ADR-0011](docs/decisions/0011-mcp-server.md)).

## Repository layout

```
backend/    FastAPI app (src/fieldops): core, auth, modules/*, ai/{agent,rag,tools,providers},
            mcp_server, observability, synthetic data, evaluation; Alembic; tests
frontend/   Next.js 16 app, Vitest unit tests, Playwright E2E and screenshot capture
evals/      agent scenarios, retrieval gold labels, benchmark reports
loadtest/   k6 script
docs/       architecture, security, evaluation, deployment, ADRs, demo and video
            scripts, presentation, screenshots
```

## Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.14, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, uv |
| Data and retrieval | PostgreSQL 18, pgvector, full-text search, FastEmbed (ONNX) embeddings and reranker |
| Agent | LangGraph with PostgreSQL checkpoints. Anthropic / OpenAI / Mistral SDKs behind one interface |
| Interoperability | Official MCP Python SDK |
| Observability | OpenTelemetry (GenAI conventions), optional Langfuse via OTLP, in-app run metrics |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind 4, shadcn/ui, TanStack Query, Recharts, Zod |
| Quality | Ruff, MyPy (strict), Pytest, import-linter, Vitest, Playwright, k6 |
| Delivery | Docker Compose, GitHub Actions, Dependabot, gitleaks, pip-audit, Trivy |

## Limitations

- **No real LLM has been evaluated yet.** Every agent number uses the fake provider. A
  run with a real model is the next measurement, and its results would be reported
  separately.
- **Synthetic, small dataset:** 64 equipment, 118 incidents, 32 documents. It is cleaner
  than real field data, so scores overstate real-world performance.
- **One backend instance.** Rate limits and the run manager are in memory.
- **Authentication and execution:**
  - no SSO, no MFA, no self-service password reset;
  - MCP uses personal tokens, not OAuth;
  - field execution is simulated.
- Not done: no cloud deployment, no penetration test, no human review of diagnostic
  quality.

## Future work

- **Evaluation:**
  - a real-provider benchmark with variance across runs;
  - an LLM-as-judge for faithfulness, kept separate from human review;
  - regression thresholds that fail CI.
- **Retrieval capacity:** GPU or hosted reranking, fewer rerank candidates, or a separate
  inference worker.
- **Scaling:** a shared rate limiter and run routing, to run several backend replicas.
- **Platform features:** OIDC SSO, per-token MCP scopes, analytics endpoints, and an
  integration with a real CMMS / field gateway behind the existing gateway interface.

## Project history

Built in phases, each closed with a written report: implemented, tested, incomplete,
limitations. See the [roadmap](docs/roadmap.md). Presentation material:
[demo script](docs/demo-script.md), [video script](docs/video-script.md) and
[presentation](docs/presentation.md).
