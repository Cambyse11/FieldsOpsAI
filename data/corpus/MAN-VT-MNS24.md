# Voltaris VT-MNS24 — Mains-backed 24 V UPS: installation and operation manual

## 1 Overview

The VT-MNS24 is a mains-backed 24 v ups manufactured by Voltaris. It belongs to
the power equipment family of the monitoring network. Released
firmware versions: 1.9.3.

## 2 Reported measurements

| Metric | Unit | Nominal | Kind |
|---|---|---|---|
| `battery_v` | V | 26.9 | gauge |
| `mains_v` | V | 230 | gauge |

Readings are published once per hour. A device that misses three consecutive readings is
shown as offline in the supervision platform.

## 3 Installation

Mount the enclosure on the mast at least 1.5 m above ground, facing away from prevailing rain. Connect the battery last and check polarity before closing the fuse.

## 4 Status codes

This model does not report numbered error codes; use telemetry trends instead.

## 5 Maintenance

Inspect the installation every six months: clean external surfaces, check cable glands and
connectors for moisture, and compare readings with neighbouring instruments. Known failure
modes for this model: battery cell failure, mains breaker trip.
