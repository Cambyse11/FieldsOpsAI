# Troubleshooting: Battery depletion due to solar panel soiling

Applies to: VT-SOL120. Failure mode reference: FM-PWR-SOLAR-SOILING.

## Symptoms

- Battery voltage decreasing day after day, solar input lower than usual.
- Low battery alarm on the power kit, devices on site may shut down soon.



## Diagnosis

Telemetry signature after onset:

- `battery_v`: declines
- `solar_w`: drops

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Dust and debris on the solar panel reduced charging below consumption; the battery discharged progressively until the low-voltage cut-off.

## Corrective action

Recommended action: schedule site visit (risk level MEDIUM).
This action requires approval according to the intervention policy.

1. Agree access with the site manager and check weather conditions.
2. Bring spare fuses, a multimeter and cleaning material.

## Field experience

Past resolutions recorded for this failure mode:

- Cleaned the solar panel and recharged the battery; added to cleaning schedule.
- Panel cleaned, battery voltage back to nominal within 48 h.
