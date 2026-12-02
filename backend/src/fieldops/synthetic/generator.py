"""Deterministic synthetic dataset generator.

Same `seed` + same `reference_time` => byte-identical dataset. Randomness comes only from
a local `random.Random(seed)`; identifiers are UUIDv5 derived from business keys; no
iteration over sets (whose order depends on hash randomization).

Site layout (8 devices per site) models a typical remote monitoring installation:

    POWER ──powers──> every other device on the site
    COMMS (gateway) <──connected── DAQ x2, ENVIRONMENTAL
    DAQ (logger)    <──connected── SENSOR x3

Site 1 hosts the reference scenario: EQ-104 (NL-DAQ8 logger) stopped reporting three
hours before `reference_time`, after an update to firmware 3.2.0, while its neighbours on
the same power supply and gateway keep reporting.
"""

import math
import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final

from fieldops.auth.permissions import Role, check_approval, default_clearance
from fieldops.modules.equipment.enums import EquipmentCategory, EquipmentStatus
from fieldops.modules.incidents.enums import IncidentStatus
from fieldops.modules.interventions.enums import (
    ACTION_RISK,
    ApprovalDecision,
    InterventionStatus,
    RiskLevel,
)
from fieldops.synthetic.catalog import (
    FAILURE_MODES,
    MODELS,
    EquipmentModel,
    FailureMode,
    MetricSpec,
    Pattern,
)
from fieldops.synthetic.schemas import (
    ApprovalRecord,
    EquipmentModelRecord,
    EquipmentRecord,
    IncidentRecord,
    InterventionRecord,
    ScenarioGroundTruth,
    SiteRecord,
    SyntheticDataset,
    TelemetryRecord,
    UserRecord,
)

_NAMESPACE: Final = uuid.UUID("6f1c9a52-3c1e-4f43-9a7e-2f0d6c1b8e11")

TELEMETRY_WINDOW_HOURS: Final = 7 * 24
HISTORICAL_INCIDENTS: Final = 110
OPEN_INCIDENTS: Final = 8
EXECUTED_INTERVENTIONS: Final = 30
REJECTED_INTERVENTIONS: Final = 4
PENDING_INTERVENTIONS: Final = 3

SCENARIO_TAG: Final = "EQ-104"
_SCENARIO_FAILURE: Final = "FM-DAQ-FW-WATCHDOG"
_SCENARIO_OFFLINE_HOURS: Final = 3
_SCENARIO_FIRMWARE_UPDATE_HOURS: Final = 50

_SITE_LAYOUT: Final = (
    EquipmentCategory.POWER,
    EquipmentCategory.COMMS,
    EquipmentCategory.DAQ,
    EquipmentCategory.DAQ,
    EquipmentCategory.SENSOR,
    EquipmentCategory.SENSOR,
    EquipmentCategory.SENSOR,
    EquipmentCategory.ENVIRONMENTAL,
)
_SITES: Final = (
    ("SITE-01", "North Ridge Tunnel", "North"),
    ("SITE-02", "Harbor Bridge", "Coastal"),
    ("SITE-03", "Lakeside Dam", "Central"),
    ("SITE-04", "East Quarry", "East"),
    ("SITE-05", "Riverside Viaduct", "Central"),
    ("SITE-06", "Hillcrest Landfill", "South"),
    ("SITE-07", "Port Rail Yard", "Coastal"),
    ("SITE-08", "Summit Wind Farm", "North"),
)
_USERS: Final = (
    ("alex.morgan", "Alex Morgan", Role.ADMIN),
    ("sam.rivera", "Sam Rivera", Role.ENGINEER),
    ("jordan.lee", "Jordan Lee", Role.ENGINEER),
    ("taylor.kim", "Taylor Kim", Role.TECHNICIAN),
    ("casey.novak", "Casey Novak", Role.TECHNICIAN),
    ("robin.ahmed", "Robin Ahmed", Role.TECHNICIAN),
)
_EMAIL_DOMAIN: Final = "fieldops.example"  # reserved-style domain: never a real mailbox
_REJECTION_COMMENTS: Final = (
    "Evidence is not sufficient yet: collect 24 h of telemetry before dispatching a crew.",
    "Duplicate of an intervention already scheduled for this site.",
    "Risk too high during the site shutdown window; postpone to next week.",
    "Root cause not confirmed; run remote diagnostics first.",
)
_DROP_FACTOR: Final = {"mains_v": 0.0, "packets_tx": 0.0, "battery_v": 0.88}


def _uid(kind: str, key: str) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, f"{kind}:{key}")


def _email(handle: str) -> str:
    return f"{handle}@{_EMAIL_DOMAIN}"


@dataclass(frozen=True, slots=True)
class _Anomaly:
    tag: str
    failure: FailureMode
    onset: datetime


@dataclass
class _Builder:
    rng: random.Random
    now: datetime  # reference time, floored to the hour
    users: list[UserRecord] = field(default_factory=list)
    equipment: list[EquipmentRecord] = field(default_factory=list)
    anomalies: list[_Anomaly] = field(default_factory=list)

    # -- helpers -------------------------------------------------------------------------
    def between(self, start: datetime, end: datetime) -> datetime:
        seconds = (end - start).total_seconds()
        return start + timedelta(seconds=round(self.rng.uniform(0, seconds)))

    def users_with(self, *roles: Role) -> list[UserRecord]:
        return [u for u in self.users if u.role in roles]

    def model_of(self, tag: str) -> EquipmentModel:
        return MODELS[next(e.model_code for e in self.equipment if e.tag == tag)]

    def failure_modes_for(self, model: EquipmentModel) -> list[FailureMode]:
        return [f for f in FAILURE_MODES.values() if f.applies_to(model)]

    def pick_failure(self, model: EquipmentModel, *, exclude: str | None = None) -> FailureMode:
        candidates = [f for f in self.failure_modes_for(model) if f.code != exclude]
        return self.rng.choices(candidates, weights=[f.weight for f in candidates])[0]


def generate_dataset(seed: int, reference_time: datetime) -> SyntheticDataset:
    if reference_time.tzinfo is None:
        raise ValueError("reference_time must be timezone-aware (UTC).")
    now = reference_time.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    b = _Builder(rng=random.Random(seed), now=now)  # noqa: S311 - reproducibility, not crypto

    b.users = [
        UserRecord(
            id=_uid("user", h),
            email=_email(h),
            full_name=name,
            role=role,
            clearance=default_clearance(role),
        )
        for h, name, role in _USERS
    ]
    sites = [SiteRecord(id=_uid("site", c), code=c, name=n, region=r) for c, n, r in _SITES]
    models = [
        EquipmentModelRecord(
            id=_uid("model", m.code),
            code=m.code,
            manufacturer=m.manufacturer,
            name=m.name,
            category=m.category,
        )
        for m in MODELS.values()
    ]
    _build_equipment(b, sites)
    historical = _build_historical_incidents(b)
    open_incidents = _build_open_incidents(b)
    scenario = _build_reference_scenario(b)
    incidents = _assign_incident_references(historical + open_incidents)
    interventions, approvals = _build_interventions(b, incidents)
    telemetry = _build_telemetry(b)
    equipment = _finalize_equipment_status(b, telemetry)

    return SyntheticDataset(
        seed=seed,
        reference_time=now,
        users=tuple(b.users),
        sites=tuple(sites),
        equipment_models=tuple(models),
        equipment=tuple(equipment),
        telemetry=tuple(telemetry),
        incidents=tuple(incidents),
        interventions=tuple(interventions),
        approvals=tuple(approvals),
        scenarios=(scenario,),
    )


# -- equipment -----------------------------------------------------------------------------
def _models_in(category: EquipmentCategory) -> list[EquipmentModel]:
    return [m for m in MODELS.values() if m.category is category]


def _build_equipment(b: _Builder, sites: list[SiteRecord]) -> None:
    number = 101
    for site_index, site in enumerate(sites):
        tags = [f"EQ-{number + slot}" for slot in range(len(_SITE_LAYOUT))]
        number += len(_SITE_LAYOUT)
        power_tag, gateway_tag, daq_tags = tags[0], tags[1], (tags[2], tags[3])
        sensor_count = 0
        for slot, category in enumerate(_SITE_LAYOUT):
            tag = tags[slot]
            if site_index == 0 and category is EquipmentCategory.POWER:
                model = MODELS["VT-SOL120"]  # reference scenario: solar site
            elif site_index == 0 and category is EquipmentCategory.COMMS:
                model = MODELS["LW-GW4G"]
            elif category is EquipmentCategory.DAQ and (site_index == 0 or tag == daq_tags[0]):
                model = MODELS["NL-DAQ8"]  # every site has at least one NL-DAQ8 logger
            else:
                model = b.rng.choice(_models_in(category))

            if category is EquipmentCategory.POWER:
                powered_by, connected_via = None, None
            elif category is EquipmentCategory.SENSOR:
                powered_by = power_tag
                connected_via = daq_tags[sensor_count % 2]
                sensor_count += 1
            elif category is EquipmentCategory.COMMS:
                powered_by, connected_via = power_tag, None
            else:  # DAQ, ENVIRONMENTAL
                powered_by, connected_via = power_tag, gateway_tag

            installed = b.now - timedelta(days=b.rng.randint(600, 1800))
            # NL-DAQ8 units run 3.1.4 (3.2.0 was rolled back fleet-wide), except EQ-104.
            firmware = "3.1.4" if model.code == "NL-DAQ8" else b.rng.choice(model.firmware_versions)
            b.equipment.append(
                EquipmentRecord(
                    id=_uid("equipment", tag),
                    tag=tag,
                    model_code=model.code,
                    site_code=site.code,
                    status=EquipmentStatus.OPERATIONAL,
                    firmware_version=firmware,
                    firmware_updated_at=b.between(installed, b.now - timedelta(days=30)),
                    installed_at=installed,
                    last_seen_at=b.now,  # finalized from telemetry
                    powered_by_tag=powered_by,
                    connected_via_tag=connected_via,
                )
            )


# -- incidents -----------------------------------------------------------------------------
def _incident(
    b: _Builder,
    tag: str,
    failure: FailureMode,
    opened: datetime,
    resolved: datetime | None,
    status: IncidentStatus,
) -> IncidentRecord:
    return IncidentRecord(
        id=_uid("incident", f"{tag}:{opened.isoformat()}"),
        reference="",  # assigned after chronological sort
        equipment_tag=tag,
        type=failure.incident_type,
        severity=failure.severity,
        status=status,
        description=b.rng.choice(failure.symptoms)
        + (f" Error code {failure.error_code} reported." if failure.error_code else ""),
        root_cause=failure.root_cause if resolved else None,
        resolution=b.rng.choice(failure.resolutions) if resolved else None,
        reported_by_email=b.rng.choice(b.users_with(Role.TECHNICIAN)).email,
        opened_at=opened,
        resolved_at=resolved,
        ground_truth_failure_mode=failure.code,
    )


def _build_historical_incidents(b: _Builder) -> list[IncidentRecord]:
    incidents: list[IncidentRecord] = []
    earliest, latest = b.now - timedelta(days=540), b.now - timedelta(days=8)

    # Guaranteed precedents for the reference scenario: the 3.2.0 watchdog issue seen on
    # other NL-DAQ8 loggers, all resolved by a firmware rollback.
    precedent_tags = [
        e.tag for e in b.equipment if e.model_code == "NL-DAQ8" and e.tag != SCENARIO_TAG
    ]
    for tag in b.rng.sample(precedent_tags, 4):
        opened = b.between(b.now - timedelta(days=120), latest)
        resolved = opened + timedelta(hours=b.rng.uniform(4, 30))
        incidents.append(
            _incident(
                b, tag, FAILURE_MODES[_SCENARIO_FAILURE], opened, resolved, IncidentStatus.CLOSED
            )
        )

    while len(incidents) < HISTORICAL_INCIDENTS:
        device = b.rng.choice(b.equipment)
        failure = b.pick_failure(MODELS[device.model_code])
        if failure.code == _SCENARIO_FAILURE:
            continue  # 3.2.0 history is fully controlled above
        opened = b.between(earliest, latest)
        resolved = opened + timedelta(hours=b.rng.uniform(2, 120))
        recent = resolved > b.now - timedelta(days=30)
        status = IncidentStatus.RESOLVED if recent else IncidentStatus.CLOSED
        incidents.append(_incident(b, device.tag, failure, opened, resolved, status))
    return incidents


def _build_open_incidents(b: _Builder) -> list[IncidentRecord]:
    scenario_site = next(e.site_code for e in b.equipment if e.tag == SCENARIO_TAG)
    candidates = [e for e in b.equipment if e.site_code != scenario_site]
    incidents: list[IncidentRecord] = []
    for device in b.rng.sample(candidates, OPEN_INCIDENTS):
        # The firmware 3.2.0 failure belongs to the EQ-104 scenario only.
        failure = b.pick_failure(MODELS[device.model_code], exclude=_SCENARIO_FAILURE)
        onset = b.between(b.now - timedelta(days=5), b.now - timedelta(hours=6))
        opened = onset + timedelta(hours=b.rng.uniform(0.5, 5))
        status = b.rng.choice([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING])
        b.anomalies.append(_Anomaly(device.tag, failure, onset))
        incidents.append(_incident(b, device.tag, failure, opened, None, status))
    return incidents


def _build_reference_scenario(b: _Builder) -> ScenarioGroundTruth:
    update_at = b.now - timedelta(hours=_SCENARIO_FIRMWARE_UPDATE_HOURS)
    index = next(i for i, e in enumerate(b.equipment) if e.tag == SCENARIO_TAG)
    b.equipment[index] = b.equipment[index].model_copy(
        update={"firmware_version": "3.2.0", "firmware_updated_at": update_at}
    )
    onset = update_at + timedelta(hours=2)
    b.anomalies.append(_Anomaly(SCENARIO_TAG, FAILURE_MODES[_SCENARIO_FAILURE], onset))
    return ScenarioGroundTruth(
        equipment_tag=SCENARIO_TAG,
        failure_mode_code=_SCENARIO_FAILURE,
        onset_at=onset,
        note=(
            f"Stopped reporting {_SCENARIO_OFFLINE_HOURS} h before the reference time after a "
            "firmware 3.2.0 update; same power supply and gateway as healthy neighbours."
        ),
    )


def _assign_incident_references(incidents: list[IncidentRecord]) -> list[IncidentRecord]:
    ordered = sorted(incidents, key=lambda i: (i.opened_at, i.equipment_tag))
    counters: dict[int, int] = {}
    result = []
    for incident in ordered:
        year = incident.opened_at.year
        counters[year] = counters.get(year, 0) + 1
        result.append(incident.model_copy(update={"reference": f"INC-{year}-{counters[year]:04d}"}))
    return result


# -- interventions -------------------------------------------------------------------------
def _approver_for(b: _Builder, risk: RiskLevel, requester: UserRecord) -> UserRecord:
    candidates = [
        u
        for u in b.users
        if check_approval(
            approver_id=u.id, approver_role=u.role, requester_id=requester.id, risk_level=risk
        )
        is None
    ]
    return b.rng.choice(candidates)


def _build_interventions(
    b: _Builder, incidents: list[IncidentRecord]
) -> tuple[list[InterventionRecord], list[ApprovalRecord]]:
    drafts: list[tuple[IncidentRecord, InterventionStatus]] = []
    resolved = [i for i in incidents if i.resolved_at is not None]
    executed = b.rng.sample(resolved, EXECUTED_INTERVENTIONS)
    drafts += [(i, InterventionStatus.EXECUTED) for i in executed]
    drafts += [(i, InterventionStatus.REJECTED) for i in executed[:REJECTED_INTERVENTIONS]]
    unresolved = [i for i in incidents if i.resolved_at is None]
    drafts += [(i, InterventionStatus.PENDING_APPROVAL) for i in unresolved[:PENDING_INTERVENTIONS]]

    planned: list[tuple[datetime, IncidentRecord, InterventionStatus, UserRecord]] = []
    for incident, status in drafts:
        requester = b.rng.choice(b.users_with(Role.TECHNICIAN, Role.ENGINEER))
        span = (incident.resolved_at or b.now) - incident.opened_at
        # A rejected proposal always precedes the executed one for the same incident.
        if status is InterventionStatus.REJECTED:
            requested = b.between(incident.opened_at, incident.opened_at + span / 12)
        else:
            requested = b.between(incident.opened_at + span / 6, incident.opened_at + span / 3)
        planned.append((requested, incident, status, requester))
    planned.sort(key=lambda p: (p[0], p[1].reference))

    interventions: list[InterventionRecord] = []
    approvals: list[ApprovalRecord] = []
    counters: dict[int, int] = {}
    for requested, incident, status, requester in planned:
        failure = FAILURE_MODES[incident.ground_truth_failure_mode]
        risk = ACTION_RISK[failure.action]
        counters[requested.year] = counters.get(requested.year, 0) + 1
        reference = f"INT-{requested.year}-{counters[requested.year]:04d}"
        executed_at = None
        if status in (InterventionStatus.EXECUTED, InterventionStatus.REJECTED):
            approver = _approver_for(b, risk, requester)
            assert incident.resolved_at is not None  # noqa: S101 - generator invariant
            if status is InterventionStatus.REJECTED:
                span = incident.resolved_at - incident.opened_at
                decided = requested + (incident.opened_at + span / 6 - requested) / 2
            else:
                decided = requested + (incident.resolved_at - requested) / 4
            decision = (
                ApprovalDecision.APPROVED
                if status is InterventionStatus.EXECUTED
                else ApprovalDecision.REJECTED
            )
            comment = (
                "Approved: evidence consistent with documented failure mode."
                if decision is ApprovalDecision.APPROVED
                else b.rng.choice(_REJECTION_COMMENTS)
            )
            approvals.append(
                ApprovalRecord(
                    id=_uid("approval", reference),
                    intervention_reference=reference,
                    decided_by_email=approver.email,
                    decision=decision,
                    comment=comment,
                    decided_at=decided,
                )
            )
            if status is InterventionStatus.EXECUTED:
                executed_at = decided + (incident.resolved_at - decided) / 2
        interventions.append(
            InterventionRecord(
                id=_uid("intervention", reference),
                reference=reference,
                incident_reference=incident.reference,
                equipment_tag=incident.equipment_tag,
                action_type=failure.action,
                risk_level=risk,
                status=status,
                rationale=f"{failure.action.value.replace('_', ' ').capitalize()} for "
                f"{incident.equipment_tag}: suspected {failure.name.lower()}.",
                idempotency_key=_uid("idempotency", reference).hex,
                requested_by_email=requester.email,
                requested_at=requested,
                executed_at=executed_at,
            )
        )
    return interventions, approvals


# -- telemetry -----------------------------------------------------------------------------
def _baseline(b: _Builder, spec: MetricSpec, at: datetime, counter_base: float) -> float:
    if spec.counter:
        return counter_base
    if spec.name == "solar_w":  # daylight curve, zero at night
        hour = at.hour + at.minute / 60
        daylight = max(0.0, math.sin(math.pi * (hour - 6) / 12))
        return round(max(0.0, spec.nominal * 2 * daylight + b.rng.gauss(0, spec.jitter)), 2)
    return round(spec.nominal + b.rng.gauss(0, spec.jitter), 3)


def _build_telemetry(b: _Builder) -> list[TelemetryRecord]:
    readings: list[TelemetryRecord] = []
    times = [b.now - timedelta(hours=h) for h in range(TELEMETRY_WINDOW_HOURS, 0, -1)]
    for device in b.equipment:
        model = MODELS[device.model_code]
        anomaly = next((a for a in b.anomalies if a.tag == device.tag), None)
        stop_at = _effective_stop(b, device.tag)
        for spec in model.metrics:
            counter = float(b.rng.randint(0, 5))
            pattern = _pattern_for(anomaly, spec.name)
            for at in times:
                if stop_at is not None and at > stop_at:
                    break
                value = _baseline(b, spec, at, counter)
                if anomaly is not None and pattern is not None and at >= anomaly.onset:
                    value, counter = _apply(b, spec, pattern, value, counter, anomaly.onset, at)
                readings.append(
                    TelemetryRecord(
                        equipment_tag=device.tag, recorded_at=at, metric=spec.name, value=value
                    )
                )
    return readings


def _stop_time(anomaly: _Anomaly | None, tag: str, now: datetime) -> datetime | None:
    if anomaly is None or not any(s.pattern is Pattern.STOPS for s in anomaly.failure.signatures):
        return None
    if tag == SCENARIO_TAG:
        return now - timedelta(hours=_SCENARIO_OFFLINE_HOURS)
    return anomaly.onset


def _effective_stop(b: _Builder, tag: str) -> datetime | None:
    """A device also goes silent when the device it reports through stops."""
    device = next(e for e in b.equipment if e.tag == tag)
    anomaly = next((a for a in b.anomalies if a.tag == tag), None)
    stops = [_stop_time(anomaly, tag, b.now)]
    if device.connected_via_tag is not None:
        stops.append(_effective_stop(b, device.connected_via_tag))
    known = [s for s in stops if s is not None]
    return min(known) if known else None


def _pattern_for(anomaly: _Anomaly | None, metric: str) -> Pattern | None:
    if anomaly is None:
        return None
    for signature in anomaly.failure.signatures:
        if signature.pattern is not Pattern.STOPS and signature.metric in (metric, "*"):
            return signature.pattern
    return None


def _apply(
    b: _Builder,
    spec: MetricSpec,
    pattern: Pattern,
    value: float,
    counter: float,
    onset: datetime,
    at: datetime,
) -> tuple[float, float]:
    progress = min(1.0, (at - onset).total_seconds() / (b.now - onset).total_seconds())
    magnitude = abs(spec.nominal) or 1.0
    match pattern:
        case Pattern.RISES:
            counter += b.rng.randint(1, 3)
            return counter, counter
        case Pattern.DECLINES:
            return round(value - magnitude * 0.12 * progress, 3), counter
        case Pattern.DROPS:
            return round(value * _DROP_FACTOR.get(spec.name, 0.3), 3), counter
        case Pattern.DRIFTS:
            return round(value + magnitude * 0.15 * progress, 3), counter
        case Pattern.SPIKES:
            if b.rng.random() < 0.25:
                return round(spec.nominal * b.rng.uniform(-3, 4), 3), counter
            return value, counter
        case Pattern.STOPS:
            return value, counter


def _finalize_equipment_status(
    b: _Builder, telemetry: list[TelemetryRecord]
) -> list[EquipmentRecord]:
    last_seen: dict[str, datetime] = {}
    for reading in telemetry:
        previous = last_seen.get(reading.equipment_tag)
        if previous is None or reading.recorded_at > previous:
            last_seen[reading.equipment_tag] = reading.recorded_at
    anomalous = {a.tag for a in b.anomalies}
    result = []
    for device in b.equipment:
        if _effective_stop(b, device.tag) is not None:
            status = EquipmentStatus.OFFLINE
        elif device.tag in anomalous:
            status = EquipmentStatus.DEGRADED
        else:
            status = EquipmentStatus.OPERATIONAL
        result.append(
            device.model_copy(update={"status": status, "last_seen_at": last_seen[device.tag]})
        )
    return result
