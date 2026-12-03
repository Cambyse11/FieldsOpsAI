# Troubleshooting: Antenna cable degradation

Applies to: LW-GW4G, LW-LR900. Failure mode reference: FM-COMM-ANTENNA.

## Symptoms

- Signal strength decreasing over several days, packet losses increasing.
- Intermittent communication with frequent reconnections.



## Diagnosis

Telemetry signature after onset:

- `rssi_dbm`: declines
- `packets_tx`: declines

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Water ingress in the antenna connector degrading the RF signal.

## Corrective action

Recommended action: replace component (risk level HIGH).
This action requires approval according to the intervention policy.

1. Order the replacement part and plan a crew visit with the site manager.
2. Record the serial numbers of removed and installed parts in the work order.

## Field experience

Past resolutions recorded for this failure mode:

- Replaced antenna cable and sealed connector with self-amalgamating tape.
- Antenna and connector replaced.
