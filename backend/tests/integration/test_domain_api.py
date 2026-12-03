import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from httpx2 import Response

from tests.integration.conftest import ADMIN, ENGINEER, ENGINEER_2, TECHNICIAN, login


def _open_incident(client: TestClient, tag: str = "EQ-130") -> str:
    response = client.post(
        "/api/v1/incidents",
        json={
            "equipment_tag": tag,
            "type": "COMMUNICATION_FAILURE",
            "severity": "HIGH",
            "description": "Gateway stopped forwarding data after the storm.",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["reference"])


def _propose(client: TestClient, incident: str, action: str) -> str:
    response = client.post(
        "/api/v1/interventions",
        json={"incident_reference": incident, "action_type": action, "rationale": "Test proposal."},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["reference"])


def _decide(client: TestClient, reference: str, verb: str, key: str | None = None) -> Response:
    return client.post(
        f"/api/v1/interventions/{reference}/{verb}",
        json={"comment": "Reviewed evidence."},
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


# -- equipment -------------------------------------------------------------------------------
def test_equipment_list_is_paginated_and_filterable(client: TestClient) -> None:
    login(client, TECHNICIAN)

    response = client.get("/api/v1/equipment", params={"category": "DAQ", "limit": 5})

    body = response.json()
    assert response.status_code == 200
    assert body["total"] == 16  # 2 loggers on each of the 8 sites
    assert len(body["items"]) == 5
    assert {item["category"] for item in body["items"]} == {"DAQ"}


def test_search_input_is_treated_as_data_not_sql(client: TestClient) -> None:
    login(client, TECHNICIAN)

    response = client.get("/api/v1/equipment", params={"q": "' OR 1=1 --"})

    assert response.status_code == 200
    assert response.json()["total"] == 0


def test_eq104_detail_exposes_topology_and_offline_status(client: TestClient) -> None:
    login(client, TECHNICIAN)

    body = client.get("/api/v1/equipment/EQ-104").json()

    assert body["status"] == "OFFLINE"
    assert body["firmware_version"] == "3.2.0"
    assert body["powered_by_tag"] == "EQ-101"
    assert body["connected_via_tag"] == "EQ-102"
    assert body["downstream_tags"]
    assert body["last_seen_at"].endswith("Z")  # API speaks UTC
    last_seen = datetime.fromisoformat(body["last_seen_at"])
    assert timedelta(hours=2) < datetime.now(UTC) - last_seen < timedelta(hours=5)


def test_eq104_telemetry_shows_rising_reboot_counter(client: TestClient) -> None:
    login(client, TECHNICIAN)

    body = client.get(
        "/api/v1/equipment/EQ-104/telemetry", params={"hours": 72, "metric": "reboot_count"}
    ).json()

    values = [p["value"] for p in body["points"]]
    assert values[-1] - values[0] > 20


def test_unknown_equipment_is_404_and_malformed_tag_is_422(client: TestClient) -> None:
    login(client, TECHNICIAN)

    assert client.get("/api/v1/equipment/EQ-9999").status_code == 404
    assert client.get("/api/v1/equipment/DROP TABLE").status_code == 422


# -- incidents -------------------------------------------------------------------------------
def test_technician_can_report_an_incident(client: TestClient) -> None:
    login(client, TECHNICIAN)

    reference = _open_incident(client)

    detail = client.get(f"/api/v1/incidents/{reference}").json()
    assert detail["status"] == "OPEN"
    assert detail["reported_by"] == "Taylor Kim"
    assert detail["root_cause"] is None


def test_incident_status_transitions_are_enforced(client: TestClient) -> None:
    login(client, TECHNICIAN)
    reference = _open_incident(client)
    url = f"/api/v1/incidents/{reference}"

    assert client.patch(url, json={"status": "CLOSED"}).status_code == 409
    assert client.patch(url, json={"status": "RESOLVED"}).status_code == 422  # cause required
    resolved = client.patch(
        url,
        json={
            "status": "RESOLVED",
            "root_cause": "SIM quota exhausted.",
            "resolution": "Topped up.",
        },
    )
    assert resolved.status_code == 200
    assert resolved.json()["resolved_at"] is not None


# -- users / RBAC ----------------------------------------------------------------------------
def test_technician_cannot_manage_users(client: TestClient) -> None:
    login(client, TECHNICIAN)

    response = client.get("/api/v1/users")

    assert response.status_code == 403
    assert response.json()["permission"] == "users:manage"


def test_admin_can_list_users(client: TestClient) -> None:
    login(client, ADMIN)

    assert client.get("/api/v1/users").json()["total"] >= 6


# -- interventions and approvals -------------------------------------------------------------
def test_technician_cannot_approve(client: TestClient) -> None:
    login(client, TECHNICIAN)
    reference = _propose(client, _open_incident(client), "CREATE_WORK_ORDER")

    assert _decide(client, reference, "approve").status_code == 403


def test_requester_cannot_approve_own_intervention(client: TestClient) -> None:
    login(client, ENGINEER)
    reference = _propose(client, _open_incident(client), "CREATE_WORK_ORDER")

    response = _decide(client, reference, "approve")

    assert response.status_code == 403
    assert response.json()["reason"] == "requester_cannot_approve"


def test_engineer_cannot_approve_high_risk_but_admin_can(client: TestClient) -> None:
    login(client, TECHNICIAN)
    reference = _propose(client, _open_incident(client), "FIRMWARE_ROLLBACK")

    login(client, ENGINEER)
    denied = _decide(client, reference, "approve")
    assert denied.status_code == 403
    assert denied.json()["reason"] == "risk_too_high_for_role"

    login(client, ADMIN)
    approved = _decide(client, reference, "approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"


def test_approval_is_idempotent_and_decided_once(client: TestClient) -> None:
    login(client, TECHNICIAN)
    reference = _propose(client, _open_incident(client), "SCHEDULE_SITE_VISIT")
    login(client, ENGINEER)
    key = uuid.uuid4().hex

    first = _decide(client, reference, "approve", key)
    replay = _decide(client, reference, "approve", key)
    conflicting = _decide(client, reference, "reject", key)
    second_decision = _decide(client, reference, "reject")

    assert first.status_code == replay.status_code == 200
    assert replay.json() == first.json()
    assert conflicting.status_code == 409
    assert second_decision.status_code == 409


def test_approval_requires_idempotency_key(client: TestClient) -> None:
    login(client, TECHNICIAN)
    reference = _propose(client, _open_incident(client), "CREATE_WORK_ORDER")
    login(client, ENGINEER_2)

    response = client.post(
        f"/api/v1/interventions/{reference}/approve", json={"comment": "Looks right."}
    )

    assert response.status_code == 422


def test_seeded_pending_interventions_are_listed(client: TestClient) -> None:
    login(client, ENGINEER)

    body = client.get("/api/v1/interventions", params={"status": "PENDING_APPROVAL"}).json()

    assert body["total"] >= 3


def test_viewer_rights_match_the_approval_rule(client: TestClient) -> None:
    """The per-viewer `can_decide` flag the UI uses agrees with what approve enforces."""
    login(client, TECHNICIAN)
    reference = _propose(client, _open_incident(client), "FIRMWARE_ROLLBACK")  # HIGH risk

    def viewer() -> dict[str, object]:
        detail = client.get(f"/api/v1/interventions/{reference}").json()
        listed = client.get("/api/v1/interventions", params={"limit": 5})  # newest first
        item = next(i for i in listed.json()["items"] if i["reference"] == reference)
        assert item["viewer"] == detail["viewer"]
        return dict(detail["viewer"])

    assert viewer() == {"can_decide": False, "reason": "missing_permission"}  # requester
    login(client, ENGINEER)
    assert viewer() == {"can_decide": False, "reason": "risk_too_high_for_role"}
    login(client, ADMIN)
    assert viewer() == {"can_decide": True, "reason": None}
    assert _decide(client, reference, "approve").status_code == 200
    assert viewer() == {"can_decide": False, "reason": None}  # no longer pending
