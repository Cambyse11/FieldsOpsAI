# Roadmap & Technical Risks

Each phase ends with a written report (implemented / tested / incomplete / limitations)
and a review before the next phase starts.

## Phases

Current status: Phases 0–6 done, Phase 7 done (pending review). Each phase ends with a
report of what was implemented, tested, left incomplete and its known limitations.

| Phase | Scope | Exit criteria |
|---|---|---|
| **0 — Foundation** | Architecture docs, ADRs, conventions, repo layout, backend skeleton, Docker foundation, CI skeleton | Docs reviewed; skeleton lints, type-checks and its tests pass; `docker compose config` valid |
| **1 — Core application** | SQLAlchemy models, Alembic migrations, auth (Argon2id, JWT cookies, refresh rotation), RBAC, audit log, equipment/incident/intervention CRUD, error model, rate limiting, deterministic synthetic data generator + seed | API tests for every permission boundary; seed reproducible (same seed ⇒ same data) |
| **2 — RAG engine** | Upload validation, parsers, chunking, embeddings, pgvector + FTS, RRF hybrid search, reranking, citations, versioning, injection flagging, synthetic technical corpus (≥20 docs) | Retrieval metrics computed against gold labels; permission-filter tests |
| **3 — Agentic AI** | Provider abstraction (3 providers + fake), LangGraph graph, tools registry, confidence rubric, approval interrupt + resume, checkpointing, idempotent execution, SSE | Deterministic graph tests with fake LLM covering every routing branch |
| **4 — MCP** | MCP server on shared tool registry, API-token identity, permission checks, audit | Integration tests via MCP client session; write tool can only create drafts |
| **5 — Frontend** | Next.js app: auth, dashboard, assistant (streaming, citations, tool indicators, approvals), incidents, equipment, knowledge base, approval center, observability | Playwright tests for login, diagnose → approve flow, RBAC-hidden actions |
| **6 — Evaluation & observability** | OTel, Langfuse, run metrics, ≥30 scenarios, RAG/agent/perf runners, benchmark report | Report generated from real runs, reproducible command |
| **7 — Production readiness** | Full compose, CI hardening (audit, secret scan, image build, import-linter), security review, load test, deployment doc | CI green; security checklist reviewed |
| **8 — Portfolio delivery** | Final README, diagrams, real screenshots, demo script, video script, presentation | Fresh clone → demo following README only |

## Main technical risks and trade-offs

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | **Fast-moving AI libraries** (LangGraph, MCP SDK, Langfuse, provider SDKs have had major versions recently) | API drift, broken examples | Read current docs per phase; pin via `uv.lock`; isolate each library behind our own interface |
| R2 | **Scope** — this is a multi-month spec for one person | Unfinished, shallow everywhere | Strict phase gates; vertical slice first (EQ-104 scenario end-to-end) before breadth |
| R3 | **LLM non-determinism** makes tests flaky | Untrustworthy CI | Fake provider for CI; real-provider evals separated and reported with variance |
| R4 | **Evaluation credibility** — synthetic data inflates scores | Over-claiming in interviews | Gold labels, honest limitation notes, human review kept separate |
| R5 | **Self-hosted Langfuse weight** (ClickHouse, Redis, object storage) | Compose becomes heavier than the app | Optional profile / Langfuse Cloud; app keeps its own run metrics ([ADR-0008](decisions/0008-observability.md)) |
| R6 | **Embedding dimension lock-in** | Model change requires re-index | Dimension in config, model name stored per chunk, re-embed script |
| R7 | **Local reranker / embedder footprint** (model downloads, CPU latency) | Slow first run, large image | ONNX models via FastEmbed (no PyTorch); cached volume; API alternative |
| R8 | **Cost of real-provider runs** | Budget | Fast model for classification, token budgets per run, cost estimate tracked per run |
| R9 | **Local environment** (see Phase 0 report) | Cannot run checks locally | Install uv + container runtime; CI as second line |
| R10 | **Next.js / TypeScript major versions very recent** (Next 16, TS 7) | Tooling incompatibilities | Verify compatibility at Phase 5; pin to the latest version pair officially supported together. *Phase 5: Next 16.4.6 + TypeScript 6.0.3 (eslint-config-next 16.5 requires TS < 6.1); ESLint 9.39 because the Next plugins do not declare ESLint 10 yet* |
