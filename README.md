# FieldOps AI

**Enterprise AI operations & incident management platform** — an AI assistant that helps
field and maintenance teams diagnose equipment incidents from evidence, prepare
interventions, and execute them only after human approval.

> **Project status: Phase 7 — production readiness.**
> Working today: the core API (auth, RBAC, audit, equipment / incidents / interventions),
> the RAG engine, the LangGraph diagnostic agent with human approval (served over SSE), an
> MCP server on the same tool registry, and the Next.js web app (dashboard, assistant,
> incidents, equipment, knowledge base, approval center, observability, API tokens),
> OpenTelemetry tracing with optional Langfuse export, in-app run metrics, and a
> reproducible benchmark (40 agent scenarios, retrieval, API latency), and a full Docker
> Compose stack with a hardened CI (architecture contracts, dependency and image scans,
> secret scan, E2E), a security review and a load test.
> Nothing below is claimed as working unless this banner says so. See the
> [roadmap](docs/roadmap.md).

## The business problem

When a remote sensor or data acquisition unit stops reporting, a technician has to
cross-check the equipment record, telemetry, manuals, and past incidents before deciding
whether to send someone on site. That knowledge is scattered and the process is slow.
A plain chatbot makes it worse: it answers confidently without evidence.

FieldOps AI targets this workflow with three non-negotiable properties:

1. **Evidence-grounded** — every claim in a diagnostic cites a document chunk, a database
   record, or a telemetry reading; unsupported statements are labeled as such.
2. **Controlled** — a LangGraph state machine, not a free-running agent; the model never
   writes SQL and never executes actions.
3. **Accountable** — state-changing actions require an authorized human approval, are
   idempotent, and are fully audited.

## Example

> *"The equipment EQ-104 has stopped transmitting data for the last three hours. Identify
> the probable cause and prepare an intervention."*

Target behavior: identify EQ-104 → retrieve its telemetry, model documentation and similar
past incidents in parallel → propose causes with cited evidence and a rubric-based
confidence level → propose an intervention → wait for an engineer's approval → execute
(simulated) → produce a report.

## Architecture at a glance

```mermaid
flowchart LR
    UI[Next.js] --> API[FastAPI modular monolith]
    MCP[MCP clients] --> MCPS[MCP server]
    API --> AG[LangGraph agent]
    MCPS --> T[Permissioned tool registry]
    AG --> T
    T --> DB[(PostgreSQL + pgvector + FTS)]
    AG --> LLM[Anthropic / OpenAI / Mistral]
```

Details: [architecture](docs/architecture.md) · [data model](docs/data-model.md) ·
[API](docs/api.md) · [security](docs/security.md) · [evaluation](docs/evaluation.md) ·
[decisions (ADRs)](docs/decisions/README.md) · [conventions](docs/conventions.md)

## Technology stack

| Layer | Choice | Why (short) |
|---|---|---|
| Backend | Python 3.14, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic | Typed boundaries end to end |
| Data | PostgreSQL 18 + pgvector + full-text search | One datastore for records, vectors, keywords, checkpoints ([ADR-0002](docs/decisions/0002-postgresql-pgvector.md)) |
| Agent | LangGraph | Explicit graph, checkpoints, human interrupts ([ADR-0003](docs/decisions/0003-langgraph-orchestration.md)) |
| LLMs | Anthropic (default), OpenAI, Mistral behind one interface | No lock-in ([ADR-0004](docs/decisions/0004-llm-provider-abstraction.md)) |
| Tools interop | Official MCP Python SDK | Same permissioned tools for external AI clients |
| Observability | OpenTelemetry, Langfuse (optional), in-app metrics | ([ADR-0008](docs/decisions/0008-observability.md)) |
| Evaluation | Pytest, Ragas, custom scenario suite | Measured quality, regression gates |
| Frontend | Next.js 16, TypeScript, Tailwind 4, shadcn/ui, TanStack Query, Recharts, Zod | Same-origin `/api` proxy keeps session cookies first-party ([frontend/README](frontend/README.md)) |
| Delivery | Docker Compose, GitHub Actions, uv | Reproducible locally and in CI |

## Getting started (current state)

Status: **Phase 3 — diagnostic agent**: LangGraph workflow (classification, equipment
identification with clarification, parallel retrieval, bounded tool use, deterministic
evidence validation and confidence, action planning, human approval, idempotent simulated
execution), PostgreSQL checkpoints and an SSE API, on top of the Phase 2 RAG engine and
the Phase 1 core.

The agent defaults to `LLM_PROVIDER=fake`: a rule-based demo policy, deterministic and
free, which is what the tests use. It is not a model; its reports are labelled `fake/...`
and carry no cost. To use a real model, set `LLM_PROVIDER` (`anthropic`, `openai` or
`mistral`), the matching `*_API_KEY`, and `LLM_MODEL` / `LLM_FAST_MODEL`; set the
`LLM_*PRICE*` variables to get cost estimates (none are shown without prices).

The database needs the `pgvector` extension: use the `db` service of `docker compose`
(PostgreSQL 18 + pgvector). If a native PostgreSQL already uses port 5432, set
`POSTGRES_PORT=5433` and point `DATABASE_URL` / `TEST_DATABASE_URL` at it.

Prerequisites: [uv](https://docs.astral.sh/uv/) and a Docker-compatible runtime for the
database (`docker compose up -d db`). The first seed downloads the local embedding and
reranking models (about 150 MB, cached). On networks that block the Hugging Face CDN,
download the files manually and set `EMBEDDING_MODEL_PATH` / `RERANKER_MODEL_PATH`
(see `.env.example`).

```bash
cp .env.example .env          # set JWT_SECRET, POSTGRES_PASSWORD, DATABASE_URL,
                              # TEST_DATABASE_URL and SEED_USER_PASSWORD
docker compose up -d db       # PostgreSQL 18 + pgvector; also creates fieldops_test
cd backend
uv sync
uv run alembic upgrade head
uv run python -m fieldops.synthetic.seed --seed 42      # add --reset to reload
uv run pytest                 # integration tests use TEST_DATABASE_URL (*_test only)
uv run python -m fieldops.evaluation.retrieval   # writes evals/reports/retrieval.md
uv run python -m fieldops.evaluation.benchmark   # writes evals/reports/benchmark.md (*_eval DB)
uv run python -m fieldops.serve --port 8000
# → http://127.0.0.1:8000/api/docs
```

Seeded demo users (password = `SEED_USER_PASSWORD`): `alex.morgan@fieldops.example` (admin),
`sam.rivera@fieldops.example` (engineer), `taylor.kim@fieldops.example` (technician).
Demo scenario: equipment `EQ-104` is offline after a firmware update.

### MCP server

Create a personal API token while signed in (`POST /api/v1/users/me/api-tokens`, shown once),
then either run the server over stdio for a desktop MCP client, or over HTTP:

```bash
cd backend
FIELDOPS_API_TOKEN=fo_pat_... uv run python -m fieldops.mcp_server stdio
uv run python -m fieldops.mcp_server http --port 8001   # clients send Authorization: Bearer
```

A desktop client entry (for example in Claude Desktop's `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "fieldops": {
      "command": "uv",
      "args": ["--directory", "/path/to/fieldops-ai/backend", "run", "python", "-m",
               "fieldops.mcp_server", "stdio"],
      "env": { "FIELDOPS_API_TOKEN": "fo_pat_..." }
    }
  }
}
```

Exposed tools: `search_documentation`, `get_equipment`, `search_incident_history`,
`get_intervention` and `prepare_intervention_request` (creates a draft that a qualified user
must approve in FieldOps; nothing is executed over MCP).

### Web application

```bash
cd frontend
npm ci
npm run dev                   # http://localhost:3000, proxies /api to BACKEND_URL
                              # (default http://127.0.0.1:8000)
```

Sign in with a seeded demo user. Details, tests and the E2E suite: [frontend/README](frontend/README.md).

### Docker

```bash
docker compose --profile demo up -d --build   # db, migrations, demo data, API, web app
# → http://localhost:3000
```

Migrations run automatically, and the `demo` profile loads the synthetic dataset once.
Production checklist, filtered networks and load test results:
[deployment](docs/deployment.md).

## Sections completed in later phases

Evaluation results and performance figures: [evals/reports/benchmark.md](evals/reports/benchmark.md),
generated by the command above. They were produced with the deterministic **fake** LLM
provider, so they measure the orchestration, not a model's reasoning; see
[evaluation](docs/evaluation.md) for what they do and do not show. Screenshots, demo
instructions and future improvements come in Phase 8. No metric is published in this
repository without the run that produced it.

## Data

All equipment, incidents, documents and interventions are **synthetic**, generated by a
reproducible script. No real company data is used.
