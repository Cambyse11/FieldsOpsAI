# Nordline Instruments NL-DAQ8 — 8-channel data logger: installation and operation manual

## 1 Overview

The NL-DAQ8 is a 8-channel data logger manufactured by Nordline Instruments. It belongs to
the daq equipment family of the monitoring network. Released
firmware versions: 3.1.4, 3.2.0.

## 2 Reported measurements

| Metric | Unit | Nominal | Kind |
|---|---|---|---|
| `supply_v` | V | 12.3 | gauge |
| `reboot_count` | count | 0 | counter |

Readings are published once per hour. A device that misses three consecutive readings is
shown as offline in the supervision platform.

## 3 Installation

Fix the logger inside a ventilated IP66 cabinet. Wire the 12 V supply from the site power system and connect the sensor channels using shielded cable.

## 4 Status codes

- **E-312**: watchdog reboot loop after firmware 3.2.0. See troubleshooting guide TS-DAQ-FW-WATCHDOG.
- **E-331**: sd card corruption. See troubleshooting guide TS-DAQ-SD-CORRUPT.

## 5 Maintenance

Inspect the installation every six months: clean external surfaces, check cable glands and
connectors for moisture, and compare readings with neighbouring instruments. Known failure
modes for this model: watchdog reboot loop after firmware 3.2.0, sd card corruption.
