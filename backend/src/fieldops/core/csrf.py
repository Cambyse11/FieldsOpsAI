"""CSRF protection for cookie-authenticated requests.

Browsers attach cookies automatically; a cross-site HTML form cannot add custom headers,
and cross-origin `fetch` with a custom header triggers a CORS preflight that this API does
not allow. Requiring `X-Requested-With` on state-changing requests therefore blocks CSRF,
in addition to `SameSite=Lax` cookies (defense in depth, see ADR-0009).

Requests authenticated with an `Authorization: Bearer` header carry no ambient credential
and are exempt.
"""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

CSRF_HEADER = "x-requested-with"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class CsrfHeaderMiddleware:
    def __init__(self, app: ASGIApp, protected_prefix: str = "/api/") -> None:
        self.app = app
        self.protected_prefix = protected_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in _SAFE_METHODS
            and scope["path"].startswith(self.protected_prefix)
        ):
            headers = dict(scope["headers"])
            has_bearer = headers.get(b"authorization", b"").lower().startswith(b"bearer ")
            if not has_bearer and not headers.get(CSRF_HEADER.encode()):
                response = JSONResponse(
                    {
                        "type": "https://fieldops.example/problems/csrf",
                        "title": "Missing anti-CSRF header",
                        "status": 403,
                        "detail": f"State-changing requests must send the {CSRF_HEADER} header.",
                    },
                    status_code=403,
                    media_type="application/problem+json",
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
