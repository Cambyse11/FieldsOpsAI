from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest

from fieldops.auth.permissions import Role, check_approval
from fieldops.modules.equipment.enums import EquipmentCategory, EquipmentStatus
from fieldops.modules.interventions.enums import (
    ACTION_RISK,
    ApprovalDecision,
    InterventionStatus,
)
from fieldops.synthetic.catalog import FAILURE_MODES, MODELS
from fieldops.synthetic.generator import SCENARIO_TAG, generate_dataset
from fieldops.synthetic.schemas import SyntheticDataset

REFERENCE_TIME = datetime(2026, 12, 2, 10, 30, tzinfo=UTC)


@pytest.fixture(scope="module")
def dataset() -> SyntheticDataset:
    return generate_dataset(seed=42, reference_time=REFERENCE_TIME)


def test_same_seed_produces_identical_dataset(dataset: SyntheticDataset) -> None:
    again = generate_dataset(seed=42, reference_time=REFERENCE_TIME)

    assert again.model_dump_json() == dataset.model_dump_json()


def test_different_seed_produces_different_dataset(dataset: SyntheticDataset) -> None:
    other = generate_dataset(seed=7, reference_time=REFERENCE_TIME)

    assert other.incidents != dataset.incidents


def test_naive_reference_time_is_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        generate_dataset(seed=1, reference_time=datetime(2026, 1, 1))


def test_minimum_volumes_from_specification(dataset: SyntheticDataset) -> None:
    assert len(dataset.equipment) >= 50
    assert len(dataset.incidents) >= 100
    assert len(dataset.interventions) >= 30
    assert {m.category for m in dataset.equipment_models} == set(EquipmentCategory)
    assert {i.type for i in dataset.incidents} == {f.incident_type for f in FAILURE_MODES.values()}


def test_business_keys_are_unique(dataset: SyntheticDataset) -> None:
    for values in (
        [e.tag for e in dataset.equipment],
        [i.reference for i in dataset.incidents],
        [i.reference for i in dataset.interventions],
        [i.idempotency_key for i in dataset.interventions],
        [u.email for u in dataset.users],
        [i.id for i in dataset.incidents],
    ):
        assert len(values) == len(set(values))


def test_references_resolve(dataset: SyntheticDataset) -> None:
    tags = {e.tag for e in dataset.equipment}
    emails = {u.email for u in dataset.users}
    incidents = {i.reference for i in dataset.incidents}
    interventions = {i.reference for i in dataset.interventions}
    sites = {s.code for s in dataset.sites}

    for device in dataset.equipment:
        assert device.site_code in sites
        assert device.model_code in MODELS
        assert device.powered_by_tag in tags | {None}
        assert device.connected_via_tag in tags | {None}
    for incident in dataset.incidents:
        assert incident.equipment_tag in tags
        assert incident.reported_by_email in emails
    for intervention in dataset.interventions:
        assert intervention.incident_reference in incidents
        assert intervention.requested_by_email in emails
    for approval in dataset.approvals:
        assert approval.intervention_reference in interventions
    assert {r.equipment_tag for r in dataset.telemetry} <= tags


def test_topology_is_consistent(dataset: SyntheticDataset) -> None:
    by_tag = {e.tag: e for e in dataset.equipment}
    for device in dataset.equipment:
        category = MODELS[device.model_code].category
        if device.powered_by_tag:
            assert (
                MODELS[by_tag[device.powered_by_tag].model_code].category is EquipmentCategory.POWER
            )
            assert by_tag[device.powered_by_tag].site_code == device.site_code
        if category is EquipmentCategory.SENSOR:
            upstream = by_tag[device.connected_via_tag or ""]
            assert MODELS[upstream.model_code].category is EquipmentCategory.DAQ


def test_incident_failure_modes_match_equipment_model(dataset: SyntheticDataset) -> None:
    by_tag = {e.tag: e for e in dataset.equipment}
    for incident in dataset.incidents:
        failure = FAILURE_MODES[incident.ground_truth_failure_mode]
        assert failure.applies_to(MODELS[by_tag[incident.equipment_tag].model_code])
        assert incident.type is failure.incident_type


def test_firmware_watchdog_failures_only_where_firmware_explains_them(
    dataset: SyntheticDataset,
) -> None:
    for incident in dataset.incidents:
        if incident.ground_truth_failure_mode == "FM-DAQ-FW-WATCHDOG":
            assert incident.resolved_at is not None  # history only, rolled back since


def test_incident_timelines_are_valid(dataset: SyntheticDataset) -> None:
    for incident in dataset.incidents:
        assert incident.opened_at <= dataset.reference_time
        if incident.resolved_at is None:
            assert incident.root_cause is None  # unresolved: cause unknown to operators
            assert incident.resolution is None
        else:
            assert incident.opened_at < incident.resolved_at <= dataset.reference_time
            assert incident.root_cause is not None


def test_every_approval_respects_rbac_policy(dataset: SyntheticDataset) -> None:
    users = {u.email: u for u in dataset.users}
    interventions = {i.reference: i for i in dataset.interventions}
    for approval in dataset.approvals:
        intervention = interventions[approval.intervention_reference]
        approver = users[approval.decided_by_email]
        requester = users[intervention.requested_by_email]
        denial = check_approval(
            approver_id=approver.id,
            approver_role=approver.role,
            requester_id=requester.id,
            risk_level=intervention.risk_level,
        )
        assert denial is None
        assert approver.role is not Role.TECHNICIAN


def test_intervention_lifecycle_is_consistent(dataset: SyntheticDataset) -> None:
    approvals = {a.intervention_reference: a for a in dataset.approvals}
    for intervention in dataset.interventions:
        assert intervention.risk_level is ACTION_RISK[intervention.action_type]
        approval = approvals.get(intervention.reference)
        match intervention.status:
            case InterventionStatus.EXECUTED:
                assert approval is not None
                assert approval.decision is ApprovalDecision.APPROVED
                assert intervention.executed_at is not None
                assert intervention.requested_at < approval.decided_at < intervention.executed_at
            case InterventionStatus.REJECTED:
                assert approval is not None
                assert approval.decision is ApprovalDecision.REJECTED
                assert intervention.executed_at is None
            case InterventionStatus.PENDING_APPROVAL:
                assert approval is None
                assert intervention.executed_at is None
            case _:
                pytest.fail(f"unexpected status {intervention.status}")
    assert Counter(i.status for i in dataset.interventions)[InterventionStatus.EXECUTED] >= 30


def test_reference_scenario_eq104(dataset: SyntheticDataset) -> None:
    by_tag = {e.tag: e for e in dataset.equipment}
    eq104 = by_tag[SCENARIO_TAG]

    # Stopped reporting about three hours ago, right after a firmware update.
    assert eq104.status is EquipmentStatus.OFFLINE
    assert dataset.reference_time - eq104.last_seen_at == timedelta(hours=3)
    assert eq104.firmware_version == "3.2.0"
    assert dataset.reference_time - eq104.firmware_updated_at < timedelta(days=3)

    # Same power supply and gateway as a healthy neighbour: rules those out.
    neighbour = by_tag["EQ-103"]
    assert neighbour.powered_by_tag == eq104.powered_by_tag
    assert neighbour.connected_via_tag == eq104.connected_via_tag
    for tag in ("EQ-101", "EQ-102", "EQ-103"):
        assert by_tag[tag].status is EquipmentStatus.OPERATIONAL

    # Sensors behind EQ-104 go silent with it.
    downstream = [e for e in dataset.equipment if e.connected_via_tag == SCENARIO_TAG]
    assert downstream
    assert all(e.status is EquipmentStatus.OFFLINE for e in downstream)

    # Reboot counter rises after the update; supply voltage stays nominal.
    reboots = [
        r.value
        for r in dataset.telemetry
        if r.equipment_tag == SCENARIO_TAG and r.metric == "reboot_count"
    ]
    assert reboots[-1] - reboots[0] > 20
    supply = [
        r.value
        for r in dataset.telemetry
        if r.equipment_tag == SCENARIO_TAG and r.metric == "supply_v"
    ]
    assert min(supply) > 12.0

    # Historical precedents exist on the same model, resolved by a firmware rollback.
    precedents = [
        i
        for i in dataset.incidents
        if i.ground_truth_failure_mode == "FM-DAQ-FW-WATCHDOG" and i.resolved_at is not None
    ]
    assert len(precedents) >= 3
    assert all(by_tag[i.equipment_tag].model_code == "NL-DAQ8" for i in precedents)

    # Not reported yet: the scenario is the technician's report.
    assert not [
        i for i in dataset.incidents if i.equipment_tag == SCENARIO_TAG and i.resolved_at is None
    ]
    assert dataset.scenarios[0].failure_mode_code == "FM-DAQ-FW-WATCHDOG"


def test_telemetry_stops_at_last_seen(dataset: SyntheticDataset) -> None:
    last = {e.tag: e.last_seen_at for e in dataset.equipment}
    for reading in dataset.telemetry:
        assert reading.recorded_at <= last[reading.equipment_tag]
