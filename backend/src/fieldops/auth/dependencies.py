"""Authentication and authorization dependencies used by every protected route."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request

from fieldops.api.deps import SessionDep, SettingsDep
from fieldops.auth import api_tokens
from fieldops.auth.permissions import Permission, has_permission
from fieldops.core.errors import AuthenticationError, PermissionDeniedError
from fieldops.core.security import InvalidTokenError, decode_access_token
from fieldops.modules.audit.service import record_audit
from fieldops.modules.users.models import User

ACCESS_COOKIE = "fo_access"
REFRESH_COOKIE = "fo_refresh"


def _extract_access_token(request: Request) -> str | None:
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return request.cookies.get(ACCESS_COOKIE)


async def get_current_user(request: Request, session: SessionDep, settings: SettingsDep) -> User:
    token = _extract_access_token(request)
    if token is None:
        raise AuthenticationError("Authentication required.")
    if api_tokens.is_api_token(token):
        owner, api_token = await api_tokens.authenticate(session, token)
        request.state.api_token_id = api_token.id
        return owner
    try:
        claims = decode_access_token(token, settings)
    except InvalidTokenError:
        raise AuthenticationError("Invalid or expired session.") from None
    # Role and status come from the database, not the token: changes apply immediately.
    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Invalid or expired session.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def authenticated_with_api_token(request: Request) -> bool:
    return getattr(request.state, "api_token_id", None) is not None


def require(permission: Permission) -> Callable[..., Awaitable[User]]:
    """Dependency factory: `user: Annotated[User, Depends(require(Permission.X))]`."""

    async def dependency(user: CurrentUser, session: SessionDep) -> User:
        if not has_permission(user.role, permission):
            record_audit(
                session,
                action="authz.denied",
                actor_user_id=user.id,
                details={"permission": permission.value, "role": user.role.value},
            )
            await session.commit()
            raise PermissionDeniedError(
                "You do not have permission to perform this action.",
                extra={"permission": permission.value},
            )
        return user

    return dependency
