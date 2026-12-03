"""Agent HTTP API: SSE streams, PostgreSQL checkpoints, approval resume, ownership.

Runs use the default fake provider (rule-based demo policy) and the simulated gateway.
"""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from fieldops.core.config import Settings
from tests.integration.conftest import ADMIN, ENGINEER, ENGINEER_2, TECHNICIAN, login
from tests.integration.test_agent_graph import SCENARIO, _close_incident, _run


def events(body: str) -> list[tuple[str, dict[str, Any]]]:
    parsed = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in lines:
            parsed.append((lines["event"], json.loads(lines.get("data", "{}"))))
    return parsed


def names(stream: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [name for name, _ in stream]


@pytest.fixture
def incident(client: TestClient, settings: Settings) -> Iterator[str]:
    login(client, TECHNICIAN)
    response = client.post(
        "/api/v1/incidents",
        json={
            "equipment_tag": SCENARIO,
            "type": "DATA_ACQUISITION_FAILURE",
            "severity": "HIGH",
            "description": "Logger stopped sending data after the firmware update.",
        },
    )
    assert response.status_code == 201, response.text
    reference = response.json()["reference"]
    yield reference
    _run(_close_incident(settings, reference))


def test_diagnose_pauses_for_approval_then_executes(client: TestClient, incident: str) -> None:
    login(client, TECHNICIAN)
    response = client.post(f"/api/v1/incidents/{incident}/diagnose", json={})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    stream = events(response.text)
    assert names(stream)[0] == "run.started"
    assert {"node.completed", "tool.called", "tool.result"} <= set(names(stream))
    assert names(stream)[-1] == "approval.required"
    run_id = stream[0][1]["run_id"]
    reference = stream[-1][1]["intervention_reference"]

    run = client.get(f"/api/v1/agent-runs/{run_id}").json()
    assert run["status"] == "WAITING_APPROVAL"
    assert run["pending"]["intervention_reference"] == reference
    assert [s["node"] for s in run["steps"]][:2] == ["classify", "identify_entity"]
    intervention = client.get(f"/api/v1/interventions/{reference}").json()
    assert intervention["agent_run_id"] == run_id
    assert intervention["status"] == "PENDING_APPROVAL"

    # The requester cannot approve; an administrator can (HIGH risk).
    login(client, ADMIN)
    decision = client.post(
        f"/api/v1/interventions/{reference}/approve",
        json={"comment": "Rollback approved per SB-2026-014."},
        headers={"Idempotency-Key": f"approve-{reference}"},
    )
    assert decision.status_code == 200, decision.text

    resumed = events(client.get(f"/api/v1/agent-runs/{run_id}/events").text)
    assert names(resumed)[-1] == "run.completed"
    report = resumed[-1][1]["report"]
    assert report["execution"]["status"] == "EXECUTED"
    assert report["generated_by"].startswith("fake/")

    run = client.get(f"/api/v1/agent-runs/{run_id}").json()
    assert run["status"] == "COMPLETED"
    assert run["outcome"] == "DIAGNOSED"
    assert run["estimated_cost_usd"] is None  # fake provider: no invented cost
    assert run["input_tokens"] > 0
    assert client.get(f"/api/v1/interventions/{reference}").json()["status"] == "EXECUTED"


def test_conversation_clarification_round_trip(client: TestClient) -> None:
    login(client, TECHNICIAN)
    conversation = client.post("/api/v1/conversations", json={"title": "Site 1"}).json()
    paused = events(
        client.post(
            f"/api/v1/conversations/{conversation['id']}/messages",
            json={"content": "My logger stopped sending data this morning."},
        ).text
    )
    assert names(paused)[-1] == "clarification.required"
    run_id = paused[0][1]["run_id"]
    assert client.get(f"/api/v1/agent-runs/{run_id}").json()["status"] == "WAITING_INPUT"

    resumed = events(
        client.post(f"/api/v1/agent-runs/{run_id}/input", json={"answer": "EQ-104"}).text
    )
    assert names(resumed)[-1] == "run.completed"
    detail = client.get(f"/api/v1/conversations/{conversation['id']}").json()
    assert [r["id"] for r in detail["runs"]] == [run_id]
    assert detail["runs"][0]["status"] == "COMPLETED"

    # Answering twice is a conflict: the run no longer waits for input.
    again = client.post(f"/api/v1/agent-runs/{run_id}/input", json={"answer": "EQ-104"})
    assert again.status_code == 409


def test_runs_and_conversations_are_private(client: TestClient) -> None:
    login(client, TECHNICIAN)
    conversation = client.post("/api/v1/conversations", json={}).json()
    stream = events(
        client.post(
            f"/api/v1/conversations/{conversation['id']}/messages",
            json={"content": "Write me a poem about the sea."},
        ).text
    )
    run_id = stream[0][1]["run_id"]
    assert stream[-1][1]["outcome"] == "OUT_OF_SCOPE"

    login(client, ENGINEER)  # observability:read: may inspect runs, not use conversations
    assert client.get(f"/api/v1/agent-runs/{run_id}").status_code == 200
    assert client.get(f"/api/v1/conversations/{conversation['id']}").status_code == 404
    posted = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages", json={"content": "hello there"}
    )
    assert posted.status_code == 404
    answered = client.post(f"/api/v1/agent-runs/{run_id}/input", json={"answer": "EQ-104"})
    assert answered.status_code == 403  # only the requester answers clarifications


def test_agent_endpoints_require_authentication(client: TestClient) -> None:
    client.cookies.clear()
    assert client.post("/api/v1/conversations", json={}).status_code == 401
    assert client.get("/api/v1/agent-runs/00000000-0000-0000-0000-000000000000").status_code == 401


def test_diagnose_unknown_incident_is_404(client: TestClient) -> None:
    login(client, TECHNICIAN)
    assert client.post("/api/v1/incidents/INC-2026-9999/diagnose", json={}).status_code == 404


def test_run_list_is_scoped_by_visibility(client: TestClient) -> None:
    login(client, TECHNICIAN)
    conversation = client.post("/api/v1/conversations", json={}).json()
    stream = events(
        client.post(
            f"/api/v1/conversations/{conversation['id']}/messages",
            json={"content": "Write me a poem about the sea."},
        ).text
    )
    run_id = stream[0][1]["run_id"]

    own = client.get("/api/v1/agent-runs", params={"limit": 100}).json()
    assert run_id in [r["id"] for r in own["items"]]
    assert {r["user_email"] for r in own["items"]} == {TECHNICIAN}

    login(client, ENGINEER_2)  # observability:read, did not start the run
    everyone = client.get("/api/v1/agent-runs", params={"status": "COMPLETED", "limit": 100})
    item = next(r for r in everyone.json()["items"] if r["id"] == run_id)
    assert item["outcome"] == "OUT_OF_SCOPE"
    assert item["estimated_cost_usd"] is None
