# API Contracts

> Status: **Phase 4**. Implemented: health, auth, users (list/create/update), personal API
> tokens, equipment (list, detail, telemetry, incidents, documents), incidents
> (list/create/detail/update, diagnose), interventions (list/propose/detail/approve/reject),
> documents (list, upload, versions, archive), hybrid search, conversations and agent runs.
> The MCP server is a separate entry point (see [architecture §8](architecture.md)). Rows
> marked *(planned)* land in later phases. The OpenAPI schema served at `/api/docs` is the
> authoritative contract for what exists; this document records intent and conventions.

## Conventions

| Topic | Convention |
|---|---|
| Base path | `/api/v1` |
| Format | JSON; `snake_case` fields; ISO-8601 UTC timestamps |
| Auth | httpOnly session cookies (access + refresh) via same-origin proxy; `Authorization: Bearer` accepted for API tokens (MCP, scripts) |
| Errors | RFC 9457 Problem Details: `{type, title, status, detail, instance, request_id}` — never stack traces |
| Pagination | `?limit=` (default 25, max 100) `&offset=`; response `{items, total, limit, offset}` |
| Filtering | Explicit, typed query params (`?status=OPEN&severity=CRITICAL`) — no generic filter language |
| Idempotency | `Idempotency-Key` header **required** on approval/execution endpoints |
| Streaming | Server-Sent Events (`text/event-stream`) for agent runs |
| Tracing | `X-Request-ID` accepted/generated and echoed; propagated to logs and traces |
| Rate limiting | Per-user and per-IP limits; stricter on `/auth/login` and agent endpoints; `429` + `Retry-After` |

Permissions below use the names defined in [security.md](security.md).

## Endpoints

### Health
| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/health/live` | public | Process is up |
| GET | `/health/ready` | public | DB reachable; `503` otherwise |

### Auth
| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/auth/login` | public | Sets cookies; generic error message on failure |
| POST | `/auth/refresh` | refresh cookie | Rotates refresh token; reuse ⇒ revoke family |
| POST | `/auth/logout` | authenticated | Revokes refresh token family |
| GET | `/auth/me` | authenticated | Current user, role, permissions |

### Users
| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/users` | `users:manage` | |
| POST | `/users` | `users:manage` | |
| PATCH | `/users/{id}` | `users:manage` | Role change is audited |
| POST | `/users/me/api-tokens` | `mcp:use`, signed-in session only | Body `{name, expires_in_days≤365}` (default 90). Returns the `fo_pat_…` token once; stored hashed. A request authenticated by an API token gets `403`; more than 10 active tokens ⇒ `409` |
| GET | `/users/me/api-tokens` | authenticated | Own tokens (metadata only, never the secret) |
| DELETE | `/users/me/api-tokens/{id}` | authenticated | Revoke own token; `204`, idempotent; another user's token ⇒ `404` |

An API token is accepted anywhere a session is, as `Authorization: Bearer fo_pat_…`; it
acts with its owner's current role and clearance.

### Equipment
| Method | Path | Permission |
|---|---|---|
| GET | `/equipment?category=&status=&site=&q=` | `equipment:read` |
| GET | `/equipment/{tag}` | `equipment:read` |
| GET | `/equipment/{tag}/telemetry?metric=&from=&to=` | `equipment:read` |
| GET | `/equipment/{tag}/incidents` | `incidents:read` |
| GET | `/equipment/{tag}/documents` | `documents:read` (documents mentioning the model) |

### Incidents
| Method | Path | Permission |
|---|---|---|
| GET | `/incidents?status=&severity=&type=&equipment=&q=` | `incidents:read` |
| POST | `/incidents` | `incidents:create` |
| GET | `/incidents/{reference}` | `incidents:read` |
| PATCH | `/incidents/{reference}` | `incidents:update` (status transitions validated server-side) |
| POST | `/incidents/{reference}/diagnose` | `agent:run` — starts an agent run on the incident; returns an SSE stream |

### Documents / Knowledge base
| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/documents?type=&model=` | `documents:read` | Filtered by clearance; archived excluded |
| POST | `/documents` (multipart: `file`, `title`, `doc_type`, `classification`, `reference`) | `documents:upload` | `202`: validated now, ingested in the background; poll the detail until `READY`/`FAILED`. Classification cannot exceed the uploader's clearance |
| GET | `/documents/{id}` | `documents:read` | Includes every version (status, chunk and flagged-chunk counts); `404` above clearance |
| POST | `/documents/{id}/versions` (multipart: `file`) | `documents:upload` | Becomes active once ingested; identical file ⇒ `409` |
| POST | `/documents/{id}/archive` | `documents:manage` | `204`, idempotent; archived documents leave search |
| POST | `/search` | `documents:read` | Body `{query, top_k≤20, doc_types?, model_code?, mode?}`; hits carry the passage, a citation (document, version, page, section) and per-stage ranks/scores |

Uploads: `.pdf`, `.md`, `.txt`; content must match the extension (PDF magic bytes, UTF-8
text); size ≤ `MAX_UPLOAD_BYTES` (10 MB); PDFs ≤ 300 pages, not encrypted, with a text
layer (no OCR). `mode` defaults to `hybrid_rerank`; `dense`, `keyword` and `hybrid` exist
for evaluation and debugging. Searches are audited (query text truncated to 200 chars).

### Conversations & agent runs
| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/conversations` | `agent:run` | |
| GET | `/conversations` | `agent:run` | Own conversations only |
| GET | `/conversations/{id}` | `agent:run` | Own only (others ⇒ `404`); includes the conversation's runs |
| POST | `/conversations/{id}/messages` | `agent:run` | Starts a run; returns an SSE stream |
| GET | `/agent-runs?status=` | `agent:run` | Paginated, newest first: own runs, every user's with `observability:read`; adds user e-mail, tokens and estimated cost |
| GET | `/agent-runs/{id}` | owner or `observability:read` | Status, outcome, pending interrupt, report, per-node steps, tokens, estimated cost |
| GET | `/agent-runs/{id}/events` | owner or `observability:read` | SSE stream of the segment currently executing (e.g. after an approval resumed the run) |
| POST | `/agent-runs/{id}/input` | owner (others ⇒ `403`) | Answers a clarification interrupt; `409` if the run is not waiting for input |

Starting a run (`/messages`, `/diagnose`) is limited to `AGENT_RUNS_PER_MINUTE` per user
(default 10; `429` beyond). Runs execute in the background: closing the stream does not
cancel the run, and its state stays readable through `GET /agent-runs/{id}`.

SSE event types: `run.started`, `node.completed`, `tool.called`, `tool.result`,
`clarification.required`, `approval.required`, `run.completed` (carries the report),
`run.failed`. A stream ends on an interrupt or a terminal event. Not implemented:
`node.started` and token streaming of the final report (it is short and structured).

### Interventions & approvals
| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/interventions?status=` | `interventions:read` | Each item carries `viewer: {can_decide, reason}` for the caller (`missing_permission`, `risk_too_high_for_role`, `requester_cannot_approve`); also on the detail |
| GET | `/interventions/{reference}` | `interventions:read` | Includes proposal + evidence |
| POST | `/interventions` | `interventions:propose` | Manual proposal |
| POST | `/interventions/{reference}/approve` | `interventions:approve` + risk-level rule + requester ≠ approver | `Idempotency-Key` required; resumes the agent run that proposed it (follow with `GET /agent-runs/{id}/events`) |
| POST | `/interventions/{reference}/reject` | `interventions:approve` | Comment required |
| GET | `/interventions/{reference}/approvals` | `interventions:read` | *(planned)* Approval history (today: embedded in the detail response) |

### Observability *(Phase 6)*
| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/observability/metrics?days=30` | `observability:read` | `days` 1–365. Runs by status / outcome / provider, input and output tokens, estimated cost (priced runs only), run active time and model-call latency p50/p95, per-tool calls / failures / p95, approvals (proposed, approved, rejected, expired, pending, executed, approval rate). `data_origin: "runtime"` |

Agent run list and detail responses include `active_ms`: execution time of the run
excluding waits for a clarification or a human decision.

### Analytics, evaluation, audit *(planned)*
| Method | Path | Permission |
|---|---|---|
| GET | `/analytics/overview` | `analytics:read` |
| GET | `/analytics/incident-trends?bucket=week` | `analytics:read` |
| GET | `/evaluations` / `/evaluations/{id}` | `observability:read` *(today: benchmark reports are files in `evals/reports/`)* |
| GET | `/audit-logs?actor=&action=&from=&to=` | `audit:read` |

Every analytics/observability response carries a `data_origin` field
(`seeded` | `runtime`) so the UI can label synthetic data honestly.
