# Data format

The dashboard reads plain JSON from `data/`. Everything except
`daily.json` is optional: a missing file or empty list hides/empties the
corresponding panel. Dates are `YYYY-MM-DD`; missing values are `null`
(unknown), never zero.

## `daily.json` — one object per calendar day

| Field | Meaning |
|---|---|
| `date` | Calendar date |
| `hr_mean`, `hr_min`, `hr_max`, `hr_median` | All-day heart-rate sample stats (bpm) |
| `hr_night_mean` | Raw 02:00–05:00 mean (biased; reference only) |
| `shr_average` | Sleeping HR from vitals.daily (resting baseline) |
| `shrv_average` | HRV from vitals.daily (ms) |
| `steps_max`, `distance_m` | Max pedometer row that day; its distance |
| `calories_active`, `floors` | Active kcal (max row), floors climbed (sum) |
| `sleep_minutes`, `sleep_score`, `sleep_efficiency` | Summed per night; score/efficiency are means |
| `sleep_light_min`, `sleep_rem_min` | Totals from the sleep records |
| `sleep_awake_min`, `sleep_light_stage_min`, `sleep_deep_min`, `sleep_rem_stage_min` | Validated stage breakdown (absent/null if unvalidated) |
| `spo2_mean`, `spo2_min`, `spo2_max`, `spo2_average_vitals` | Blood oxygen (%) |
| `resp_rate_mean`, `skin_temp_mean` | Respiratory rate (/min), skin temp (°C) |
| `vitality_total` | Samsung vitality score |
| `training_load_acute`, `training_load_chronic`, `training_load_accumulated` | Training load (often all 0.0) |
| `heart_health_sleep_score`, `heart_health_exercise_score`, `heart_health_bmi_score` | Heart-health sub-scores |

## `weight.json` — list of weigh-ins

`{date, datetime, kg, lb, bmi, bmi_computed, height_cm}` — `bmi` may be
`null` when no height is recorded. Manual entries merged via
`--manual-weights` carry `"manual": true`.

## `waist.json` — manual measurements

`{date, inches, cm}` — both units always present after a build.

## `exercise.json` — sessions

`{date, datetime, type_code, type_label, duration_min, distance_m,
calories, mean_hr}` — nullable fields when the export lacks them.
Type `1001` is walking; other codes are shown as-is.

## `glucose.json` / `stress.json`

Glucose: `{date, datetime, mmol_l, mg_dl}`. Stress:
`{date, datetime, score}` (0–100).

## `healthconnect.json`

`{source, coverage, caveats[], daily[], sleep_sessions[]}` — daily
records use `date, hr_average_bpm, hr_max_bpm, step_count,
distance_walking_running_meters, basal_energy_burned_kcal,
active_energy_burned_kcal, total_energy_burned_kcal`; sleep sessions use
`start_datetime, end_datetime, sleep_in_bed_duration_sec,
sleep_core_duration_sec, sleep_deep_duration_sec, sleep_rem_duration_sec,
sleep_awake_duration_sec`. All fields optional per record.

Written by `tools/import_health_connect.py` (manually or via the
webhook receiver — see [health-connect.md](health-connect.md)) from
exporter daily JSON: `steps.total_steps` → `step_count`,
`heart_rate.avg_bpm/max_bpm` → `hr_average_bpm/hr_max_bpm`,
`distance.*meters` → `distance_walking_running_meters`,
`active_calories`/`basal_calories`/`calories` totals → the energy
fields, and `sleep.total_duration_minutes` + `sleep.sleep_stages`
(Deep/Light/REM/Awake minutes) → a sleep aggregate entry keyed by
`date` with `sleep_*_duration_sec` fields (no start/end times — the
exporter only provides daily aggregates). Imports merge by date and
are idempotent.

## `meta.json`

`{sample_data, export_date, coverage, generated, row_counts, warnings[],
methods{}, implausible_flagged[], disclaimer}` — drives the sample-data
banner, gaps panel, weight flags, and footer. `sample_data: true` is
only set by `tools/make_sample_data.py`.

## `health.db` (optional)

SQLite copy of the same tables, written by the pipeline for ad-hoc
queries. The web server denies `.db` downloads; `--no-db` skips it.
