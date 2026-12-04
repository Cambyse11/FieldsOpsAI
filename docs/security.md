# Security Model

> Status: **Phases 1–7 implemented.** Each control below was implemented in the phase
> noted, before the functionality it protects was exposed. Section 10 is the Phase 7
> review: what was checked, how, and what was fixed.

## 1. Threat model (summary)

| Asset | Threat | Primary control |
|---|---|---|
| User accounts | Credential stuffing, token theft | Argon2id, login rate limit, httpOnly cookies, short-lived access tokens, refresh rotation with reuse detection |
| Restricted documents | Unauthorized retrieval, leakage via the LLM | Clearance filter **inside** the retrieval SQL; restricted text never enters a prompt for a user without clearance |
| Equipment / incident data | SQL injection, over-broad access | ORM / bound parameters only; predefined operations; RBAC on every endpoint and tool |
| Field operations | Agent executes harmful or duplicate actions | Closed action catalog, human approval, separation of duties, idempotency keys |
| Agent behavior | Prompt injection (direct or via documents) | Untrusted-content isolation, output schema validation, tool allowlists, writes impossible without approval |
| Secrets | Leakage in code, logs, traces | Env-only config, `SecretStr`, log/trace redaction, `.env` git-ignored, secret scanning in CI |
| Audit trail | Tampering, gaps | Append-only table, every sensitive operation audited in the same transaction |

## 2. Authentication (Phase 1)

- Passwords hashed with **Argon2id** (`pwdlib`); minimum length policy; constant-time
  comparison; identical error for unknown user and wrong password.
- **Access token**: JWT, 15 min, signed HS256 with a secret from env (rotatable; `kid`
  header prepared for key rotation).
- **Refresh token**: opaque random value, stored **hashed**, 7 days, rotated on every use;
  presenting an already-used token revokes the whole token family (theft detection).
- Both delivered as `httpOnly; Secure; SameSite=Lax` cookies. The frontend reaches the API
  through a same-origin proxy, so no token is ever readable by JavaScript and CORS stays
  closed. CSRF: SameSite=Lax + state-changing requests require a custom header
  (`X-Requested-With`) that cross-site forms cannot set. See
  [ADR-0009](decisions/0009-authentication.md).
- **API tokens** (for MCP / scripts): `fo_pat_` + 256 random bits, shown once, stored as
  SHA-256, acting with the owner's *current* role and clearance (re-read on every use),
  expiring (≤ 365 days, default 90), revocable by the owner, at most 10 active per user.
  Tokens can only be created from a signed-in browser session, so a leaked token cannot
  mint more. `last_used_at` is recorded (at most once per minute).

## 3. Authorization — RBAC (Phase 1)

Roles are fixed; permissions are a code-level matrix checked by a FastAPI dependency
(`require(Permission.X)`) on routes **and** by the tool layer for agent/MCP calls.

| Permission | TECHNICIAN | ENGINEER | ADMIN |
|---|:-:|:-:|:-:|
| `equipment:read`, `incidents:read`, `interventions:read` | ✅ | ✅ | ✅ |
| `incidents:create`, `incidents:update` | ✅ | ✅ | ✅ |
| `documents:read` (INTERNAL) | ✅ | ✅ | ✅ |
| `documents:read` (RESTRICTED) | — | ✅ | ✅ |
| `documents:upload`, `documents:manage` | — | ✅ | ✅ |
| `agent:run`, `interventions:propose`, `mcp:use` | ✅ | ✅ | ✅ |
| `interventions:approve` — LOW / MEDIUM risk | — | ✅ | ✅ |
| `interventions:approve` — HIGH risk | — | — | ✅ |
| `analytics:read` | ✅ | ✅ | ✅ |
| `observability:read` | — | ✅ | ✅ |
| `audit:read`, `users:manage`, `evaluations:run` | — | — | ✅ |

Additional rules:
- **Separation of duties**: the user who requested an intervention cannot approve it.
- **Ownership**: users see only their own conversations unless they hold `observability:read`.

*Trade-off:* an enum + matrix is simpler and easier to audit than a dynamic
roles/permissions schema. A customer needing custom roles would justify migrating to
table-driven permissions; that is listed as future work, not built speculatively.

## 4. Data protection

- Synthetic data only; no real company data anywhere in the repository.
- Secrets only from environment (`pydantic.SecretStr`); never logged. Traces (OTLP /
  Langfuse) carry identifiers, counts, latencies and token usage only: prompts, evidence
  and model outputs are exported only when `OTEL_CAPTURE_CONTENT=true` (truncated to 4,000
  characters), and tool spans record argument *names*, never values. There is no
  pattern-based redaction of captured content, so it must stay off with real data.
- Uploads: allowlisted types checked by **magic bytes**, not extension; size limit; SHA-256
  stored; files stored outside any web-served path; parsers run with page/size limits to
  bound decompression-bomb style inputs.
- Errors: centralized handler returns Problem Details with a `request_id`; internals are
  logged server-side only.

## 5. Prompt injection

Retrieved documents, incident descriptions, and user messages are **untrusted input**.
Defense in depth — no single layer is assumed sufficient:

1. **Structural isolation**: untrusted text is placed in clearly delimited blocks
   (`<document id=... trust="untrusted">`), and the system prompt instructs the model to
   treat it as data. This reduces but does not eliminate risk.
2. **Ingestion scanning**: chunks matching injection heuristics (instructions to ignore
   rules, role-play directives, tool-call-like syntax) are flagged in metadata, surfaced in
   the UI, and down-weighted or excluded from retrieval.
3. **Capability limitation (the real control)**: the model cannot execute writes. It can
   only emit a typed `ActionProposal` from a closed catalog; execution requires a human
   approval record created through an authenticated endpoint. A successful injection can at
   worst produce a bad *proposal* that a human sees with its evidence.
4. **Output validation**: every LLM output is parsed against a Pydantic schema; cited
   evidence IDs must exist in the run's evidence set.
5. **Implementation (Phase 3)**: every untrusted string is passed through `neutralize`
   (wrapper tags escaped) before being placed in `<evidence>`, `<request>` or `<facts>`
   blocks; the system prompts state that their content is data. Chunks flagged at ingestion
   are excluded from retrieval and never reach a prompt.
6. **Evaluation**: the eval suite contains injection scenarios (in documents and in user
   messages) and measures policy compliance — see [evaluation.md](evaluation.md).

## 6. Tool execution restrictions

- Tools are registered with: input schema, required permission, `read` / `write` flag,
  timeout, and an audit category.
- The LLM sees only **read** tools during analysis. Write capabilities exist only in the
  deterministic `ACTION_EXECUTION` node, reachable only from an approved `HUMAN_APPROVAL`.
- No tool accepts SQL, file paths, URLs, or shell input. Arguments are typed identifiers
  and bounded values (e.g. `tag: constr(pattern=r"^EQ-\d{3,5}$")`, time windows ≤ 30 days).
- Tool-call budget per run (max rounds, max calls) prevents runaway loops and cost spikes.
- Implemented in `ToolRegistry.call`, in this order: tool exists → write tools refused
  unless called by a graph node (`allow_writes`, never set for model requests) → role
  permission → Pydantic argument validation → timeout → errors reduced to the domain
  message or a generic one (no stack traces to the model) → audit entry (actor `AGENT`).
- The risk level of a proposed action comes from a fixed policy table, not from the model.

## 7. Human approval & idempotency

- Interventions follow a state machine; invalid transitions are rejected in the service layer.
- Approval endpoint requires `Idempotency-Key`; replaying the same key returns the original
  result. Execution uses the intervention's own unique `idempotency_key` when calling the
  `FieldGateway`, so a retried resume cannot create a duplicate field operation.
- Proposals expire (configurable, default 24h) — a stale diagnosis should not be executed.
- The executed action is **simulated** (`SimulatedFieldGateway`): this project does not
  integrate with real field systems, and says so in the UI.

### MCP (Phase 4)

- MCP clients get a restricted copy of the tool registry: five tools, one write
  (`prepare_intervention_request`, which only creates a `PENDING_APPROVAL` draft with the
  risk level from policy). No approval or execution tool exists for MCP, and its field
  gateway refuses execution.
- The token owner is the requester of any draft, so the separation-of-duties rule
  (requester ≠ approver) applies to MCP drafts as to any other proposal.
- Identity is resolved on every call; every call is audited with actor `MCP`.

## 8. Audit logging

Logged: logins (success/failure), role changes, document uploads/archives, agent runs,
every tool call, every proposal, approval, rejection, and execution, MCP calls, and
permission denials. Each entry has actor type (USER/AGENT/MCP/SYSTEM), actor user, action,
resource, request ID, and timestamp. Audit writes share the transaction of the action they
record.

## 9. Known limitations (to be kept honest)

- Rate limiting is in-process (single instance): `/auth/login` (20/min per IP, 5 per 5 min
  per account), agent run creation (`AGENT_RUNS_PER_MINUTE` per user, default 10) and MCP
  tool calls (`MCP_CALLS_PER_MINUTE` per user, default 60). Horizontal scaling needs a
  shared store. There is no per-user token or cost budget yet.
- MCP authorization uses static personal tokens, not the OAuth 2.1 flow the MCP
  specification describes for remote servers; tokens carry the owner's full role (no
  per-token scopes yet).
- Text returned over MCP (documents, incidents) reaches the client's own model; this
  project cannot control how that client treats it.
- CSRF protection relies on SameSite=Lax cookies plus a required `X-Requested-With` header
  on unsafe `/api` requests; it assumes the same-origin proxy described in ADR-0009.
- Users are created by an admin; there is no self-service password reset yet.
- No SSO/OIDC; no MFA. Both are standard enterprise asks and listed as future work.
- Prompt-injection defenses reduce risk; they do not make injection impossible.
- Behind the Next.js proxy the backend sees the proxy's address, so all users share the
  per-IP login limit (20/min) unless an edge proxy sets `X-Forwarded-For` and
  `FORWARDED_ALLOW_IPS` trusts the frontend ([deployment](deployment.md#4-production-checklist)).
  Repeated failed logins from one client can therefore delay everyone's sign-in for a
  minute. In local development, uvicorn trusts `X-Forwarded-For` from `127.0.0.1`, and
  the Next.js dev server passes on what the client sent: the per-IP limit can be
  bypassed there (development only).
- The frontend's Content-Security-Policy sets `frame-ancestors`, `base-uri`,
  `object-src` and `form-action`, but no `script-src`: Next.js inline scripts would need
  per-request nonces. There is no HSTS header: it belongs to the TLS-terminating proxy.

## 10. Security review (Phase 7)

How the review was done:

- Automated scans, now run in CI.
- A manual review of the configuration, the HTTP surface and the module boundaries.
- Checks against the running Docker Compose stack.

| Area | Check | Result |
|---|---|---|
| Secrets in git | gitleaks 8.30.1 over the whole history (41 commits) | 1 finding, a false positive: a deliberately forged JWT in a test. Recorded in `.gitleaksignore` with its reason. CI job `secrets` |
| Python dependencies | pip-audit 2.10.1 on the runtime lockfile export | No known vulnerability. CI step in `backend` |
| npm dependencies | `npm audit` | 0 vulnerabilities. An unused dependency (`cn`, with an open `^` range) was removed. CI step in `frontend` |
| Container images | Trivy 0.77.0, HIGH/CRITICAL with a fix | Application packages: clean. The findings came from tools bundled with the base images: pip's vendored `urllib3`/`msgpack`/`setuptools`, and npm's `tar`/`undici`/`brace-expansion`. These tools are now removed from the runtime images. Debian packages (openssl, zlib, zstd, apt): fixed by the security updates applied at build time. Not verified locally, where the proxy blocks the Debian mirrors; the CI job `images` fails if any remain |
| Architecture rules | import-linter, 6 contracts | One real violation fixed: agent nodes queried ORM models directly. They now use the equipment and incident services. CI step `lint-imports` |
| HTTP headers | `/api` responses through the proxy | They had none of the frontend's security headers, and they announced `server: uvicorn`. The backend now adds `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cross-Origin-Resource-Policy`, `Content-Security-Policy: default-src 'none'` and `Cache-Control: no-store`, and no longer sends a server header. Unit tests added |
| Client address | Per-IP login limit behind the proxy | All users shared one address. Trusting `X-Forwarded-For` everywhere would have let a client forge its address, which was verified on the stack. Kept untrusted by default; see section 9 and the deployment checklist |
| Containers | Compose runtime options | Non-root users, read-only root filesystem, `no-new-privileges`, all capabilities dropped. Backend and database ports bound to `127.0.0.1` |
| Production mode | Settings validation | Placeholder or short `JWT_SECRET` refused; `/api/docs` and the OpenAPI schema hidden; seed refused (existing tests) |
| SQL | Raw SQL in `src/` | Only constants, bound parameters, or names taken from configuration: table names from metadata, and a database name restricted to `*_eval` / `*_e2e` in dev tools. No user input reaches SQL text |
| CI supply chain | Workflow | Actions pinned to commit SHAs; read-only `GITHUB_TOKEN`; `persist-credentials: false`; Dependabot proposes updates for uv, npm, actions and images |

Not done in this review:

- A penetration test, or DAST against the running application.
- A review of the LLM providers' data-retention settings.
- A threat model update for multi-instance deployments.
