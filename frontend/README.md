# FieldOps AI — Frontend

Next.js 16 (App Router) web application for FieldOps AI: dashboard, AI assistant with
streamed progress and evidence-backed reports, incidents (report one, then "Diagnose with AI"),
equipment (telemetry charts, dependencies), knowledge base (search with citations,
upload), approval center, observability and personal API tokens.

## How it talks to the API

- The browser only calls its own origin. `next.config.ts` rewrites `/api/*` to
  `BACKEND_URL` (default `http://127.0.0.1:8000`), so the httpOnly session cookies stay
  first-party and the API needs no CORS ([ADR-0009](../docs/decisions/0009-authentication.md)).
- Every request sends `X-Requested-With` (the API's anti-CSRF check). A `401` triggers one
  shared refresh-token rotation, then a retry (`src/lib/api/client.ts`).
- Responses are validated with Zod (`src/lib/api/schemas.ts`); a shape mismatch is an
  error, not half-rendered data. Errors are RFC 9457 Problem Details.
- Agent runs stream Server-Sent Events from `POST` endpoints, so the stream is read with
  `fetch` and parsed incrementally (`src/lib/api/sse.ts`); `src/lib/agent.ts` reduces the
  events into the run state shown by `RunConsole`. A run waiting for approval polls its
  status and reloads when someone decides.

## Authorization in the UI

Pages and actions are hidden from users whose permissions (from `GET /auth/me`) do not
allow them — the Observability menu for technicians, the upload button without
`documents:upload`, approve/reject without a right to decide (the API returns
`viewer.can_decide` and the reason). This is convenience only: **every check is enforced by
the API**, and a page opened directly still gets the API's `403`. Because the session
cookies are scoped to `/api`, page access is checked client-side (no Next.js middleware).

## Commands

```bash
npm ci
npm run dev          # http://localhost:3000 (API on BACKEND_URL)
npm run typecheck
npm run lint
npm run format:check
npm test             # Vitest unit tests (SSE parser, run reducer, API client, report view)
npm run build && npm start
```

## End-to-end tests (Playwright)

The suite starts its own servers: the FastAPI backend on a throwaway database
(`fieldops_e2e`, recreated and seeded on every run, fake LLM and hash embeddings, so it is
deterministic and downloads nothing) on port 8100, and a production build of this app on
port 3100.

```bash
# once: a Chromium for Playwright
npx playwright install chromium
# the database server from `docker compose up -d db` must be running;
# the e2e database name is derived from TEST_DATABASE_URL (`_test` → `_e2e`)
E2E_USER_PASSWORD='<any 12+ character test password>' npm run e2e
```

To drive an installed browser instead, set `PW_CHANNEL=chrome` or `PW_CHANNEL=msedge`
(managed browsers can forbid automation with the `RemoteDebuggingAllowed` policy).

Specs (`e2e/`): sign-in, wrong password, redirect to the requested page and sign-out; a
technician reports an EQ-104 incident from the UI and diagnoses it, the run pauses for approval, an administrator
approves it in the approval center, and the technician's page shows the completed report
with the (simulated) execution; actions hidden by role.

## Known limitations

- ESLint 9.39 (end of upstream support) because `eslint-config-next` plugins do not yet
  declare ESLint 10.
- API types are hand-written Zod schemas, not generated from OpenAPI
  (`openapi-typescript` 7 does not support TypeScript 6).
- Dashboard counters use list totals (`limit=1`); the analytics endpoints are planned.
- Dates are shown in UTC; the UI is English only.
