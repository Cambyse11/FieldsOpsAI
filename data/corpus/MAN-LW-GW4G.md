# Linkwave LW-GW4G — 4G cellular gateway: installation and operation manual

## 1 Overview

The LW-GW4G is a 4g cellular gateway manufactured by Linkwave. It belongs to
the comms equipment family of the monitoring network. Released
firmware versions: 5.1.0, 5.2.2.

## 2 Reported measurements

| Metric | Unit | Nominal | Kind |
|---|---|---|---|
| `rssi_dbm` | dBm | -78 | gauge |
| `packets_tx` | count | 120 | gauge |

Readings are published once per hour. A device that misses three consecutive readings is
shown as offline in the supervision platform.

## 3 Installation

Install the antenna vertically with a clear line of sight. Use the supplied N-type connector and seal every outdoor RF joint against water ingress.

## 4 Status codes

- **E-217**: cellular data plan exhausted or sim rejected. See troubleshooting guide TS-COMM-SIM-DATA.

## 5 Maintenance

Inspect the installation every six months: clean external surfaces, check cable glands and
connectors for moisture, and compare readings with neighbouring instruments. Known failure
modes for this model: cellular data plan exhausted or sim rejected, antenna cable degradation, gateway software hang.
