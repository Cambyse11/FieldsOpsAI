# 0008 — OpenTelemetry + optional Langfuse + in-app run metrics
- Status: Accepted
- Date: 2026-11-30

## Context
We must track tokens, cost, latency, tool failures, approval rate, and trace individual
agent runs. Langfuse is the requested LLM observability tool. Self-hosted Langfuse (v3+)
requires PostgreSQL, ClickHouse, Redis/Valkey and S3-compatible storage.

## Decision
- **OpenTelemetry** instrumentation in the backend (FastAPI, DB, custom spans per graph node
  and tool call) — vendor-neutral.
- **Langfuse** receives LLM traces when configured: either Langfuse Cloud (keys in env) or a
  self-hosted stack under an *optional* Docker Compose profile. The app runs normally without it.
- The application **persists its own run metrics** (`agent_runs`, `agent_steps`) — the
  in-app Observability screen reads from these, so it never depends on an external service.

## Alternatives considered
- **Langfuse mandatory in compose**: richest experience, but the default stack would be
  heavier than the application and slower to start for reviewers.
- **Only Langfuse (no in-app metrics)**: avoids duplication but makes the product's own
  dashboard dependent on a third-party service.
- **Only OTel + Grafana stack**: generic, but lacks LLM-specific views (prompts, generations, evals).

## Consequences
- + `docker compose up` stays lean; observability degrades gracefully.
- − Some duplication between Langfuse traces and app tables; acceptable as they serve
  different audiences (engineers debugging vs. operations dashboard).
- − Tracing must be fail-open and redact secrets/PII before export.
