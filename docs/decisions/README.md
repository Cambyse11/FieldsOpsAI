# Architecture Decision Records

Format: Context → Decision → Alternatives considered → Consequences. An accepted ADR is
not edited; a new ADR supersedes it.

| ADR | Title | Status |
|---|---|---|
| [0001](0001-modular-monolith.md) | Modular monolith | Accepted |
| [0002](0002-postgresql-pgvector.md) | PostgreSQL + pgvector as the single datastore | Accepted |
| [0003](0003-langgraph-orchestration.md) | Controlled LangGraph workflow instead of a free agent loop | Accepted |
| [0004](0004-llm-provider-abstraction.md) | Own LLM provider interface over native SDKs | Accepted |
| [0005](0005-human-in-the-loop.md) | Human approval for every state-changing action | Accepted |
| [0006](0006-evidence-based-confidence.md) | Rubric-based confidence instead of LLM percentages | Accepted |
| [0007](0007-hybrid-retrieval.md) | Hybrid retrieval with local embeddings by default | Accepted |
| [0008](0008-observability.md) | OpenTelemetry + optional Langfuse + in-app run metrics | Accepted |
| [0009](0009-authentication.md) | Cookie-based JWT sessions behind a same-origin proxy | Accepted |
| [0010](0010-tooling-and-runtime-versions.md) | uv, Python 3.14, PostgreSQL 18, single psycopg driver | Accepted |
| [0011](0011-mcp-server.md) | MCP server: restricted registry, personal tokens, stateless HTTP | Accepted |

## Template

```markdown
# NNNN — Title
- Status: Proposed | Accepted | Superseded by NNNN
- Date: YYYY-MM-DD

## Context
## Decision
## Alternatives considered
## Consequences
```
