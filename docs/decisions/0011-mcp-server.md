# 0011 — MCP server: restricted registry, personal tokens, stateless HTTP
- Status: Accepted
- Date: 2026-12-03

## Context
External MCP clients (desktop assistants, IDE agents) should be able to look up equipment,
documentation and incident history, and prepare an intervention request, with the same
permissions and audit as the REST API. They must never be able to approve or execute an
intervention. The MCP Python SDK (v2.3) offers a high-level `MCPServer` that derives tool
schemas from function signatures, and a low-level `Server` with explicit handlers.

## Decision
- **Low-level `Server`** with `tools/list` and `tools/call` handlers generated from the
  shared `ToolSpec`s: each tool's input schema is its existing Pydantic model, so the agent
  and MCP validate arguments identically and nothing is declared twice.
- **A restricted copy of the registry** for MCP, built from an explicit allowlist
  (`MCP_TOOLS`). Exposure is decided by construction, not by a per-call filter: a tool not
  in the list does not exist for MCP. The only write creates a `PENDING_APPROVAL` draft.
  The field gateway given to MCP calls refuses execution (defense in depth).
- **Personal API tokens** (`fo_pat_…`, hashed, expiring, revocable) as identity, resolved to
  the owner on every call. Over HTTP, `Authorization: Bearer`; over stdio, an environment
  variable read at startup.
- **Separate entry point** (`python -m fieldops.mcp_server stdio|http`) on the same codebase
  and database, as planned in ADR-0001; **stateless Streamable HTTP** with JSON responses.

## Alternatives considered
- **High-level `MCPServer` with decorated functions**: less code per tool, but schemas would
  be re-derived from new function signatures, duplicating the Pydantic models already used by
  the agent, and permission/audit would need re-wiring around each function.
- **OAuth 2.1 authorization (the MCP specification's flow for remote servers)**: the right
  target for a multi-tenant deployment, but it needs an authorization server and client
  registration that this demo does not have. Personal tokens keep the same identity and
  RBAC model and can be replaced later behind the same `authenticate` function.
- **Mounting MCP inside the FastAPI app**: one process, but couples the API's lifespan and
  middleware (cookies, CSRF) with a transport that uses neither.
- **Stateful HTTP sessions**: needed only for server-initiated messages, which these tools
  do not use; stateless avoids session affinity across replicas.

## Consequences
- + One definition per tool, one permission matrix, one audit trail for agent and MCP.
- + Approval and execution are structurally unreachable from MCP, and tested as such.
- − A second process to run and monitor.
- − Static tokens carry the owner's full role; per-token scopes and OAuth are future work.
