from fastapi.testclient import TestClient

from tests.integration.conftest import ADMIN, TECHNICIAN, TEST_PASSWORD, login

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"


def test_login_sets_http_only_cookies_and_returns_permissions(client: TestClient) -> None:
    response = client.post(LOGIN, json={"email": TECHNICIAN.upper(), "password": TEST_PASSWORD})

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["role"] == "TECHNICIAN"
    assert "interventions:approve" not in body["permissions"]
    cookies = response.headers.get_list("set-cookie")
    assert any(c.startswith("fo_access=") and "HttpOnly" in c for c in cookies)
    assert any(c.startswith("fo_refresh=") and "Path=/api/v1/auth" in c for c in cookies)
    assert "fo_rt_" not in response.text  # tokens never in the body


def test_wrong_password_and_unknown_user_get_the_same_answer(client: TestClient) -> None:
    wrong = client.post(LOGIN, json={"email": TECHNICIAN, "password": "not-the-password"})
    unknown = client.post(LOGIN, json={"email": "nobody@fieldops.example", "password": "x" * 12})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]


def test_login_is_rate_limited_per_account(client: TestClient) -> None:
    statuses = [
        client.post(LOGIN, json={"email": ADMIN, "password": "wrong-password"}).status_code
        for _ in range(6)
    ]

    assert statuses[:5] == [401] * 5
    assert statuses[5] == 429


def test_me_requires_authentication(client: TestClient) -> None:
    response = client.get(ME)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_tampered_access_cookie_is_rejected(client: TestClient) -> None:
    client.cookies.set("fo_access", "eyJhbGciOiJIUzI1NiJ9.e30.forged", path="/api")

    assert client.get(ME).status_code == 401


def test_bearer_access_token_is_accepted(client: TestClient) -> None:
    login(client, TECHNICIAN)
    token = client.cookies.get("fo_access")
    client.cookies.clear()

    response = client.get(ME, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200


def test_refresh_rotates_the_refresh_token(client: TestClient) -> None:
    login(client, TECHNICIAN)
    first = client.cookies.get("fo_refresh")

    response = client.post(REFRESH)

    assert response.status_code == 200
    assert client.cookies.get("fo_refresh") != first


def test_reusing_a_rotated_refresh_token_revokes_the_session(client: TestClient) -> None:
    login(client, TECHNICIAN)
    stolen = client.cookies.get("fo_refresh")
    assert client.post(REFRESH).status_code == 200
    legitimate = client.cookies.get("fo_refresh")
    assert stolen is not None and legitimate is not None

    client.cookies.clear()  # send only the replayed token
    client.cookies.set("fo_refresh", stolen, path="/api/v1/auth")
    assert client.post(REFRESH).status_code == 401  # reuse detected

    client.cookies.clear()
    client.cookies.set("fo_refresh", legitimate, path="/api/v1/auth")
    assert client.post(REFRESH).status_code == 401  # whole family revoked


def test_logout_revokes_refresh_token(client: TestClient) -> None:
    login(client, TECHNICIAN)
    refresh_token = client.cookies.get("fo_refresh")
    assert refresh_token is not None

    assert client.post(LOGOUT).status_code == 204

    client.cookies.clear()
    client.cookies.set("fo_refresh", refresh_token, path="/api/v1/auth")
    assert client.post(REFRESH).status_code == 401


def test_state_changing_request_without_csrf_header_is_refused(client: TestClient) -> None:
    login(client, TECHNICIAN)

    response = client.post(LOGOUT, headers={"X-Requested-With": ""})

    assert response.status_code == 403
    assert response.json()["title"] == "Missing anti-CSRF header"


def test_readiness_reports_database_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
