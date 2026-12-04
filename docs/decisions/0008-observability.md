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

## Implementation notes (Phase 6)
- Spans: `agent.run` (one per execution segment, `langfuse.session.id` = run id),
  `agent.node <name>`, `gen_ai.generate` (GenAI semantic-convention attributes: system,
  model, token usage) and `agent.tool <name>`; FastAPI server spans when an exporter is set.
- Export over OTLP/HTTP to `OTEL_EXPORTER_OTLP_ENDPOINT` and/or Langfuse's OTLP endpoint
  (`/api/public/otel/v1/traces`, Basic auth from the Langfuse keys); no Langfuse SDK. With
  neither configured, no exporter runs. Export is batched with a 5 s timeout and never
  fails a request or a run.
- Redaction is by omission: content (prompts, evidence, outputs) is exported only when
  `OTEL_CAPTURE_CONTENT=true`; tool spans carry argument names, not values.
- In-app metrics: `GET /observability/metrics`, computed in SQL from `agent_runs`,
  `agent_steps` and `interventions`; `agent_runs.active_ms` excludes human waits.
- Not verified against a live Langfuse instance (no credentials in this environment); the
  export path is covered by tests with an in-memory exporter.
