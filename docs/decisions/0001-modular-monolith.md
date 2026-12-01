# 0001 — Modular monolith
- Status: Accepted
- Date: 2026-11-30

## Context
FieldOps AI has several functional areas (auth, equipment, incidents, documents, agent,
MCP, evaluation) built by one developer, deployed as a demo, with strong consistency needs:
an approval and the audit entry that records it must commit together.

## Decision
One FastAPI deployable with internal modules that communicate only through service
interfaces, one PostgreSQL database, plus a separate Next.js frontend. The MCP server runs
from the same codebase (separate entry point) and reuses the same services and tool registry.

## Alternatives considered
- **Microservices** (e.g. separate RAG, agent, and API services): independent scaling and
  deployment, but adds network failure modes, distributed transactions for approval + audit,
  service discovery, and per-service CI — cost with no matching benefit at this scale.
- **Unstructured monolith**: fastest initially, but the agent would end up importing ORM
  models directly and permission checks would scatter.

## Consequences
- + Single transaction boundary; simple local setup; easy refactoring.
- + Module boundaries keep a future extraction possible (e.g. ingestion workers).
- − Boundaries are enforced by convention until `import-linter` is added in CI (Phase 7).
- − Long-running ingestion shares the API process; acceptable for the demo, listed as a limitation.
