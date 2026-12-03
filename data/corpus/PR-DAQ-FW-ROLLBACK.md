# Procedure: remote firmware rollback for Nordline data loggers

Applies to: NL-DAQ8, NL-DAQ16. Risk level: HIGH. Approval by an administrator is mandatory
before execution.

## 1 Preconditions

- The logger is reachable through its gateway at least intermittently.
- The target firmware image is the previous qualified release (for NL-DAQ8: 3.1.4).
- The site power supply is stable: a power loss during flashing can leave the unit
  unbootable and require a site visit.

## 2 Steps

1. Download the logger configuration backup from the supervision platform.
2. Upload the qualified firmware image and start the rollback from the maintenance console.
3. Wait for the automatic restart; do not send further commands for 10 minutes.
4. Rebuild the SD card index from the maintenance console.
5. Restore the configuration backup and check that all channels publish data.

## 3 Verification

Monitor the reboot counter for 24 hours. The rollback is successful when the counter is
stable and hourly readings are received on every channel.

## 4 Rollback failure

If the logger does not come back within 30 minutes, schedule a site visit to reflash it
locally with the service cable.
