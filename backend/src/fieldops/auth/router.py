from fastapi import APIRouter, Request, Response, status

from fieldops.api.deps import SessionDep, SettingsDep
from fieldops.auth import service
from fieldops.auth.dependencies import ACCESS_COOKIE, REFRESH_COOKIE, CurrentUser
from fieldops.auth.schemas import LoginRequest, SessionInfo
from fieldops.core.config import Settings
from fieldops.core.errors import AuthenticationError, RateLimitedError
from fieldops.core.rate_limit import SlidingWindowLimiter

router = APIRouter(prefix="/auth", tags=["auth"])

_ACCESS_COOKIE_PATH = "/api"
_REFRESH_COOKIE_PATH = "/api/v1/auth"  # refresh token is only ever sent to auth endpoints


def _set_session_cookies(
    response: Response, issued: service.IssuedSession, settings: Settings
) -> None:
    common = {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax"}
    response.set_cookie(
        ACCESS_COOKIE,
        issued.access_token,
        expires=issued.access_expires_at,
        path=_ACCESS_COOKIE_PATH,
        **common,  # type: ignore[arg-type]
    )
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        expires=issued.refresh_expires_at,
        path=_REFRESH_COOKIE_PATH,
        **common,  # type: ignore[arg-type]
    )


def _clear_session_cookies(response: Response, settings: Settings) -> None:
    for name, path in (
        (ACCESS_COOKIE, _ACCESS_COOKIE_PATH),
        (REFRESH_COOKIE, _REFRESH_COOKIE_PATH),
    ):
        response.delete_cookie(name, path=path, secure=settings.cookie_secure, httponly=True)


def _check_login_rate(request: Request, email: str) -> None:
    client_ip = request.client.host if request.client else "unknown"
    limiters: dict[str, SlidingWindowLimiter] = request.app.state.login_limiters
    for key, limiter in (
        (f"ip:{client_ip}", limiters["ip"]),
        (f"account:{email}", limiters["account"]),
    ):
        retry_after = limiter.hit(key)
        if retry_after is not None:
            raise RateLimitedError(
                "Too many login attempts. Try again later.",
                extra={"retry_after_seconds": round(retry_after)},
            )


@router.post("/login", response_model=SessionInfo)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> SessionInfo:
    _check_login_rate(request, payload.email)
    issued = await service.login(session, payload.email, payload.password, settings)
    _set_session_cookies(response, issued, settings)
    return SessionInfo.for_user(issued.user)


@router.post("/refresh", response_model=SessionInfo)
async def refresh(
    request: Request, response: Response, session: SessionDep, settings: SettingsDep
) -> SessionInfo:
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise AuthenticationError("Invalid or expired session.")
    issued = await service.refresh(session, token, settings)
    _set_session_cookies(response, issued, settings)
    return SessionInfo.for_user(issued.user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    user: CurrentUser,
    session: SessionDep,
    settings: SettingsDep,
) -> None:
    await service.logout(session, request.cookies.get(REFRESH_COOKIE), user.id)
    _clear_session_cookies(response, settings)


@router.get("/me", response_model=SessionInfo)
async def me(user: CurrentUser) -> SessionInfo:
    return SessionInfo.for_user(user)
