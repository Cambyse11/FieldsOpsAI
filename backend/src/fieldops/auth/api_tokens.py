"""Personal API tokens for programmatic clients (MCP, scripts).

A token is random (`fo_pat_` + 256 bits), shown once at creation and stored as a SHA-256
hash. It acts as its owner: same role, same clearance, re-read from the database on every
use, so a role change or deactivation applies immediately. Tokens expire (≤ 365 days) and
can be revoked by their owner.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from fieldops.core.errors import AuthenticationError, ConflictError, NotFoundError
from fieldops.core.security import generate_opaque_token, hash_opaque_token
from fieldops.modules.audit.service import record_audit
from fieldops.modules.users.models import ApiToken, User

API_TOKEN_PREFIX = "fo_pat"  # noqa: S105 (a public prefix, not a secret)
MAX_ACTIVE_TOKENS = 10
LAST_USED_RESOLUTION = timedelta(minutes=1)  # bounds writes caused by token use
_INVALID = "Invalid, expired or revoked API token."


def is_api_token(value: str) -> bool:
    return value.startswith(API_TOKEN_PREFIX + "_")


@dataclass(frozen=True, slots=True)
class IssuedToken:
    token: ApiToken
    secret: str  # returned to the client once, never stored


def _active(now: datetime) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    return (
        ApiToken.revoked_at.is_(None),
        or_(ApiToken.expires_at.is_(None), ApiToken.expires_at > now),
    )


async def issue(
    session: AsyncSession, user: User, name: str, ttl: timedelta, *, now: datetime | None = None
) -> IssuedToken:
    now = now or datetime.now(UTC)
    active = await session.scalar(
        select(func.count()).select_from(ApiToken).where(ApiToken.user_id == user.id, *_active(now))
    )
    if (active or 0) >= MAX_ACTIVE_TOKENS:
        raise ConflictError(
            f"At most {MAX_ACTIVE_TOKENS} active API tokens per user; revoke one first."
        )
    secret = generate_opaque_token(API_TOKEN_PREFIX)
    token = ApiToken(
        user_id=user.id,
        name=name,
        token_hash=hash_opaque_token(secret),
        created_at=now,
        expires_at=now + ttl,
    )
    session.add(token)
    await session.flush()
    record_audit(
        session,
        action="api_token.created",
        actor_user_id=user.id,
        resource_type="api_token",
        resource_id=str(token.id),
        details={"name": name, "expires_at": (now + ttl).isoformat()},
    )
    await session.commit()
    await session.refresh(token)
    return IssuedToken(token, secret)


async def list_tokens(session: AsyncSession, user: User) -> list[ApiToken]:
    rows = await session.scalars(
        select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at.desc())
    )
    return list(rows)


async def revoke(session: AsyncSession, user: User, token_id: uuid.UUID) -> None:
    """Idempotent. Another user's token is reported as not found."""
    token = await session.get(ApiToken, token_id)
    if token is None or token.user_id != user.id:
        raise NotFoundError("API token not found.")
    if token.revoked_at is None:
        token.revoked_at = datetime.now(UTC)
        record_audit(
            session,
            action="api_token.revoked",
            actor_user_id=user.id,
            resource_type="api_token",
            resource_id=str(token.id),
        )
        await session.commit()


async def authenticate(
    session: AsyncSession, secret: str, *, now: datetime | None = None
) -> tuple[User, ApiToken]:
    """Resolve a presented token to its active owner, or raise AuthenticationError."""
    now = now or datetime.now(UTC)
    if not is_api_token(secret):
        raise AuthenticationError(_INVALID)
    token = await session.scalar(
        select(ApiToken).where(ApiToken.token_hash == hash_opaque_token(secret))
    )
    if token is None or token.revoked_at is not None:
        raise AuthenticationError(_INVALID)
    if token.expires_at is not None and token.expires_at <= now:
        raise AuthenticationError(_INVALID)
    user = await session.get(User, token.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError(_INVALID)
    if token.last_used_at is None or now - token.last_used_at >= LAST_USED_RESOLUTION:
        token.last_used_at = now
        await session.commit()
    return user, token
