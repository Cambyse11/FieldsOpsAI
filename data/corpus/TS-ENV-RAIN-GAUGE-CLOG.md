# Troubleshooting: Clogged rain gauge funnel

Applies to: AL-WX10. Failure mode reference: FM-ENV-RAIN-GAUGE-CLOG.

## Symptoms

- Rain gauge reports zero while neighbouring stations record rainfall.
- Rainfall values much lower than the regional weather service.



## Diagnosis

Telemetry signature after onset:

- `rain_mm_h`: drops

Before concluding, compare with devices sharing the same power supply and gateway: if they
report normally, site-wide power and communication causes are unlikely.

## Probable cause

Debris clogged the tipping-bucket funnel; rainfall under-reported.

## Corrective action

Recommended action: create work order (risk level LOW).
This action requires approval according to the intervention policy.

1. Create a work order describing the observation and the expected correction.
2. Attach the relevant telemetry plot to the work order.

## Field experience

Past resolutions recorded for this failure mode:

- Funnel and bucket cleaned; mesh guard installed.
