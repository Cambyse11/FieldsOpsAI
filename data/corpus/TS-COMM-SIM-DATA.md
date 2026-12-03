# Troubleshooting: Cellular data plan exhausted or SIM rejected

Applies to: LW-GW4G. Failure mode reference: FM-COMM-SIM-DATA.

## Symptoms

- Gateway offline, signal strength normal before the loss.
- All devices behind the gateway stopped transmitting at the same time.

The device reports error code **E-217**.

## Diagnosis

Telemetry signature after onset:

- `all metrics`: stops

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

SIM data quota exhausted; network rejects the data session (PDP context).

## Corrective action

Recommended action: create work order (risk level LOW).
This action requires approval according to the intervention policy.

1. Create a work order describing the observation and the expected correction.
2. Attach the relevant telemetry plot to the work order.

## Field experience

Past resolutions recorded for this failure mode:

- Data plan upgraded with the carrier; gateway reconnected automatically.
- SIM replaced and APN configuration corrected.
