# Terrasense TS-TL50 — Biaxial tiltmeter: installation and operation manual

## 1 Overview

The TS-TL50 is a biaxial tiltmeter manufactured by Terrasense. It belongs to
the sensor equipment family of the monitoring network. Released
firmware versions: 2.0.1.

## 2 Reported measurements

| Metric | Unit | Nominal | Kind |
|---|---|---|---|
| `tilt_mrad` | mrad | 0.42 | gauge |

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
