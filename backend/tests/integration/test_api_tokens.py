"""Personal API tokens: issuance, bearer authentication, revocation, expiry, limits."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from fieldops.auth.api_tokens import MAX_ACTIVE_TOKENS
from fieldops.core.config import Settings
from fieldops.core.db import Database
from fieldops.core.event_loop import run
from fieldops.core.security import hash_opaque_token
from fieldops.modules.audit.models import AuditLog
from fieldops.modules.users.models import ApiToken
from tests.integration.conftest import ADMIN, ENGINEER, TECHNICIAN, login

TOKENS = "/api/v1/users/me/api-tokens"


def _create(client: TestClient, name: str = "laptop", **extra: object) -> dict[str, object]:
    response = client.post(TOKENS, json={"name": name, **extra})
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def _me(client: TestClient, token: str) -> int:
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code


async def _db_token(settings: Settings, token_id: str) -> ApiToken | None:
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            return await session.get(ApiToken, token_id)
    finally:
        await db.dispose()


def test_token_is_shown_once_and_stored_hashed(client: TestClient, settings: Settings) -> None:
    login(client, TECHNICIAN)
    issued = _create(client, expires_in_days=30)
    secret = str(issued["token"])
    assert secret.startswith("fo_pat_")
    listed = client.get(TOKENS).json()
    assert issued["id"] in [t["id"] for t in listed]
    assert all("token" not in t for t in listed)

    stored = run(_db_token(settings, str(issued["id"])))
    assert stored is not None
    assert stored.token_hash == hash_opaque_token(secret) != secret
    assert stored.expires_at is not None
    assert timedelta(days=29) < stored.expires_at - stored.created_at <= timedelta(days=30)


def test_bearer_token_authenticates_as_its_owner(client: TestClient) -> None:
    login(client, ENGINEER)
    secret = str(_create(client)["token"])
    client.cookies.clear()
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {secret}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == ENGINEER
    # Role checks apply as for a session: an engineer cannot manage users.
    users = client.get("/api/v1/users", headers={"Authorization": f"Bearer {secret}"})
    assert users.status_code == 403


def test_a_token_cannot_mint_tokens(client: TestClient) -> None:
    login(client, TECHNICIAN)
    secret = str(_create(client)["token"])
    client.cookies.clear()
    response = client.post(
        TOKENS, json={"name": "escalation"}, headers={"Authorization": f"Bearer {secret}"}
    )
    assert response.status_code == 403


def test_revoked_and_unknown_tokens_are_rejected(client: TestClient) -> None:
    login(client, TECHNICIAN)
    issued = _create(client)
    secret = str(issued["token"])
    assert client.delete(f"{TOKENS}/{issued['id']}").status_code == 204
    assert client.delete(f"{TOKENS}/{issued['id']}").status_code == 204  # idempotent
    client.cookies.clear()
    assert _me(client, secret) == 401
    assert _me(client, "fo_pat_" + "x" * 43) == 401


def test_expired_token_is_rejected(client: TestClient, settings: Settings) -> None:
    login(client, TECHNICIAN)
    issued = _create(client)

    async def expire() -> None:
        db = Database(settings)
        async with db.session_factory() as session:
            await session.execute(
                update(ApiToken)
                .where(ApiToken.id == issued["id"])
                .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
            await session.commit()
        await db.dispose()

    run(expire())
    client.cookies.clear()
    assert _me(client, str(issued["token"])) == 401


def test_users_only_see_and_revoke_their_own_tokens(client: TestClient) -> None:
    login(client, TECHNICIAN)
    issued = _create(client)
    login(client, ADMIN)
    assert issued["id"] not in [t["id"] for t in client.get(TOKENS).json()]
    assert client.delete(f"{TOKENS}/{issued['id']}").status_code == 404


def test_active_token_limit_and_audit(client: TestClient, settings: Settings) -> None:
    login(client, ADMIN)
    email = f"token-limit-{datetime.now(UTC):%H%M%S%f}@fieldops.example"
    created = client.post(
        "/api/v1/users",
        json={
            "email": email,
            "full_name": "Token Limit",
            "role": "TECHNICIAN",
            "password": "a-long-test-password",
        },
    )
    assert created.status_code == 201, created.text
    login(client, email, "a-long-test-password")
    ids = [_create(client, f"t{i}")["id"] for i in range(MAX_ACTIVE_TOKENS)]
    assert client.post(TOKENS, json={"name": "one too many"}).status_code == 409
    client.delete(f"{TOKENS}/{ids[0]}")
    _create(client, "after revoke")

    async def actions() -> list[str]:
        db = Database(settings)
        async with db.session_factory() as session:
            rows = await session.scalars(
                select(AuditLog.action).where(AuditLog.resource_id == str(ids[0]))
            )
            result = list(rows)
        await db.dispose()
        return result

    assert sorted(run(actions())) == ["api_token.created", "api_token.revoked"]
