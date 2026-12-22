#!/usr/bin/env python3
"""Generate realistic SYNTHETIC sample data for the Health Dashboard.

Usage:
    python3 tools/make_sample_data.py [--out data/] [--days 1095] [--seed 42]

Writes the exact JSON schemas the dashboard expects (daily, weight, waist,
exercise, glucose, stress, healthconnect, meta) with meta.sample_data=true,
so the dashboard shows its "Sample data" banner. The bundled data/ in this
repo was produced by this script. No real person's data is involved:
values are drawn from seeded random walks with weekly/seasonal patterns,
gradual improvement trends, and realistic gaps (missing days are null,
never zero).

Standard library only — no pandas needed.
"""
import argparse
import json
import math
import os
import random
from datetime import date, datetime, time, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=os.path.join(PROJECT_ROOT, "data"),
                    help="output data directory (default: %(default)s)")
    ap.add_argument("--days", type=int, default=1095,
                    help="days of daily data to generate (default 1095)")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    os.makedirs(args.out, exist_ok=True)

    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=args.days - 1)

    daily = []
    weight_kg = 96.0
    for i in range(args.days):
        d = start + timedelta(days=i)
        frac = i / max(1, args.days - 1)          # 0 -> 1 over the span
        dow = d.weekday()                          # 0=Mon
        weekend = dow >= 5
        seasonal = math.sin((d.timetuple().tm_yday / 365.0) * 2 * math.pi)
        # ~6% of days the watch wasn't worn: everything unknown (null).
        worn = rng.random() > 0.06
        # vitals.daily / scores only exist for the most recent ~150 days,
        # mirroring real exports where newer features have short coverage.
        recent = i >= args.days - 150
        rec = {"date": d.isoformat()}
        if not worn:
            for col in (
                "hr_mean", "hr_min", "hr_max", "hr_median", "hr_night_mean",
                "steps_max", "distance_m", "calories_active", "floors",
                "sleep_minutes", "sleep_score", "sleep_efficiency",
                "sleep_light_min", "sleep_rem_min", "sleep_awake_min",
                "sleep_light_stage_min", "sleep_deep_min",
                "sleep_rem_stage_min", "spo2_mean", "spo2_min", "spo2_max",
                "resp_rate_mean", "skin_temp_mean", "vitality_total",
                "training_load_acute", "training_load_chronic",
                "training_load_accumulated", "heart_health_sleep_score",
                "heart_health_exercise_score", "heart_health_bmi_score",
                "shr_average", "shrv_average", "spo2_average_vitals",
            ):
                rec[col] = None
            daily.append(rec)
            continue

        resting = 68 - 5 * frac + rng.gauss(0, 1.6) + (1.2 if weekend else 0)
        hr_mean = resting + 13 + rng.gauss(0, 2.2)
        steps = int(clamp(rng.gauss(6200 + 2600 * frac
                                    + (1400 if weekend else 0)
                                    + 500 * seasonal, 1900), 400, 21000))
        sleep_min = int(clamp(rng.gauss(385 + 35 * frac
                                        + (35 if weekend else 0), 48),
                              210, 600))
        light = int(sleep_min * rng.uniform(0.48, 0.56))
        rem = int(sleep_min * rng.uniform(0.17, 0.23))
        deep = int(sleep_min * rng.uniform(0.12, 0.19))
        awake = max(4, sleep_min - light - rem - deep)
        spo2 = clamp(rng.gauss(95.6 + 0.7 * frac, 0.9), 90, 99)
        rec.update({
            "hr_mean": round(hr_mean, 1),
            "hr_min": int(clamp(resting - rng.uniform(4, 10), 38, 90)),
            "hr_max": int(clamp(hr_mean + rng.uniform(28, 62), 90, 185)),
            "hr_median": int(round(hr_mean - rng.uniform(2, 6))),
            "hr_night_mean": round(resting + rng.uniform(2, 7), 1),
            "steps_max": steps,
            "distance_m": int(steps * rng.uniform(0.68, 0.78)),
            "calories_active": int(clamp(steps * 0.045
                                         + rng.gauss(60, 45), 40, 1100)),
            "floors": int(clamp(rng.gauss(6 + 3 * frac, 4), 0, 38)),
            "sleep_minutes": sleep_min,
            "sleep_score": round(clamp(62 + (sleep_min - 360) / 9
                                       + rng.gauss(0, 6), 35, 98), 1),
            "sleep_efficiency": round(clamp(rng.gauss(88 + 3 * frac, 3.5),
                                            70, 99), 1),
            "sleep_light_min": light,
            "sleep_rem_min": rem,
            "sleep_awake_min": awake,
            "sleep_light_stage_min": light,
            "sleep_deep_min": deep,
            "sleep_rem_stage_min": rem,
            "spo2_mean": round(spo2, 1),
            "spo2_min": int(clamp(spo2 - rng.uniform(2, 6), 84, 97)),
            "spo2_max": int(clamp(spo2 + rng.uniform(1, 3), 93, 100)),
            "resp_rate_mean": round(clamp(rng.gauss(15.6 - 0.7 * frac, 0.8),
                                          11, 21), 1),
            "skin_temp_mean": round(33.4 + 0.5 * seasonal
                                    + rng.gauss(0, 0.35), 1),
            "vitality_total": (round(clamp(58 + 18 * frac
                                           + rng.gauss(0, 5), 25, 97), 1)
                               if i >= args.days - 540 else None),
            "training_load_acute": 0.0 if recent else None,
            "training_load_chronic": 0.0 if recent else None,
            "training_load_accumulated": 0.0 if recent else None,
            "heart_health_sleep_score": (int(clamp(rng.gauss(66 + 10 * frac, 8), 30, 98)) if recent else None),
            "heart_health_exercise_score": (int(clamp(rng.gauss(6 + 5 * frac, 3), 0, 20)) if recent else None),
            "heart_health_bmi_score": (int(clamp(rng.gauss(58 + 12 * frac, 5), 30, 95)) if recent else None),
            "shr_average": round(resting, 1) if recent else None,
            "shrv_average": (round(clamp(rng.gauss(34 + 9 * frac, 6), 12, 85), 1) if recent else None),
            "spo2_average_vitals": round(spo2, 1) if recent else None,
        })
        daily.append(rec)

    # Weight: roughly monthly weigh-ins, gentle downward trend.
    weight = []
    d = start
    while d <= end:
        frac = (d - start).days / max(1, args.days - 1)
        kg = 96.0 - 8.5 * frac + rng.gauss(0, 0.55)
        height_cm = 178.0
        weight.append({
            "date": d.isoformat(),
            "datetime": d.isoformat() + " 07:30:00",
            "kg": round(kg, 2),
            "lb": round(kg * 2.20462, 1),
            "bmi": round(kg / (height_cm / 100) ** 2, 1),
            "bmi_computed": True,
            "height_cm": height_cm,
        })
        d += timedelta(days=rng.randint(21, 40))

    # Waist: weekly for the last ~6 months.
    waist = []
    d = end - timedelta(days=182)
    while d <= end:
        frac = (d - (end - timedelta(days=182))).days / 182
        inches = 43.5 - 2.6 * frac + rng.gauss(0, 0.22)
        waist.append({"date": d.isoformat(),
                      "inches": round(inches, 1),
                      "cm": round(inches * 2.54, 1)})
        d += timedelta(days=7)

    # Exercise: walks a few times a week, occasional other types.
    exercise = []
    d = start
    while d <= end:
        if rng.random() < 0.42:
            code = "1001" if rng.random() < 0.85 else rng.choice(
                ["1002", "11007", "13001"])
            dur = rng.uniform(18, 75)
            exercise.append({
                "date": d.isoformat(),
                "datetime": d.isoformat() + " 17:45:00",
                "type_code": code,
                "type_label": "Walking" if code == "1001" else "Type " + code,
                "duration_min": round(dur, 1),
                "distance_m": int(dur * rng.uniform(62, 88)),
                "calories": int(dur * rng.uniform(3.4, 5.2)),
                "mean_hr": int(rng.gauss(104, 9)),
            })
        d += timedelta(days=1)

    # Glucose: one short burst a few months ago (mirrors sparse real data).
    glucose = []
    g0 = end - timedelta(days=210)
    for i in range(24):
        gd = datetime.combine(g0 + timedelta(days=i // 2), time(rng.randint(6, 21), rng.randint(0, 59)))
        mmol = clamp(rng.gauss(6.4, 0.9), 4.2, 10.5)
        glucose.append({
            "date": gd.date().isoformat(),
            "datetime": gd.strftime("%Y-%m-%d %H:%M:%S"),
            "mmol_l": round(mmol, 1),
            "mg_dl": round(mmol * 18.018, 0),
        })

    # Stress: sparse readings over the whole span.
    stress = []
    d = start
    while d <= end:
        if rng.random() < 0.05:
            stress.append({
                "date": d.isoformat(),
                "datetime": d.isoformat() + " 12:15:00",
                "score": round(clamp(rng.gauss(38, 14), 4, 92), 1),
            })
        d += timedelta(days=1)

    # Health Connect: last 9 days snapshot.
    hc_daily = []
    for i in range(9):
        d = end - timedelta(days=8 - i)
        steps = int(rng.gauss(7800, 1600))
        hc_daily.append({
            "date": d.isoformat(),
            "hr_average_bpm": round(rng.gauss(74, 3), 1),
            "hr_max_bpm": int(rng.gauss(128, 12)),
            "step_count": steps,
            "distance_walking_running_meters": int(steps * 0.72),
            "basal_energy_burned_kcal": 1720.0,
            "active_energy_burned_kcal": round(rng.gauss(380, 90), 1),
            "total_energy_burned_kcal": round(1720 + rng.gauss(380, 90), 1),
        })
    hc = {
        "source": "Health Connect (sample snapshot)",
        "coverage": f"{hc_daily[0]['date']} to {hc_daily[-1]['date']}",
        "caveats": [
            "Sample data: this Health Connect snapshot is synthetic.",
            "Health Connect is a SEPARATE source. Its steps/HR are NOT "
            "merged into the Samsung export daily series.",
            "Basal energy here is a flat value — in real Health Connect "
            "data it is often a static estimate, not measured.",
        ],
        "daily": hc_daily,
        "sleep_sessions": [{
            "start_datetime": (end - timedelta(days=1)).isoformat() + " 23:12:00",
            "end_datetime": end.isoformat() + " 06:48:00",
            "sleep_in_bed_duration_sec": 27360,
            "sleep_core_duration_sec": 14400,
            "sleep_deep_duration_sec": 5400,
            "sleep_rem_duration_sec": 6300,
            "sleep_awake_duration_sec": 1260,
        }],
    }

    meta = {
        "sample_data": True,
        "export_date": None,
        "coverage": f"{start.isoformat()} to {end.isoformat()} (sample data)",
        "generated": date.today().isoformat(),
        "row_counts": {
            "daily_days": len(daily),
            "weight_rows": len(weight),
            "waist_rows": len(waist),
            "exercise_rows": len(exercise),
            "glucose_rows": len(glucose),
            "stress_rows": len(stress),
            "healthconnect_daily_rows": len(hc_daily),
        },
        "warnings": ["This is generated sample data (seed "
                     f"{args.seed}); replace it with your own export."],
        "methods": {
            "sleep_stages": "Sample data: stage minutes are generated "
                            "splits of total sleep.",
            "missing": "Sample data includes unworn-watch days as null.",
        },
        "implausible_flagged": [],
        "disclaimer": "Sample data — not real health records. Watch data "
                      "are consumer-device estimates, not clinical "
                      "measurements.",
    }

    for name, payload in (("daily", daily), ("weight", weight),
                          ("waist", waist), ("exercise", exercise),
                          ("glucose", glucose), ("stress", stress),
                          ("healthconnect", hc), ("meta", meta)):
        with open(os.path.join(args.out, name + ".json"), "w") as f:
            json.dump(payload, f, indent=2 if name == "meta" else None)
    print(f"Wrote sample data ({len(daily)} days, seed {args.seed}) to "
          f"{args.out}")


if __name__ == "__main__":
    main()
