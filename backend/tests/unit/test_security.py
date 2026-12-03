import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr

from fieldops.core.config import Settings
from fieldops.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    opaque_token_matches,
    verify_password,
)

SETTINGS = Settings(jwt_secret=SecretStr("a" * 48))


def test_password_hash_is_argon2id_and_verifies() -> None:
    hashed = hash_password("correct horse battery staple")

    assert hashed.startswith("$argon2id$")
    assert verify_password("correct horse battery staple", hashed).valid
    assert not verify_password("wrong password", hashed).valid


def test_unknown_user_verification_is_always_invalid() -> None:
    assert not verify_password("anything", None).valid


def test_access_token_round_trip() -> None:
    user_id = uuid.uuid4()
    token, claims = create_access_token(user_id, SETTINGS)

    decoded = decode_access_token(token, SETTINGS)

    assert decoded.user_id == user_id
    assert decoded.token_id == claims.token_id


def test_expired_access_token_is_rejected() -> None:
    issued = datetime.now(UTC) - timedelta(hours=1)
    token, _ = create_access_token(uuid.uuid4(), SETTINGS, now=issued)

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, SETTINGS)


def test_token_signed_with_other_secret_is_rejected() -> None:
    other = Settings(jwt_secret=SecretStr("b" * 48))
    token, _ = create_access_token(uuid.uuid4(), other)

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, SETTINGS)


def test_unsigned_alg_none_token_is_rejected() -> None:
    now = datetime.now(UTC)
    forged = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "type": "access",
            "iss": SETTINGS.jwt_issuer,
            "aud": SETTINGS.jwt_audience,
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "jti": "x",
        },
        key="",  # alg "none": empty key
        algorithm="none",
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(forged, SETTINGS)


def test_token_with_wrong_type_is_rejected() -> None:
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "type": "refresh",
            "iss": SETTINGS.jwt_issuer,
            "aud": SETTINGS.jwt_audience,
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "jti": "x",
        },
        SETTINGS.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, SETTINGS)


def test_garbage_token_is_rejected() -> None:
    with pytest.raises(InvalidTokenError):
        decode_access_token("not-a-jwt", SETTINGS)


def test_opaque_tokens_are_unique_and_stored_as_digest() -> None:
    first, second = generate_opaque_token("fo_rt"), generate_opaque_token("fo_rt")

    assert first != second
    assert first.startswith("fo_rt_")
    digest = hash_opaque_token(first)
    assert first not in digest
    assert opaque_token_matches(first, digest)
    assert not opaque_token_matches(second, digest)
