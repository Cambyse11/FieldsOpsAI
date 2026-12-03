# Troubleshooting: Gateway software hang

Applies to: LW-GW4G, LW-LR900. Failure mode reference: FM-COMM-GATEWAY-HANG.

## Symptoms

- Gateway reachable intermittently but no data forwarded.
- Data stopped from all devices on the site, gateway heartbeat irregular.



## Diagnosis

Telemetry signature after onset:

- `packets_tx`: drops

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Gateway process hung after a memory leak; no traffic forwarded.

## Corrective action

Recommended action: remote restart (risk level MEDIUM).
This action requires approval according to the intervention policy.

1. Check that no data download or configuration push is in progress.
2. Follow procedure PR-REMOTE-RESTART and wait for the heartbeat to resume.

## Field experience

Past resolutions recorded for this failure mode:

- Remote restart of the gateway restored traffic.
