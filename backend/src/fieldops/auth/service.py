"""Login, refresh-token rotation (with reuse detection) and logout."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fieldops.core.config import Settings
from fieldops.core.errors import AuthenticationError
from fieldops.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    verify_password,
)
from fieldops.modules.audit.service import record_audit
from fieldops.modules.users.models import RefreshToken, User

_REFRESH_PREFIX = "fo_rt"
_INVALID_CREDENTIALS = "Invalid email or password."  # same message for every failure cause


@dataclass(frozen=True, slots=True)
class IssuedSession:
    user: User
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime


async def _issue(
    session: AsyncSession, user: User, family_id: uuid.UUID, settings: Settings
) -> IssuedSession:
    now = datetime.now(UTC)
    access_token, claims = create_access_token(user.id, settings, now=now)
    refresh_token = generate_opaque_token(_REFRESH_PREFIX)
    refresh_expires = now + timedelta(days=settings.refresh_token_ttl_days)
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_opaque_token(refresh_token),
            family_id=family_id,
            issued_at=now,
            expires_at=refresh_expires,
        )
    )
    return IssuedSession(user, access_token, claims.expires_at, refresh_token, refresh_expires)


async def login(
    session: AsyncSession, email: str, password: str, settings: Settings
) -> IssuedSession:
    user = await session.scalar(select(User).where(User.email == email))
    check = verify_password(password, user.password_hash if user else None)
    if user is None or not check.valid or not user.is_active:
        record_audit(
            session,
            action="auth.login_failed",
            actor_user_id=user.id if user else None,
            details={"reason": "inactive" if user and check.valid else "bad_credentials"},
        )
        await session.commit()
        raise AuthenticationError(_INVALID_CREDENTIALS)

    if check.updated_hash is not None:  # hashing parameters changed: upgrade transparently
        user.password_hash = check.updated_hash
    user.last_login_at = datetime.now(UTC)
    issued = await _issue(session, user, uuid.uuid4(), settings)
    record_audit(session, action="auth.login", actor_user_id=user.id)
    await session.commit()
    return issued


async def _revoke_family(session: AsyncSession, family_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def refresh(session: AsyncSession, refresh_token: str, settings: Settings) -> IssuedSession:
    stored = await session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_opaque_token(refresh_token))
        .with_for_update()  # two concurrent refreshes must not both succeed
    )
    now = datetime.now(UTC)
    if stored is None or stored.revoked_at is not None or stored.expires_at <= now:
        raise AuthenticationError("Invalid or expired session.")

    if stored.used_at is not None:
        # A rotated token was presented again: it was probably stolen. Kill the chain.
        await _revoke_family(session, stored.family_id)
        record_audit(
            session,
            action="auth.refresh_reuse_detected",
            actor_user_id=stored.user_id,
            details={"family_id": str(stored.family_id)},
        )
        await session.commit()
        raise AuthenticationError("Invalid or expired session.")

    user = await session.get(User, stored.user_id)
    if user is None or not user.is_active:
        await _revoke_family(session, stored.family_id)
        await session.commit()
        raise AuthenticationError("Invalid or expired session.")

    stored.used_at = now
    issued = await _issue(session, user, stored.family_id, settings)
    await session.commit()
    return issued


async def logout(session: AsyncSession, refresh_token: str | None, user_id: uuid.UUID) -> None:
    if refresh_token:
        stored = await session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_opaque_token(refresh_token))
        )
        if stored is not None and stored.user_id == user_id:
            await _revoke_family(session, stored.family_id)
    record_audit(session, action="auth.logout", actor_user_id=user_id)
    await session.commit()
