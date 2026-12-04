# FieldOps AI — System Architecture

> Status: **Phase 0 (design)**. This document describes the *target* architecture.
> Sections are marked when a component is not implemented yet. The document is
> updated at the end of every phase so that it never describes code that does not exist
> as if it did.

## 1. Product understanding

FieldOps AI is an operational assistant for teams that maintain distributed technical
equipment (monitoring sensors, data acquisition units, power supplies, communication
gateways, environmental stations).

The core loop it supports:

1. A technician reports a symptom in natural language
   (*"EQ-104 has stopped transmitting data for three hours"*).
2. The system identifies the equipment, gathers **evidence** from three sources —
   technical documentation (RAG), equipment/telemetry records (SQL), and incident history
   (SQL) — and produces a **diagnostic whose every claim is traceable to evidence**.
3. It proposes an intervention. Anything that changes the state of the world is
   **proposed, never executed**, until an authorized human approves it.
4. Every step is logged, traced, and measurable.

What makes this an *enterprise* system rather than a chatbot:

| Concern | Chatbot approach | FieldOps AI approach |
|---|---|---|
| Control flow | One LLM call, free tool use | Explicit state graph with bounded LLM decisions |
| Facts | Whatever the model says | Only evidence items with stable IDs; unsupported claims are flagged |
| Confidence | "I'm 85% sure" | Deterministic rubric over evidence criteria |
| Writes | Tool call executes | Proposal → human approval → idempotent execution |
| Data access | Model writes SQL | Predefined, parameterized, permission-checked operations |
| Quality | "Looks good" | Reproducible evaluation suite + regression gates |

## 2. High-level architecture

A **modular monolith** (see [ADR-0001](decisions/0001-modular-monolith.md)): one backend
deployable, internally split into modules with explicit boundaries, plus a separate
Next.js frontend and a single PostgreSQL database.

```mermaid
flowchart LR
    subgraph Client
        UI[Next.js frontend<br/>App Router + shadcn/ui]
        MCPC[MCP client<br/>e.g. Claude Desktop]
    end

    subgraph Backend["FastAPI backend (modular monolith)"]
        API[REST API + SSE<br/>auth, RBAC, rate limit]
        DOM[Domain modules<br/>equipment, incidents,<br/>interventions, documents, audit]
        AG[Agent runtime<br/>LangGraph]
        RAG[RAG engine<br/>ingest, retrieve, rerank]
        PROV[LLM provider layer<br/>Anthropic / OpenAI / Mistral]
        TOOLS[Tool registry<br/>typed, permissioned]
        MCPS[MCP server<br/>same tool registry]
        GW[Field gateway<br/>simulated execution]
    end

    PG[(PostgreSQL 18<br/>+ pgvector + FTS<br/>+ LangGraph checkpoints)]
    LF[Langfuse<br/>optional]
    LLM[(LLM APIs)]

    UI -- same-origin /api proxy --> API
    MCPC -- stdio / streamable HTTP --> MCPS
    API --> DOM
    API --> AG
    AG --> TOOLS
    MCPS --> TOOLS
    TOOLS --> DOM
    TOOLS --> RAG
    AG --> PROV --> LLM
    RAG --> PG
    DOM --> PG
    AG --> PG
    AG --> GW
    AG -. OTel traces .-> LF
```

Key structural decision: **the agent and the MCP server share one tool registry**. A tool
is defined once (input schema, output schema, required permission, read/write flag) and
exposed to both. Permission checks live in the tool layer, not in the transport, so they
cannot be bypassed by choosing a different entry point.

## 3. Component responsibilities

| Component | Responsibility | Must NOT |
|---|---|---|
| `core` | Settings, logging, DB session, error model, security primitives | Contain business rules |
| `auth` | Login, token issuance/rotation, current-user resolution, permission policy | Know about equipment or incidents |
| `equipment`, `incidents`, `interventions`, `documents`, `audit`, `users` | Domain models, repositories (parameterized SQL only), services, routers | Call an LLM |
| `ai.providers` | Uniform interface over LLM/embedding APIs; usage & cost accounting | Contain prompts for a specific use case |
| `ai.rag` | Parsing, chunking, embedding, hybrid retrieval, reranking, citation objects | Decide what the answer is |
| `ai.tools` | Typed tool definitions wrapping domain services, with permission checks | Execute writes without an approval record |
| `ai.agent` | LangGraph state, nodes, routing, confidence rubric, prompts | Touch the DB except via tools/services |
| `mcp_server` | Expose a *subset* of tools over MCP, map MCP identity to an app user | Expose raw SQL or approval capabilities |
| `observability` | OTel setup, Langfuse integration, run/step persistence | Block a request if tracing fails |
| `evaluation` (+ top-level `evals/`) | Runners, scoring and benchmark in `fieldops.evaluation`; scenario/gold datasets and reports in `evals/` | Be imported by application modules |

Module boundary rules, checked in CI by `import-linter` (contracts in
`backend/pyproject.toml`):

- `core` imports no other application package.
- Application code never imports `evaluation`, `devtools` or `synthetic`.
- Domain modules never import `ai.agent`, `ai.providers` or `ai.tools`. One exception:
  the approval endpoint resumes the paused agent run.
- `ai.providers` knows nothing about the use case. One exception: the fake provider loads
  the agent's demo policy.
- `ai.agent` never imports ORM models or the database session. It reads data through
  tools and domain services.
- `mcp_server` cannot reach the agent graph, its run manager or a model client.

Deviation from the Phase 0 plan: domain modules may import each other's ORM models,
which the plan forbade. Foreign-key joins (an incident's equipment, an intervention's
requester) need them, and wrapping every join in a service call would add indirection
without protecting anything.

## 4. Directory structure (target)

Only directories that exist in the repository today are implemented; the rest is the plan.

```
fieldops-ai/
├── backend/
│   ├── pyproject.toml            # uv-managed, dependency groups (dev, eval)
│   ├── uv.lock                   # pinned lockfile (generated in Phase 1)
│   ├── Dockerfile
│   ├── alembic.ini
│   ├── alembic/versions/
│   ├── src/fieldops/
│   │   ├── main.py               # app factory
│   │   ├── core/                 # config, logging, db, errors, security, rate limiting
│   │   ├── api/                  # router aggregation, health, dependencies
│   │   ├── modules/
│   │   │   ├── users/            # models.py schemas.py repository.py service.py router.py
│   │   │   ├── equipment/
│   │   │   ├── incidents/
│   │   │   ├── documents/
│   │   │   ├── interventions/    # proposals, approvals, idempotent execution
│   │   │   ├── audit/
│   │   │   └── analytics/
│   │   ├── ai/
│   │   │   ├── providers/        # base.py anthropic.py openai.py mistral.py registry.py pricing.py
│   │   │   ├── rag/              # parsing.py chunking.py scanning.py embeddings.py ranking.py
│   │   │   ├── tools/            # registry.py + one file per tool family
│   │   │   ├── agent/            # state.py graph.py nodes/ routing.py confidence.py prompts/
│   │   │   └── guardrails/       # untrusted-content wrapping, output validation
│   │   ├── synthetic/            # catalog, dataset generator, corpus generator, seed
│   │   ├── evaluation/           # runners (retrieval now), linted and type-checked with the app
│   │   ├── gateway/              # FieldGateway protocol + SimulatedFieldGateway
│   │   ├── mcp_server/           # server.py (tools, identity), __main__.py (stdio / http)
│   │   └── observability/
│   ├── scripts/                  # seed.py, ingest_corpus.py
│   └── tests/
│       ├── unit/  integration/  api/
├── frontend/                     # Next.js app (Phase 5)
├── data/
│   ├── corpus/                   # generated technical documents (Phase 2)
├── evals/
│   ├── scenarios/                # YAML scenarios (input, expected tools, expected policy)
│   ├── datasets/                 # gold labels (retrieval_gold.json)
│   └── reports/                  # generated, committed benchmark reports
├── docs/
│   ├── architecture.md  data-model.md  api.md  security.md  evaluation.md
│   ├── deployment.md  roadmap.md  conventions.md
│   └── decisions/                # ADRs
├── .github/workflows/ci.yml  .github/dependabot.yml
├── docker-compose.yml        # full stack; docker-compose.models.yml: local model overlay
├── loadtest/api-load.js      # k6
└── .env.example
```

## 5. Main data flow — diagnostic request

```mermaid
sequenceDiagram
    actor T as Technician
    participant FE as Frontend
    participant API as FastAPI
    participant G as LangGraph agent
    participant TL as Tool layer
    participant DB as PostgreSQL
    participant L as LLM provider
    actor E as Engineer

    T->>FE: "EQ-104 stopped transmitting for 3h"
    FE->>API: POST /conversations/{id}/messages
    API->>G: start run (thread_id, user context)
    API-->>FE: SSE stream (node progress, tool calls)
    G->>L: classify request + extract entities (structured output)
    G->>TL: get_equipment("EQ-104")
    par evidence gathering
        G->>TL: search_documents(query, model filter)
        G->>TL: get_telemetry_window(EQ-104, 24h)
        G->>TL: search_incident_history(model, symptom)
    end
    TL->>DB: parameterized queries / hybrid search
    G->>L: diagnostic analysis over evidence IDs
    G->>G: evidence validation + confidence rubric (deterministic)
    G->>G: action planning → intervention proposal
    G->>DB: persist proposal (PENDING_APPROVAL), checkpoint
    G-->>FE: interrupt: approval required
    E->>API: POST /interventions/{id}/approve (Idempotency-Key)
    API->>G: resume thread with decision
    G->>TL: execute via FieldGateway (idempotent)
    G-->>FE: final report with citations
```

## 6. Agent workflow (LangGraph)

See [ADR-0003](decisions/0003-langgraph-orchestration.md) for why a controlled graph rather
than a free ReAct loop.

```mermaid
flowchart TD
    S([start]) --> C[REQUEST_CLASSIFICATION]
    C -->|out of scope / policy violation| F
    C -->|incident or question| E[ENTITY_IDENTIFICATION]
    E -->|no match or ambiguous| Q[CLARIFICATION<br/>interrupt for user input]
    Q --> E
    E -->|equipment resolved| FAN{{fan-out}}
    FAN --> D[DOCUMENT_RETRIEVAL]
    FAN --> M[EQUIPMENT_DATA_RETRIEVAL]
    FAN --> H[INCIDENT_HISTORY_RETRIEVAL]
    D --> A[DIAGNOSTIC_ANALYSIS]
    M --> A
    H --> A
    A -->|requests extra read-only tool<br/>max 3 rounds| A
    A --> V[EVIDENCE_VALIDATION]
    V -->|insufficient evidence| F
    V -->|validated| P[ACTION_PLANNING]
    P -->|no action / read-only advice| F
    P -->|sensitive action| HA[HUMAN_APPROVAL<br/>interrupt]
    HA -->|rejected or expired| F
    HA -->|approved| X[ACTION_EXECUTION]
    X -->|tool error: recorded,<br/>state preserved| F
    X --> F[FINAL_REPORT]
    F --> Z([end])
```

### Stage contracts

| Stage | Kind | Input → output | Failure behavior |
|---|---|---|---|
| REQUEST_CLASSIFICATION | LLM (fast model), structured output | text → `{intent, incident_type?, urgency, in_scope}` | Unparseable → treat as `unknown`, ask clarification |
| ENTITY_IDENTIFICATION | Deterministic regex + DB lookup, LLM only for fuzzy mentions | text → `EquipmentRef` or candidates | 0 or >1 candidates → CLARIFICATION |
| DOCUMENT_RETRIEVAL | Deterministic (hybrid search + rerank), filtered by equipment model and user permissions | → `EvidenceItem[]` (DOC) | No result → explicit "no documentation found" evidence gap |
| EQUIPMENT_DATA_RETRIEVAL | Deterministic SQL via tools | → equipment snapshot + telemetry window (EQ, TEL) | Tool error → recorded in `state.errors`, flow continues |
| INCIDENT_HISTORY_RETRIEVAL | Deterministic SQL + optional semantic match on descriptions | → similar incidents (INC) | Same as above |
| DIAGNOSTIC_ANALYSIS | LLM (main model) with bounded read-only tool use | evidence → hypotheses, each citing evidence IDs | Malformed output → one repair retry, then INSUFFICIENT |
| EVIDENCE_VALIDATION | **Deterministic** | hypotheses → validated hypotheses + confidence level | Unknown evidence IDs are stripped; claims without evidence become "interpretation" |
| ACTION_PLANNING | LLM proposes from a **closed action catalog** | → `ActionProposal[]` | Action not in catalog → discarded and logged |
| HUMAN_APPROVAL | `interrupt()`; approval record in DB is the source of truth | proposal → decision | Rejection / expiry → no execution |
| ACTION_EXECUTION | Deterministic, idempotent, via `FieldGateway` | approved proposal → execution result | Failure recorded, never retried silently |
| FINAL_REPORT | LLM formatting over validated state + deterministic sections | → `DiagnosticReport` | Fallback to a template-rendered report |

The three retrieval stages run **in parallel** (LangGraph fan-out/fan-in): they are
independent, and this cuts latency roughly to the slowest of the three.

### Agent state (Pydantic, abridged)

```python
class AgentState(BaseModel):
    run_id: UUID
    user: UserContext                      # id, role — used by every tool permission check
    request: str
    classification: Classification | None
    equipment: EquipmentRef | None
    equipment_candidates: list[EquipmentRef]
    evidence: list[EvidenceItem]           # DOC / EQ / TEL / INC, each with a stable evidence_id
    hypotheses: list[Hypothesis]           # each cites evidence_ids
    confidence: ConfidenceAssessment | None
    proposals: list[ActionProposal]
    approval: ApprovalDecision | None
    execution: ExecutionResult | None
    errors: list[StepError]                # tool failures are data, not exceptions that kill the run
    report: DiagnosticReport | None
```

### Implementation notes (Phase 3)

- **Code**: `fieldops.ai.agent` (state, nodes, graph, prompts, confidence, telemetry
  detectors, fake policy), `fieldops.ai.tools` (registry, catalog, simulated gateway),
  `fieldops.ai.providers` (adapters, fake), `fieldops.modules.agent` (run manager, API).
- **Analysis requests tools** through a typed `tool_requests` list (see ADR-0004); rounds
  are bounded by `AGENT_MAX_ANALYSIS_ROUNDS` and calls by `AGENT_MAX_TOOL_CALLS`.
- **Telemetry evidence** is computed deterministically before the model sees it: over a
  7-day window, the oldest third is the baseline (hour-of-day deseasonalized when it spans
  ≥ 2 days); a level shift needs a z-test on the median of the last 24 readings or 6
  readings beyond 4σ, plus ≥ 5% relative change; step vs ramp is a least-squares model
  comparison; spikes need ≥ 2 readings beyond max(8σ, 25% of level). Measured on synthetic
  seeds 1–10: 82 of 94 injected signatures detected (87%), 4 false signals on 514 healthy
  devices (0.8%). Weak drifts on noisy sensors are the main misses.
- **Confidence criteria** (validation node): C1 equipment identified (rule); C2 signals the
  hypothesis claims appear in cited TEL evidence (rule); C3 a cited document applies to the
  equipment model (rule); C4 a cited incident is resolved, on the same model, with a root
  cause (rule; "same cause" stays a model judgment); C5 no contradicting evidence cited
  (model). HIGH = C1∧C2∧(C3∨C4)∧C5; MEDIUM = C1∧(C2∨C3∨C4)∧C5; LOW = supported but
  contradicted; INSUFFICIENT otherwise. Unknown evidence IDs are stripped and recorded.
- **Proposals**: risk level comes from the action policy table, never from the model; a
  proposal citing no known evidence is discarded; one proposal is submitted, and only when
  the run has an incident (given, or the equipment's latest open incident).
- **Checkpoints**: `AsyncPostgresSaver` tables are created by `alembic upgrade` (LangGraph's
  `setup()` uses `CREATE INDEX CONCURRENTLY`, which must not run inside a request) and are
  excluded from Alembic autogenerate. The serializer allowlists the state's own types.
- **Run lifecycle**: `RUNNING → WAITING_INPUT | WAITING_APPROVAL → RUNNING → COMPLETED |
  FAILED`. Runs execute as background tasks; each node is persisted as an `agent_steps`
  row; approve/reject resume the waiting run, and the approval node re-reads the
  intervention record (the source of truth). Execution is idempotent (row lock, `EXECUTING`
  committed before the gateway call, gateway deduplicates by idempotency key).
- **Known limitation**: a run left `RUNNING` by a process restart is not re-driven.
  Waiting runs survive restarts (their state is checkpointed).

### Diagnostic report schema

`incident_summary`, `equipment`, `evidence[]` (retrieved facts), `documentation_refs[]`
(citations: document, version, page, section, chunk), `historical_incidents[]`,
`probable_causes[]` (each: description, supporting evidence IDs, contradicting evidence
IDs, confidence level, criteria met), `recommended_actions[]`, `missing_information[]`,
`proposed_intervention`, and an explicit three-way separation:
**retrieved evidence / model interpretation / unsupported or missing**.

### Confidence model

See [ADR-0006](decisions/0006-evidence-based-confidence.md). The LLM never outputs a
percentage. Each hypothesis is scored against explicit criteria:

| Criterion | Source | Determined by |
|---|---|---|
| C1 Equipment unambiguously identified | DB | code |
| C2 Observed data consistent with the cause (e.g. `last_seen_at` gap, battery voltage trend) | telemetry | code where a rule exists, else model judgment (flagged as such) |
| C3 Documentation describes this failure mode for this equipment model | RAG | chunk metadata + citation check |
| C4 Historical incident with the same confirmed root cause on the same model | DB | code |
| C5 No contradicting evidence | all | model proposes, code checks cited IDs |

Levels: **HIGH** = C1 ∧ C2 ∧ (C3 ∨ C4) ∧ C5 · **MEDIUM** = C1 ∧ (C2 ∨ C3 ∨ C4) ∧ C5 ·
**LOW** = C1 and some support but contradictions exist · **INSUFFICIENT** otherwise.

This is *model-side uncertainty*. *Measured performance* (e.g. how often HIGH-confidence
diagnoses were correct in the benchmark) comes from the evaluation suite and is displayed
separately, only once measured.

## 7. RAG architecture

See [ADR-0007](decisions/0007-hybrid-retrieval.md).

```mermaid
flowchart LR
    U[Upload] --> VAL[Validate<br/>type by magic bytes, size, checksum]
    VAL --> EX[Extract<br/>pypdf / python-docx / text]
    EX --> N[Normalize<br/>unicode, whitespace, headings]
    N --> CH[Chunk<br/>structure-aware, ~500 tokens, overlap]
    CH --> EM[Embed<br/>local or API]
    EM --> ST[(document_chunks<br/>vector + tsvector + metadata)]

    Q[Query] --> F[Permission + metadata filter]
    F --> DS[Dense: pgvector cosine]
    F --> KS[Keyword: Postgres FTS]
    DS --> RRF[Reciprocal Rank Fusion]
    KS --> RRF
    RRF --> RR[Cross-encoder rerank]
    RR --> CIT[Evidence items + citations]
```

- **Versioning**: `documents` is the logical document; `document_versions` holds each
  uploaded revision. Only the *active* version is retrieved by default; older versions
  remain citable for audit.
- **Permission filtering happens inside the SQL query** (classification ≤ user clearance),
  never after retrieval, so restricted text never reaches the prompt.
- **Untrusted content**: retrieved text is wrapped in delimited, labeled blocks; the
  system prompt states it is data; chunks are scanned at ingestion for injection patterns
  and flagged. See [security.md](security.md).
- **Ingestion runs as a background task** in the API process (FastAPI `BackgroundTasks`
  for Phase 2). A real queue is listed as a known limitation, not built speculatively.

## 8. MCP integration

The MCP server (official Python SDK) exposes a **curated subset** of the tool registry:

| MCP tool | Kind | Permission |
|---|---|---|
| `search_documentation` | read | `documents:read` (filtered by clearance) |
| `get_equipment` | read | `equipment:read` |
| `search_incident_history` | read | `incidents:read` |
| `get_intervention` | read | `interventions:read` |
| `prepare_intervention_request` | write (draft only) | `interventions:propose` — creates a `PENDING_APPROVAL` record, **cannot approve or execute** |

Identity: each MCP client authenticates with a per-user API token (hashed in DB) that maps
to an application user and role; every call goes through the same permission checks and
audit log as the REST API. Approval is deliberately **not** exposed over MCP.

### Implementation notes (Phase 4)

See [ADR-0011](decisions/0011-mcp-server.md) for the choices below.

- **Code**: `fieldops.mcp_server` — `server.py` (tools, identity, HTTP auth middleware) and
  `__main__.py` (entry point): `python -m fieldops.mcp_server stdio` (token from
  `FIELDOPS_API_TOKEN`) or `python -m fieldops.mcp_server http --port 8001` (endpoint `/mcp`,
  `Authorization: Bearer` on every request).
- **Shared registry, restricted copy**: the MCP server builds its own `ToolRegistry` from the
  shared specs listed in `MCP_TOOLS` (renamed for MCP). A tool not in that list does not exist
  for MCP clients — calling `execute_intervention` returns "Unknown tool" and is audited.
  The field gateway handed to MCP calls refuses any execution as a second barrier.
- **Identity per call**: the token is resolved to its owner on every call, so revocation,
  deactivation and role changes apply to a running session. `tools/list` only shows tools
  the owner's role permits. HTTP requests without a valid token get `401` before reaching
  MCP; on stdio a bad token stops the process at startup.
- **Audit**: actor `MCP`, action `mcp.tool.<name>`, resource `api_token/<id>`; failed
  authentications are recorded as `mcp.auth_failed` (no token material).
- **Transport**: Streamable HTTP is stateless with JSON responses (no server-side session
  to pin to a replica). Bound to localhost, the SDK's DNS-rebinding protection is on.
- **Rate limit**: `MCP_CALLS_PER_MINUTE` per user (default 60), in-process.
- **Outputs**: structured JSON (and the same JSON as text) with evidence-style `results`
  (`kind`, `title`, `content`, `source` with the citation). Document and incident text is
  untrusted data for the client's model; flagged chunks are excluded, as for the agent.

## 9. Infrastructure

- **Local / demo**: Docker Compose, with services `db` (pgvector/pgvector:0.8.7-pg18),
  `migrate` (one-shot), `seed` (`demo` profile), `backend` and `frontend`; see
  [deployment](deployment.md). Langfuse is not in the compose stack. Use Langfuse Cloud
  or any OTLP endpoint ([ADR-0008](decisions/0008-observability.md)): a self-hosted
  Langfuse v3 brings ClickHouse, Redis and object storage, which is heavier than the
  application itself.
- **CI**: GitHub Actions (`.github/workflows/ci.yml`), five jobs:
  - `backend`: Ruff, MyPy, import-linter, pip-audit, Pytest against a PostgreSQL service
    container;
  - `frontend`: typecheck, ESLint, Prettier, Vitest, build, `npm audit`;
  - `e2e`: Playwright;
  - `secrets`: gitleaks over the full history;
  - `images`: Compose validation, image build, Trivy scan, stack health check.

  Actions are pinned to commit SHAs. Dependabot proposes the updates.
- **Configuration**: environment variables only, validated at startup by
  `pydantic-settings`; the app refuses to start with insecure defaults outside `development`.
- **No cloud deployment is claimed.** [deployment.md](deployment.md) lists what a
  production deployment requires and reports the local load test, keeping what was done
  separate from what was not.
