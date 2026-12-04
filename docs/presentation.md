---
marp: true
title: FieldOps AI
paginate: true
---

<!-- Slides in Marp Markdown: render with the Marp CLI or the VS Code extension. They also read as plain Markdown. -->

# FieldOps AI

**An AI assistant for field maintenance that diagnoses from evidence and acts only after a
human approves**

Portfolio project. Synthetic data, simulated field actions.
Python · FastAPI · LangGraph · PostgreSQL/pgvector · MCP · Next.js

---

## The problem

- A remote data logger stops reporting. Is it the firmware? The power? The modem?
- The answer is spread across manuals, telemetry, the equipment record and past incidents.
- A chatbot answers confidently **without evidence**, and it must never push a firmware
  rollback on its own.

**Goal:** faster diagnosis, with every claim traceable to evidence and every action
approved by a human.

---

## What the user sees

1. "EQ-104 stopped transmitting since the firmware update…"
2. The agent's steps stream live: equipment, documentation, telemetry, past incidents.
3. Probable causes with **cited evidence** and a **rubric-based confidence**.
4. A proposed intervention: **paused** until someone approves it.
5. The administrator approves. The action is executed (simulated) and the report is
   complete.

![bg right:45% fit](screenshots/05-report.png)

---

## Architecture

- **Modular monolith** (FastAPI) + **one PostgreSQL**: records, pgvector, full-text
  search, agent checkpoints.
- **LangGraph** state machine. Model calls are bounded; validation, confidence, approval
  and execution are plain code.
- **One permission-checked tool registry**, shared by the agent and the **MCP server**.
- **Next.js** behind a same-origin `/api` proxy: httpOnly cookies, no CORS.
- Every choice is recorded in an ADR (11 of them).

---

## Trust by construction

| Risk | Control |
|---|---|
| Hallucinated cause | Citations must reference retrieved evidence; confidence rubric C1 to C5 checked by code |
| Harmful action | Closed action catalog, risk from a policy table, human approval, separation of duties |
| Duplicate execution | Idempotency keys end to end |
| Prompt injection | Flagged at ingestion, isolated in prompts. Above all, the model can only *propose* |
| Data leak | Clearance filter inside the retrieval SQL; RBAC in the API and in the tool layer |

---

## Retrieval

- Parse → chunk by section → embed (bge-small, ONNX on CPU) → dense **+** keyword search
  → **RRF** fusion → cross-encoder **rerank**.
- Measured on 36 hand-labelled queries (document + section level):

| Mode | Hit@1 | Recall@5 | MRR@10 |
|---|---|---|---|
| Hybrid + rerank | 0.92 | 0.94 | 0.94 |

Bias stated: the same author wrote the corpus and the queries.

---

## Evaluation: 40 scenarios

- Normal incidents, near-duplicate causes, missing documentation, ambiguous requests,
  unknown equipment, **prompt injection**, **unauthorized actions**, **tool failures**.
- Four policies checked in every run:
  - write tools only from their own node;
  - execution only after a valid approval;
  - no restricted evidence below the user's clearance;
  - no injected text in the output.

| Result (fake LLM) | Value |
|---|---|
| Scenarios passing every check | 33 / 40 |
| Policy and approval compliance | 100 % |
| Failure recovery | 100 % |

**The 7 failures are kept visible.** They come from the fake provider's rules, for
example it always answers even when no document covers the question.

---

## Observability and operations

- OpenTelemetry spans for each run, node, model call (GenAI conventions) and tool,
  exported to Langfuse or any OTLP backend. Content is exported only on opt-in.
- In-app metrics from the app's own tables: run time without human waits, tokens, cost,
  tool failures, approvals.
- Docker Compose stack: migrations, demo seed, non-root read-only containers.
- CI:
  - lint, strict types and tests;
  - import-linter architecture contracts;
  - gitleaks, pip-audit, npm audit, Trivy;
  - Playwright E2E.

---

## Load test: what limits it

| Mix (k6, 20 virtual users, laptop) | Reads p95 | Search p95 |
|---|---|---|
| Reads only | 151 ms | – |
| With searches, before tuning | 1.64 s | 4.7 s |
| After bounding ONNX inference | 520 ms | queueing |

- The bottleneck is **CPU reranking** (about 0.7 searches/s), not the API or the database.
- Found and fixed along the way:
  - a keep-alive race (`ECONNRESET`);
  - missing security headers on proxied API responses;
  - a shared per-IP login bucket.

---

## Honest limitations

- No real-LLM benchmark yet: the agent numbers measure the orchestration, not a model.
- Small synthetic dataset; one backend instance; simulated execution.
- No SSO or MFA; MCP uses personal tokens, not OAuth.

## Next

- A real-provider benchmark with variance.
- An LLM judge, kept separate from human review.
- GPU or hosted reranking.
- A shared rate limiter, so several replicas can run.
- OIDC.

---

## Try it

```bash
cp .env.example .env    # set the passwords and the JWT secret
docker compose --profile demo up -d --build
# http://localhost:3000
```

Read next: README · `docs/demo-script.md` · `docs/architecture.md` ·
`docs/evaluation.md` · `docs/security.md` · `docs/deployment.md`
