# API Contracts

> Status: **Phase 2**. Implemented: health, auth, users (list/create/update), equipment
> (list, detail, telemetry, incidents, documents), incidents (list/create/detail/update),
> interventions (list/propose/detail/approve/reject), documents (list, upload, versions,
> archive) and hybrid search. Rows marked *(planned)* land in later phases. The
> OpenAPI schema served at `/api/docs` is the authoritative contract for what exists; this
> document records intent and conventions.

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
| POST | `/users/me/api-tokens` | `mcp:use` | *(planned, Phase 4)* Returns token once; stored hashed |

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
| POST | `/incidents/{reference}/diagnose` | *(planned, Phase 3)* `agent:run` — starts an agent run pre-filled with the incident |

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

### Conversations & agent runs *(planned, Phase 3)*
| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/conversations` | `agent:run` | |
| GET | `/conversations` | `agent:run` | Own conversations only |
| POST | `/conversations/{id}/messages` | `agent:run` | Returns SSE stream |
| GET | `/agent-runs/{id}` | owner or `observability:read` | Full state: evidence, report, steps |
| POST | `/agent-runs/{id}/input` | owner | Resume after a clarification interrupt |

SSE event types: `run.started`, `node.started`, `node.completed`, `tool.called`,
`tool.result`, `token` (final report streaming), `approval.required`,
`clarification.required`, `run.completed`, `run.failed`.

### Interventions & approvals
| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/interventions?status=` | `interventions:read` | |
| GET | `/interventions/{reference}` | `interventions:read` | Includes proposal + evidence |
| POST | `/interventions` | `interventions:propose` | Manual proposal |
| POST | `/interventions/{reference}/approve` | `interventions:approve` + risk-level rule + requester ≠ approver | `Idempotency-Key` required; resumes the agent thread (Phase 3) |
| POST | `/interventions/{reference}/reject` | `interventions:approve` | Comment required |
| GET | `/interventions/{reference}/approvals` | `interventions:read` | *(planned)* Approval history (today: embedded in the detail response) |

### Analytics, observability, evaluation, audit *(planned, Phases 5–6)*
| Method | Path | Permission |
|---|---|---|
| GET | `/analytics/overview` | `analytics:read` |
| GET | `/analytics/incident-trends?bucket=week` | `analytics:read` |
| GET | `/observability/agent-runs?status=&from=&to=` | `observability:read` |
| GET | `/observability/metrics` (tokens, cost, latency p50/p95, tool failure rate, approval rate) | `observability:read` |
| GET | `/evaluations` / `/evaluations/{id}` | `observability:read` |
| GET | `/audit-logs?actor=&action=&from=&to=` | `audit:read` |

Every analytics/observability response carries a `data_origin` field
(`seeded` | `runtime`) so the UI can label synthetic data honestly.
