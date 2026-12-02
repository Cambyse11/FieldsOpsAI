import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from fieldops.core.config import Environment, Settings
from fieldops.main import create_app


def test_liveness_endpoint_returns_ok() -> None:
    client = TestClient(create_app(Settings(environment=Environment.DEVELOPMENT)))

    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_production_refuses_default_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, environment=Environment.PRODUCTION)


def test_production_refuses_short_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(
            _env_file=None,
            environment=Environment.PRODUCTION,
            jwt_secret=SecretStr("too-short"),
        )


def test_production_hides_interactive_docs() -> None:
    settings = Settings(environment=Environment.PRODUCTION, jwt_secret=SecretStr("x" * 48))
    client = TestClient(create_app(settings))

    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404
