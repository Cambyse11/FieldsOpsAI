"""Run metrics endpoint: computed from recorded runs, restricted to observability:read."""

from fastapi.testclient import TestClient

from tests.integration.conftest import ADMIN, ENGINEER, TECHNICIAN, login
from tests.integration.test_agent_api import events, incident  # noqa: F401 - fixture


def test_metrics_require_observability_permission(client: TestClient) -> None:
    login(client, TECHNICIAN)
    assert client.get("/api/v1/observability/metrics").status_code == 403


def test_metrics_reflect_a_diagnosed_and_approved_run(
    client: TestClient,
    incident: str,  # noqa: F811 - fixture
) -> None:
    login(client, ENGINEER)
    before = client.get("/api/v1/observability/metrics?days=1").json()

    login(client, TECHNICIAN)
    stream = events(client.post(f"/api/v1/incidents/{incident}/diagnose", json={}).text)
    run_id = stream[0][1]["run_id"]
    reference = stream[-1][1]["intervention_reference"]
    login(client, ADMIN)
    client.post(
        f"/api/v1/interventions/{reference}/approve",
        json={"comment": "Approved for the metrics test."},
        headers={"Idempotency-Key": f"metrics-{reference}"},
    )
    assert events(client.get(f"/api/v1/agent-runs/{run_id}/events").text)[-1][0] == "run.completed"
    run = client.get(f"/api/v1/agent-runs/{run_id}").json()
    assert run["status"] == "COMPLETED"

    login(client, ENGINEER)
    response = client.get("/api/v1/observability/metrics?days=1")
    assert response.status_code == 200
    after = response.json()
    assert after["data_origin"] == "runtime"
    assert after["runs"] == before["runs"] + 1
    assert after["by_status"]["COMPLETED"] == before["by_status"].get("COMPLETED", 0) + 1
    assert after["input_tokens"] > before["input_tokens"]
    assert after["estimated_cost_usd"] is None  # fake provider: never priced
    assert after["run_active_time"]["count"] == before["run_active_time"]["count"] + 1
    assert after["run_active_time"]["p95_ms"] > 0
    assert after["model_call_latency"]["count"] > before["model_call_latency"]["count"]
    assert after["tool_calls"] > before["tool_calls"]
    assert any(t["tool"] == "get_equipment" for t in after["tools"])
    assert after["approvals"]["approved"] == before["approvals"]["approved"] + 1
    assert after["approvals"]["executed"] == before["approvals"]["executed"] + 1
    assert after["approvals"]["approval_rate"] is not None


def test_metrics_window_is_validated(client: TestClient) -> None:
    login(client, ENGINEER)
    assert client.get("/api/v1/observability/metrics?days=0").status_code == 422
