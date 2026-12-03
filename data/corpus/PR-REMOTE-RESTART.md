# Procedure: remote restart of gateways and loggers

Applies to: LW-GW4G, LW-LR900, NL-DAQ8, NL-DAQ16. Risk level: MEDIUM.

## 1 When to use

A remote restart clears a hung process. It does not fix power, SIM or hardware problems;
check those first because a restart hides the evidence (counters and logs are reset).

## 2 Steps

1. Verify that no data download or configuration push is running.
2. Send the restart command from the supervision platform.
3. Wait for the heartbeat; a gateway normally reconnects within 5 minutes.
4. Confirm that devices behind the gateway resume transmission.

## 3 Limits

Do not restart a device more than twice in 24 hours. Repeated hangs indicate a firmware
defect: open a work order instead.
