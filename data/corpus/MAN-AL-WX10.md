# Aerolog AL-WX10 — Compact weather station: installation and operation manual

## 1 Overview

The AL-WX10 is a compact weather station manufactured by Aerolog. It belongs to
the environmental equipment family of the monitoring network. Released
firmware versions: 6.3.1.

## 2 Reported measurements

| Metric | Unit | Nominal | Kind |
|---|---|---|---|
| `air_temp_c` | degC | 11.5 | gauge |
| `rain_mm_h` | mm/h | 0.2 | gauge |

Readings are published once per hour. A device that misses three consecutive readings is
shown as offline in the supervision platform.

## 3 Installation

Mount the station on a stable pole away from walls and trees. Keep the instrument head level and orient the reference mark to true north.

## 4 Status codes

This model does not report numbered error codes; use telemetry trends instead.

## 5 Maintenance

Inspect the installation every six months: clean external surfaces, check cable glands and
connectors for moisture, and compare readings with neighbouring instruments. Known failure
modes for this model: clogged rain gauge funnel.
