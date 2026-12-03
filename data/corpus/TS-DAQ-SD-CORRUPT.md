# Troubleshooting: SD card corruption

Applies to: NL-DAQ16, NL-DAQ8. Failure mode reference: FM-DAQ-SD-CORRUPT.

## Symptoms

- Logger reports storage write errors and intermittent data gaps.
- Missing records on several channels, storage error in logger events.

The device reports error code **E-331**.

## Diagnosis

Telemetry signature after onset:

- `all metrics`: stops

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Corrupted SD card after repeated power loss during write operations.

## Corrective action

Recommended action: replace component (risk level HIGH).
This action requires approval according to the intervention policy.

1. Order the replacement part and plan a crew visit with the site manager.
2. Record the serial numbers of removed and installed parts in the work order.

## Field experience

Past resolutions recorded for this failure mode:

- Replaced SD card with an industrial-grade card and restored configuration.
- SD card replaced on site; backlog data partially recovered.
