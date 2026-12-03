# Troubleshooting: Mains breaker trip

Applies to: VT-MNS24. Failure mode reference: FM-PWR-MAINS-BREAKER.

## Symptoms

- Mains voltage at zero, UPS on battery.
- Power interruption alarm, site running on backup battery.



## Diagnosis

Telemetry signature after onset:

- `mains_v`: drops
- `battery_v`: declines

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Residual-current breaker tripped on site supply; UPS running on battery.

## Corrective action

Recommended action: schedule site visit (risk level MEDIUM).
This action requires approval according to the intervention policy.

1. Agree access with the site manager and check weather conditions.
2. Bring spare fuses, a multimeter and cleaning material.

## Field experience

Past resolutions recorded for this failure mode:

- Breaker reset by site staff after insulation check.
- Faulty extension cable removed, breaker reset.
