"""Domain errors and their mapping to RFC 9457 Problem Details responses.

Rules:
- Services raise domain errors; routers never build error responses by hand.
- Clients get a stable `type`, a human `title`/`detail` and the `request_id`.
- Internals (stack traces, SQL, exception messages of unexpected errors) are logged,
  never returned.
"""

from collections.abc import Mapping
from typing import Any, ClassVar

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fieldops.core.request_context import RequestIdMiddleware, get_request_id

logger = structlog.get_logger(__name__)

PROBLEM_JSON = "application/problem+json"
_TYPE_PREFIX = "https://fieldops.example/problems/"


class DomainError(Exception):
    status_code: ClassVar[int] = 400
    slug: ClassVar[str] = "bad-request"
    title: ClassVar[str] = "Bad request"

    def __init__(self, detail: str, *, extra: Mapping[str, Any] | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.extra = dict(extra or {})


class AuthenticationError(DomainError):
    status_code = 401
    slug = "unauthenticated"
    title = "Authentication required"


class PermissionDeniedError(DomainError):
    status_code = 403
    slug = "forbidden"
    title = "Permission denied"


class NotFoundError(DomainError):
    status_code = 404
    slug = "not-found"
    title = "Resource not found"


class ConflictError(DomainError):
    status_code = 409
    slug = "conflict"
    title = "Conflict with current state"


class InvalidInputError(DomainError):
    status_code = 422
    slug = "invalid-input"
    title = "Invalid input"


class RateLimitedError(DomainError):
    status_code = 429
    slug = "rate-limited"
    title = "Too many requests"


def _problem(
    status: int, slug: str, title: str, detail: str | None, request: Request, **extra: Any
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": _TYPE_PREFIX + slug,
        "title": title,
        "status": status,
        "instance": request.url.path,
        "request_id": get_request_id(),
    }
    if detail:
        body["detail"] = detail
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON)


async def _domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, DomainError):  # handler registered for this type only
        raise exc
    if exc.status_code >= 500:
        logger.error("domain_error", error=type(exc).__name__, detail=exc.detail)
    response = _problem(exc.status_code, exc.slug, exc.title, exc.detail, request, **exc.extra)
    if isinstance(exc, AuthenticationError):
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # handler registered for this type only
        raise exc
    # Return locations and messages only: echoing the rejected input could reflect
    # secrets (e.g. a password field) back to the client or into logs.
    errors = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", "")} for e in exc.errors()]
    return _problem(
        422, "validation-error", "Request validation failed", None, request, errors=errors
    )


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # handler registered for this type only
        raise exc
    detail = exc.detail if isinstance(exc.detail, str) else None
    return _problem(exc.status_code, "http-error", detail or "HTTP error", None, request)


class UnhandledErrorMiddleware:
    """Turn unexpected exceptions into a generic 500 Problem Details response.

    Implemented as middleware placed *inside* RequestIdMiddleware (rather than an
    `Exception` handler, which Starlette runs in the outermost layer) so the response
    still carries the request ID and the log line is correlated.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            logger.exception("unhandled_error", path=scope.get("path"))
            if response_started:
                raise  # cannot send a new response mid-stream
            response = _problem(
                500,
                "internal-error",
                "Internal server error",
                "An unexpected error occurred.",
                Request(scope),
            )
            await response(scope, receive, send)


def register_error_handling(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    # Middleware added first is innermost: UnhandledError runs inside RequestId.
    app.add_middleware(UnhandledErrorMiddleware)
    app.add_middleware(RequestIdMiddleware)
