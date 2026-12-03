# Troubleshooting: Battery cell failure

Applies to: VT-MNS24, VT-SOL120. Failure mode reference: FM-PWR-BATTERY-CELL.

## Symptoms

- Sudden battery voltage drop of more than one volt.
- Battery voltage collapsed overnight although charging input is normal.



## Diagnosis

Telemetry signature after onset:

- `battery_v`: drops

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Internal cell failure in the battery pack causing a sudden voltage drop.

## Corrective action

Recommended action: replace component (risk level HIGH).
This action requires approval according to the intervention policy.

1. Order the replacement part and plan a crew visit with the site manager.
2. Record the serial numbers of removed and installed parts in the work order.

## Field experience

Past resolutions recorded for this failure mode:

- Replaced the battery pack.
- Battery pack replaced under warranty.
