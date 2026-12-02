from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from fieldops.core.errors import NotFoundError, PermissionDeniedError, register_error_handling


class Credentials(BaseModel):
    email: str
    password: str


def _app() -> FastAPI:
    app = FastAPI()
    register_error_handling(app)

    @app.get("/missing")
    async def missing() -> None:
        raise NotFoundError("Equipment EQ-999 does not exist.")

    @app.get("/forbidden")
    async def forbidden() -> None:
        raise PermissionDeniedError("Missing permission.", extra={"permission": "users:manage"})

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("database password=hunter2 leaked in message")

    @app.post("/login")
    async def login(credentials: Credentials) -> None:
        return None

    return app


client = TestClient(_app())


def test_domain_error_is_problem_details_with_request_id() -> None:
    response = client.get("/missing")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["title"] == "Resource not found"
    assert body["detail"] == "Equipment EQ-999 does not exist."
    assert body["request_id"] == response.headers["x-request-id"]


def test_domain_error_extra_fields_are_included() -> None:
    assert client.get("/forbidden").json()["permission"] == "users:manage"


def test_unexpected_error_hides_internals_but_keeps_request_id() -> None:
    response = client.get("/boom")

    assert response.status_code == 500
    assert "hunter2" not in response.text
    assert response.json()["request_id"] == response.headers["x-request-id"]


def test_validation_error_does_not_echo_submitted_values() -> None:
    response = client.post("/login", json={"email": "a@b.c", "password": 12345678})

    assert response.status_code == 422
    assert "12345678" not in response.text
    assert response.json()["errors"][0]["loc"] == ["body", "password"]


def test_safe_incoming_request_id_is_reused() -> None:
    response = client.get("/missing", headers={"X-Request-ID": "trace-abc-12345"})

    assert response.headers["x-request-id"] == "trace-abc-12345"


def test_unsafe_incoming_request_id_is_replaced() -> None:
    response = client.get("/missing", headers={"X-Request-ID": "bad\nvalue injected"})

    assert response.headers["x-request-id"] != "bad\nvalue injected"
    assert len(response.headers["x-request-id"]) == 32


def test_unknown_route_is_problem_details() -> None:
    response = client.get("/nope")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
