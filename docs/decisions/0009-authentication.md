# 0009 — Cookie-based JWT sessions behind a same-origin proxy
- Status: Accepted
- Date: 2026-11-30

## Context
A browser SaaS frontend (Next.js) and programmatic clients (MCP, scripts) both need
authentication. No external identity provider is available for the demo.

## Decision
- Browser: short-lived JWT access token (15 min) + opaque rotating refresh token (stored
  hashed, reuse detection), both in `httpOnly; Secure; SameSite=Lax` cookies. Next.js
  rewrites `/api/*` to the backend so the browser sees a single origin.
- Programmatic: per-user API tokens (hashed, revocable, scoped to the user's role) via
  `Authorization: Bearer`.
- Passwords: Argon2id.

## Alternatives considered
- **Tokens in localStorage + Authorization header**: simple, but readable by any XSS.
- **Server-side sessions only**: simplest revocation, but needs a session store lookup per
  request; with refresh rotation in DB we get revocation where it matters.
- **External IdP (Keycloak, Auth0, Entra ID)**: the right answer for a real customer
  (SSO, MFA), but heavy for a self-contained demo. The auth module is isolated so an OIDC
  provider can replace the password flow later.

## Consequences
- + No token exposure to JavaScript; no CORS configuration needed in the browser path.
- − Must handle CSRF (SameSite + required custom header on mutations).
- − Access tokens remain valid up to 15 minutes after revocation (accepted trade-off).
