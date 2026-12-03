# Troubleshooting: Watchdog reboot loop after firmware 3.2.0

Applies to: NL-DAQ8. Failure mode reference: FM-DAQ-FW-WATCHDOG.

## Symptoms

- Logger stopped sending data; reboot counter increasing since the firmware update.
- No data from the logger for several hours, supply voltage looks normal.
- Data gaps on all channels of the logger, other devices on the site are fine.

The device reports error code **E-312**.

## Diagnosis

Telemetry signature after onset:

- `reboot_count`: rises
- `all metrics`: stops

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Firmware 3.2.0 watchdog timer resets the logger when the SD card index exceeds the supported size; the unit reboots repeatedly and stops publishing data.

## Corrective action

Recommended action: firmware rollback (risk level HIGH).
This action requires approval according to the intervention policy.

1. Confirm the installed firmware version from the device status page.
2. Follow procedure PR-DAQ-FW-ROLLBACK; do not power-cycle during the transfer.
3. Observe the device for 24 hours and confirm the reboot counter is stable.

## Field experience

Past resolutions recorded for this failure mode:

- Rolled firmware back to 3.1.4 remotely and rebuilt the SD card index.
- Firmware rollback to 3.1.4; logger stable after 24 h observation.
