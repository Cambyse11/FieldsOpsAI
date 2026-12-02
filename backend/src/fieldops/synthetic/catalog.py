"""Technical knowledge catalog for the synthetic dataset.

This is the single source of truth that keeps equipment, telemetry, incidents,
interventions and (in Phase 2) technical documents mutually consistent: a failure mode
defines which equipment it affects, what it looks like in telemetry, how it was resolved
and which action fixes it. All manufacturers and products are fictional.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from fieldops.modules.equipment.enums import EquipmentCategory
from fieldops.modules.incidents.enums import IncidentType, Severity
from fieldops.modules.interventions.enums import ActionType


@dataclass(frozen=True, slots=True)
class MetricSpec:
    name: str
    unit: str
    nominal: float
    jitter: float  # standard deviation of normal noise
    counter: bool = False  # cumulative counter rather than a gauge


@dataclass(frozen=True, slots=True)
class EquipmentModel:
    code: str
    manufacturer: str
    name: str
    category: EquipmentCategory
    firmware_versions: tuple[str, ...]
    metrics: tuple[MetricSpec, ...]


class Pattern(StrEnum):
    """How a failure mode alters a metric after its onset."""

    STOPS = "STOPS"  # no more readings: device stopped reporting
    DECLINES = "DECLINES"  # gradual decrease
    DROPS = "DROPS"  # sudden step down
    DRIFTS = "DRIFTS"  # growing offset
    SPIKES = "SPIKES"  # erratic outliers
    RISES = "RISES"  # counter increasing abnormally


@dataclass(frozen=True, slots=True)
class Signature:
    metric: str  # "*" = every metric of the equipment
    pattern: Pattern


@dataclass(frozen=True, slots=True)
class FailureMode:
    code: str
    name: str
    incident_type: IncidentType
    severity: Severity
    categories: frozenset[EquipmentCategory]
    root_cause: str
    symptoms: tuple[str, ...]
    resolutions: tuple[str, ...]
    action: ActionType
    signatures: tuple[Signature, ...]
    model_codes: frozenset[str] = field(default_factory=frozenset)  # empty = all models
    error_code: str | None = None
    weight: int = 1  # relative frequency in the incident history

    def applies_to(self, model: EquipmentModel) -> bool:
        if model.category not in self.categories:
            return False
        return not self.model_codes or model.code in self.model_codes


def _m(name: str, unit: str, nominal: float, jitter: float, counter: bool = False) -> MetricSpec:
    return MetricSpec(name, unit, nominal, jitter, counter)


MODELS: Final[dict[str, EquipmentModel]] = {
    m.code: m
    for m in (
        EquipmentModel(
            "VT-SOL120",
            "Voltaris",
            "Solar power kit 120 W",
            EquipmentCategory.POWER,
            ("2.4.1", "2.5.0"),
            (_m("battery_v", "V", 12.8, 0.08), _m("solar_w", "W", 60, 25)),
        ),
        EquipmentModel(
            "VT-MNS24",
            "Voltaris",
            "Mains-backed 24 V UPS",
            EquipmentCategory.POWER,
            ("1.9.3",),
            (_m("battery_v", "V", 26.9, 0.1), _m("mains_v", "V", 230, 2.5)),
        ),
        EquipmentModel(
            "LW-GW4G",
            "Linkwave",
            "4G cellular gateway",
            EquipmentCategory.COMMS,
            ("5.1.0", "5.2.2"),
            (_m("rssi_dbm", "dBm", -78, 2.5), _m("packets_tx", "count", 120, 4)),
        ),
        EquipmentModel(
            "LW-LR900",
            "Linkwave",
            "LoRa radio gateway",
            EquipmentCategory.COMMS,
            ("3.0.7",),
            (_m("rssi_dbm", "dBm", -95, 3.0), _m("packets_tx", "count", 90, 5)),
        ),
        EquipmentModel(
            "NL-DAQ8",
            "Nordline Instruments",
            "8-channel data logger",
            EquipmentCategory.DAQ,
            ("3.1.4", "3.2.0"),
            (_m("supply_v", "V", 12.3, 0.05), _m("reboot_count", "count", 0, 0, counter=True)),
        ),
        EquipmentModel(
            "NL-DAQ16",
            "Nordline Instruments",
            "16-channel data logger",
            EquipmentCategory.DAQ,
            ("4.0.2",),
            (_m("supply_v", "V", 12.3, 0.05), _m("storage_pct", "%", 41, 0.3)),
        ),
        EquipmentModel(
            "TS-VW300",
            "Terrasense",
            "Vibrating-wire piezometer",
            EquipmentCategory.SENSOR,
            ("1.2.0",),
            (_m("pressure_kpa", "kPa", 148, 0.6),),
        ),
        EquipmentModel(
            "TS-TL50",
            "Terrasense",
            "Biaxial tiltmeter",
            EquipmentCategory.SENSOR,
            ("2.0.1",),
            (_m("tilt_mrad", "mrad", 0.42, 0.01),),
        ),
        EquipmentModel(
            "TS-VB200",
            "Terrasense",
            "Triaxial vibration sensor",
            EquipmentCategory.SENSOR,
            ("1.4.3",),
            (_m("ppv_mm_s", "mm/s", 0.8, 0.15),),
        ),
        EquipmentModel(
            "AL-WX10",
            "Aerolog",
            "Compact weather station",
            EquipmentCategory.ENVIRONMENTAL,
            ("6.3.1",),
            (_m("air_temp_c", "degC", 11.5, 0.4), _m("rain_mm_h", "mm/h", 0.2, 0.15)),
        ),
        EquipmentModel(
            "AL-NM30",
            "Aerolog",
            "Class 1 noise monitor",
            EquipmentCategory.ENVIRONMENTAL,
            ("2.8.0",),
            (_m("laeq_db", "dB(A)", 58, 2.0),),
        ),
    )
}

FAILURE_MODES: Final[dict[str, FailureMode]] = {
    f.code: f
    for f in (
        FailureMode(
            code="FM-DAQ-FW-WATCHDOG",
            name="Watchdog reboot loop after firmware 3.2.0",
            incident_type=IncidentType.DATA_ACQUISITION_FAILURE,
            severity=Severity.HIGH,
            categories=frozenset({EquipmentCategory.DAQ}),
            model_codes=frozenset({"NL-DAQ8"}),
            root_cause=(
                "Firmware 3.2.0 watchdog timer resets the logger when the SD card index exceeds "
                "the supported size; the unit reboots repeatedly and stops publishing data."
            ),
            symptoms=(
                "Logger stopped sending data; reboot counter increasing since the firmware update.",
                "No data from the logger for several hours, supply voltage looks normal.",
                "Data gaps on all channels of the logger, other devices on the site are fine.",
            ),
            resolutions=(
                "Rolled firmware back to 3.1.4 remotely and rebuilt the SD card index.",
                "Firmware rollback to 3.1.4; logger stable after 24 h observation.",
            ),
            action=ActionType.FIRMWARE_ROLLBACK,
            error_code="E-312",
            signatures=(Signature("reboot_count", Pattern.RISES), Signature("*", Pattern.STOPS)),
            weight=2,
        ),
        FailureMode(
            code="FM-DAQ-SD-CORRUPT",
            name="SD card corruption",
            incident_type=IncidentType.DATA_ACQUISITION_FAILURE,
            severity=Severity.MEDIUM,
            categories=frozenset({EquipmentCategory.DAQ}),
            root_cause="Corrupted SD card after repeated power loss during write operations.",
            symptoms=(
                "Logger reports storage write errors and intermittent data gaps.",
                "Missing records on several channels, storage error in logger events.",
            ),
            resolutions=(
                "Replaced SD card with an industrial-grade card and restored configuration.",
                "SD card replaced on site; backlog data partially recovered.",
            ),
            action=ActionType.REPLACE_COMPONENT,
            error_code="E-331",
            signatures=(Signature("*", Pattern.STOPS),),
            weight=2,
        ),
        FailureMode(
            code="FM-PWR-SOLAR-SOILING",
            name="Battery depletion due to solar panel soiling",
            incident_type=IncidentType.BATTERY_FAILURE,
            severity=Severity.HIGH,
            categories=frozenset({EquipmentCategory.POWER}),
            model_codes=frozenset({"VT-SOL120"}),
            root_cause=(
                "Dust and debris on the solar panel reduced charging below consumption; the "
                "battery discharged progressively until the low-voltage cut-off."
            ),
            symptoms=(
                "Battery voltage decreasing day after day, solar input lower than usual.",
                "Low battery alarm on the power kit, devices on site may shut down soon.",
            ),
            resolutions=(
                "Cleaned the solar panel and recharged the battery; added to cleaning schedule.",
                "Panel cleaned, battery voltage back to nominal within 48 h.",
            ),
            action=ActionType.SCHEDULE_SITE_VISIT,
            signatures=(
                Signature("battery_v", Pattern.DECLINES),
                Signature("solar_w", Pattern.DROPS),
            ),
            weight=3,
        ),
        FailureMode(
            code="FM-PWR-BATTERY-CELL",
            name="Battery cell failure",
            incident_type=IncidentType.BATTERY_FAILURE,
            severity=Severity.HIGH,
            categories=frozenset({EquipmentCategory.POWER}),
            root_cause="Internal cell failure in the battery pack causing a sudden voltage drop.",
            symptoms=(
                "Sudden battery voltage drop of more than one volt.",
                "Battery voltage collapsed overnight although charging input is normal.",
            ),
            resolutions=("Replaced the battery pack.", "Battery pack replaced under warranty."),
            action=ActionType.REPLACE_COMPONENT,
            signatures=(Signature("battery_v", Pattern.DROPS),),
            weight=2,
        ),
        FailureMode(
            code="FM-PWR-MAINS-BREAKER",
            name="Mains breaker trip",
            incident_type=IncidentType.POWER_INTERRUPTION,
            severity=Severity.CRITICAL,
            categories=frozenset({EquipmentCategory.POWER}),
            model_codes=frozenset({"VT-MNS24"}),
            root_cause="Residual-current breaker tripped on site supply; UPS running on battery.",
            symptoms=(
                "Mains voltage at zero, UPS on battery.",
                "Power interruption alarm, site running on backup battery.",
            ),
            resolutions=(
                "Breaker reset by site staff after insulation check.",
                "Faulty extension cable removed, breaker reset.",
            ),
            action=ActionType.SCHEDULE_SITE_VISIT,
            signatures=(
                Signature("mains_v", Pattern.DROPS),
                Signature("battery_v", Pattern.DECLINES),
            ),
            weight=2,
        ),
        FailureMode(
            code="FM-COMM-SIM-DATA",
            name="Cellular data plan exhausted or SIM rejected",
            incident_type=IncidentType.COMMUNICATION_FAILURE,
            severity=Severity.HIGH,
            categories=frozenset({EquipmentCategory.COMMS}),
            model_codes=frozenset({"LW-GW4G"}),
            root_cause="SIM data quota exhausted; network rejects the data session (PDP context).",
            symptoms=(
                "Gateway offline, signal strength normal before the loss.",
                "All devices behind the gateway stopped transmitting at the same time.",
            ),
            resolutions=(
                "Data plan upgraded with the carrier; gateway reconnected automatically.",
                "SIM replaced and APN configuration corrected.",
            ),
            action=ActionType.CREATE_WORK_ORDER,
            error_code="E-217",
            signatures=(Signature("*", Pattern.STOPS),),
            weight=2,
        ),
        FailureMode(
            code="FM-COMM-ANTENNA",
            name="Antenna cable degradation",
            incident_type=IncidentType.COMMUNICATION_FAILURE,
            severity=Severity.MEDIUM,
            categories=frozenset({EquipmentCategory.COMMS}),
            root_cause="Water ingress in the antenna connector degrading the RF signal.",
            symptoms=(
                "Signal strength decreasing over several days, packet losses increasing.",
                "Intermittent communication with frequent reconnections.",
            ),
            resolutions=(
                "Replaced antenna cable and sealed connector with self-amalgamating tape.",
                "Antenna and connector replaced.",
            ),
            action=ActionType.REPLACE_COMPONENT,
            signatures=(
                Signature("rssi_dbm", Pattern.DECLINES),
                Signature("packets_tx", Pattern.DECLINES),
            ),
            weight=2,
        ),
        FailureMode(
            code="FM-COMM-GATEWAY-HANG",
            name="Gateway software hang",
            incident_type=IncidentType.COMMUNICATION_FAILURE,
            severity=Severity.MEDIUM,
            categories=frozenset({EquipmentCategory.COMMS}),
            root_cause="Gateway process hung after a memory leak; no traffic forwarded.",
            symptoms=(
                "Gateway reachable intermittently but no data forwarded.",
                "Data stopped from all devices on the site, gateway heartbeat irregular.",
            ),
            resolutions=("Remote restart of the gateway restored traffic.",),
            action=ActionType.REMOTE_RESTART,
            signatures=(Signature("packets_tx", Pattern.DROPS),),
            weight=2,
        ),
        FailureMode(
            code="FM-SNS-DRIFT",
            name="Sensor calibration drift",
            incident_type=IncidentType.ABNORMAL_MEASUREMENT,
            severity=Severity.MEDIUM,
            categories=frozenset({EquipmentCategory.SENSOR}),
            root_cause="Progressive calibration drift of the sensing element beyond tolerance.",
            symptoms=(
                "Readings slowly diverging from neighbouring sensors without physical cause.",
                "Measured values trending upward with no correlated site activity.",
            ),
            resolutions=(
                "Sensor recalibrated against reference; offset corrected in configuration.",
                "Sensor replaced; drift confirmed in laboratory check.",
            ),
            action=ActionType.CREATE_WORK_ORDER,
            signatures=(Signature("*", Pattern.DRIFTS),),
            weight=3,
        ),
        FailureMode(
            code="FM-SNS-WATER-INGRESS",
            name="Water ingress in sensor connector",
            incident_type=IncidentType.SENSOR_MALFUNCTION,
            severity=Severity.MEDIUM,
            categories=frozenset({EquipmentCategory.SENSOR}),
            root_cause="Moisture in the sensor cable connector causing erratic readings.",
            symptoms=(
                "Erratic values and spikes after heavy rain.",
                "Sensor readings jumping between plausible and impossible values.",
            ),
            resolutions=(
                "Connector dried, cleaned and replaced with an IP68 connector.",
                "Cable and connector replaced; readings stable.",
            ),
            action=ActionType.REPLACE_COMPONENT,
            signatures=(Signature("*", Pattern.SPIKES),),
            weight=3,
        ),
        FailureMode(
            code="FM-ENV-WINDSCREEN",
            name="Degraded microphone windscreen",
            incident_type=IncidentType.ABNORMAL_MEASUREMENT,
            severity=Severity.LOW,
            categories=frozenset({EquipmentCategory.ENVIRONMENTAL}),
            model_codes=frozenset({"AL-NM30"}),
            root_cause="Weathered windscreen letting wind noise bias the measured sound level.",
            symptoms=("Noise levels higher than expected on windy days.",),
            resolutions=("Windscreen replaced; field calibration check passed.",),
            action=ActionType.CREATE_WORK_ORDER,
            signatures=(Signature("laeq_db", Pattern.DRIFTS),),
        ),
        FailureMode(
            code="FM-ENV-RAIN-GAUGE-CLOG",
            name="Clogged rain gauge funnel",
            incident_type=IncidentType.ABNORMAL_MEASUREMENT,
            severity=Severity.LOW,
            categories=frozenset({EquipmentCategory.ENVIRONMENTAL}),
            model_codes=frozenset({"AL-WX10"}),
            root_cause="Debris clogged the tipping-bucket funnel; rainfall under-reported.",
            symptoms=(
                "Rain gauge reports zero while neighbouring stations record rainfall.",
                "Rainfall values much lower than the regional weather service.",
            ),
            resolutions=("Funnel and bucket cleaned; mesh guard installed.",),
            action=ActionType.CREATE_WORK_ORDER,
            signatures=(Signature("rain_mm_h", Pattern.DROPS),),
        ),
    )
}
