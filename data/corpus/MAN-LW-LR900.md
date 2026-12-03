# Linkwave LW-LR900 — LoRa radio gateway: installation and operation manual

## 1 Overview

The LW-LR900 is a lora radio gateway manufactured by Linkwave. It belongs to
the comms equipment family of the monitoring network. Released
firmware versions: 3.0.7.

## 2 Reported measurements

| Metric | Unit | Nominal | Kind |
|---|---|---|---|
| `rssi_dbm` | dBm | -95 | gauge |
| `packets_tx` | count | 90 | gauge |

Readings are published once per hour. A device that misses three consecutive readings is
shown as offline in the supervision platform.

## 3 Installation

Install the antenna vertically with a clear line of sight. Use the supplied N-type connector and seal every outdoor RF joint against water ingress.

## 4 Status codes

This model does not report numbered error codes; use telemetry trends instead.

## 5 Maintenance

Inspect the installation every six months: clean external surfaces, check cable glands and
connectors for moisture, and compare readings with neighbouring instruments. Known failure
modes for this model: antenna cable degradation, gateway software hang.
