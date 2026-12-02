"""Security primitives: password hashing, access tokens, opaque refresh/API tokens.

Design notes (see docs/security.md and ADR-0009):
- Passwords: Argon2id via pwdlib, with transparent re-hashing when parameters change.
- Access tokens: short-lived signed JWTs carrying only the user id. The role is *not*
  trusted from the token; it is reloaded from the database on each request, so a role
  change or deactivation takes effect immediately.
- Refresh and API tokens: opaque random strings; only their SHA-256 digest is stored.
"""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

import jwt
from pwdlib import PasswordHash

from fieldops.core.config import Settings

_JWT_ALGORITHM: Final = "HS256"
_ACCESS_TOKEN_TYPE: Final = "access"  # noqa: S105 - token type claim, not a secret
_password_hash = PasswordHash.recommended()

# Verifying against a dummy hash when the user does not exist keeps response time similar
# for unknown users and wrong passwords (mitigates user enumeration by timing).
_DUMMY_PASSWORD_HASH: Final = _password_hash.hash(secrets.token_urlsafe(16))


class InvalidTokenError(Exception):
    """Raised for any invalid, expired or malformed token. Deliberately unspecific."""


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


@dataclass(frozen=True, slots=True)
class PasswordCheck:
    valid: bool
    updated_hash: str | None  # set when the stored hash should be upgraded


def verify_password(password: str, password_hash: str | None) -> PasswordCheck:
    """Verify a password. Pass `None` for unknown users to keep timing uniform."""
    if password_hash is None:
        _password_hash.verify(password, _DUMMY_PASSWORD_HASH)
        return PasswordCheck(valid=False, updated_hash=None)
    valid, updated = _password_hash.verify_and_update(password, password_hash)
    return PasswordCheck(valid=valid, updated_hash=updated)


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    token_id: str
    expires_at: datetime


def create_access_token(
    user_id: uuid.UUID, settings: Settings, now: datetime | None = None
) -> tuple[str, AccessTokenClaims]:
    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + timedelta(minutes=settings.access_token_ttl_minutes)
    token_id = uuid.uuid4().hex
    payload = {
        "sub": str(user_id),
        "type": _ACCESS_TOKEN_TYPE,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": issued_at,
        "nbf": issued_at,
        "exp": expires_at,
        "jti": token_id,
    }
    token = jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=_JWT_ALGORITHM)
    return token, AccessTokenClaims(user_id=user_id, token_id=token_id, expires_at=expires_at)


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[_JWT_ALGORITHM],  # never trust the token's own "alg" header
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "type", "exp", "iat", "jti", "iss", "aud"]},
        )
        if payload["type"] != _ACCESS_TOKEN_TYPE:
            raise InvalidTokenError
        return AccessTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            token_id=str(payload["jti"]),
            expires_at=datetime.fromtimestamp(payload["exp"], tz=UTC),
        )
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise InvalidTokenError from exc


def generate_opaque_token(prefix: str) -> str:
    """Random token for refresh/API use, e.g. `fo_rt_...`. Shown to the client once."""
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def hash_opaque_token(token: str) -> str:
    """SHA-256 is appropriate here: tokens are high-entropy, unlike passwords."""
    return hashlib.sha256(token.encode()).hexdigest()


def opaque_token_matches(token: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_opaque_token(token), stored_hash)
