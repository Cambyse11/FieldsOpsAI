# Terrasense TS-VW300 — Vibrating-wire piezometer: installation and operation manual

## 1 Overview

The TS-VW300 is a vibrating-wire piezometer manufactured by Terrasense. It belongs to
the sensor equipment family of the monitoring network. Released
firmware versions: 1.2.0.

## 2 Reported measurements

| Metric | Unit | Nominal | Kind |
|---|---|---|---|
| `pressure_kpa` | kPa | 148 | gauge |

Readings are published once per hour. A device that misses three consecutive readings is
shown as offline in the supervision platform.

## 3 Installation

Install the sensor according to the project drawing and record its zero reading before connecting it to the logger. Protect the cable run with conduit.

## 4 Status codes

This model does not report numbered error codes; use telemetry trends instead.

## 5 Maintenance

Inspect the installation every six months: clean external surfaces, check cable glands and
connectors for moisture, and compare readings with neighbouring instruments. Known failure
modes for this model: sensor calibration drift, water ingress in sensor connector.
