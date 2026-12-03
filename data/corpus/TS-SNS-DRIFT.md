# Troubleshooting: Sensor calibration drift

Applies to: TS-TL50, TS-VB200, TS-VW300. Failure mode reference: FM-SNS-DRIFT.

## Symptoms

- Readings slowly diverging from neighbouring sensors without physical cause.
- Measured values trending upward with no correlated site activity.



## Diagnosis

Telemetry signature after onset:

- `all metrics`: drifts

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Progressive calibration drift of the sensing element beyond tolerance.

## Corrective action

Recommended action: create work order (risk level LOW).
This action requires approval according to the intervention policy.

1. Create a work order describing the observation and the expected correction.
2. Attach the relevant telemetry plot to the work order.

## Field experience

Past resolutions recorded for this failure mode:

- Sensor recalibrated against reference; offset corrected in configuration.
- Sensor replaced; drift confirmed in laboratory check.
