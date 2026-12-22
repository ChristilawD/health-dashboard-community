#!/usr/bin/env python3
"""Build Health Dashboard data files from a Samsung Health export.

Usage:
    python3 tools/build_health_data.py --export <export.zip | export-folder>
                                       [--out data/]
                                       [--waist-file waist.json]
                                       [--manual-weights manual_weights.json]
                                       [--healthconnect-daily raw_daily.json]
                                       [--healthconnect-sleep raw_sleep.json]
                                       [--no-db]

The export is the ZIP (or extracted folder) produced by the Samsung Health
phone app: Settings -> Download personal data. See README.md for the full
walkthrough.

What it does:
- Reads the Samsung CSVs (heart rate, pedometer, sleep + stages, SpO2,
  respiratory rate, skin temperature, vitals.daily, vitality / training-load
  / heart-health scores, weight, exercise, glucose, stress).
- Aggregates to one row per calendar day and writes JSON files the
  dashboard reads: daily.json, weight.json, exercise.json, glucose.json,
  stress.json, waist.json, healthconnect.json, meta.json (+ health.db
  SQLite unless --no-db).
- Every dataset is OPTIONAL. If your export has no glucose, stress,
  vitals.daily, scores, etc., the corresponding output is empty/null and
  the dashboard hides or empties that panel instead of breaking. Missing
  datasets are listed as warnings in meta.json and printed at the end.

Data rules (learned from real exports; see meta.json "methods"):
- Timestamps are local wall time as stored in the export. Days with no
  data are unknown, not zero -> null in the output, never 0.
- Steps = MAX pedometer row per calendar day (multiple sources/devices
  report the same day); distance taken from that max-steps row.
- Sleep = SUMMED per calendar date (nights are often split into 2
  records); score/efficiency = mean of that night's records.
- Weight is stored in kg; lb = kg * 2.20462. BMI is blank in many
  exports, so it is computed from each weigh-in's recorded height.
- hr_night_mean = raw samples 02:00-05:00; it is BIASED (watch samples
  more during movement) and is NOT the resting baseline. The resting
  baseline is vitals.daily shr_average (sleeping HR) when present.
- Sleep-stage codes are validated against the sleep totals before use
  (40002 light, 40004 REM, 40001 awake, 40003 deep per Samsung's
  documented codes); if validation fails, stage columns are omitted.
- Training-load and heart-health total scores are empty/zero in some
  exports; values are passed through as-is.

Requires: Python 3.9+, pandas, numpy (see requirements.txt).
"""
import argparse
import csv
import glob
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
KG_TO_LB = 2.20462
INT_COLS = (
    "hr_min", "hr_max", "hr_median", "steps_max", "distance_m",
    "calories_active", "floors", "sleep_minutes", "sleep_light_min",
    "sleep_rem_min", "sleep_awake_min", "sleep_light_stage_min",
    "sleep_deep_min", "sleep_rem_stage_min", "spo2_min", "spo2_max",
    "heart_health_sleep_score", "heart_health_exercise_score",
    "heart_health_bmi_score",
)
DAILY_COLS = [
    "hr_mean", "hr_min", "hr_max", "hr_median", "hr_night_mean",
    "steps_max", "distance_m", "calories_active", "floors",
    "sleep_minutes", "sleep_score", "sleep_efficiency",
    "sleep_light_min", "sleep_rem_min",
    "sleep_awake_min", "sleep_light_stage_min", "sleep_deep_min",
    "sleep_rem_stage_min",
    "spo2_mean", "spo2_min", "spo2_max", "resp_rate_mean",
    "skin_temp_mean", "vitality_total", "training_load_acute",
    "training_load_chronic", "training_load_accumulated",
    "heart_health_sleep_score", "heart_health_exercise_score",
    "heart_health_bmi_score", "shr_average", "shrv_average",
    "spo2_average_vitals",
]


def find_export_root(path):
    """Accept a ZIP file or a folder; return (root_dir, cleanup_dir|None).

    Samsung exports nest the CSVs a few levels down
    (e.g. "Samsung Health/samsunghealth_<account>_<timestamp>/"), so we
    search recursively for the folder that actually contains the CSVs.
    """
    cleanup = None
    root = path
    if os.path.isfile(path) and path.lower().endswith(".zip"):
        cleanup = tempfile.mkdtemp(prefix="samsung-health-export-")
        with zipfile.ZipFile(path) as zf:
            zf.extractall(cleanup)
        root = cleanup
    if not os.path.isdir(root):
        raise SystemExit(f"Export path not found or not a folder/ZIP: {path}")
    hits = glob.glob(os.path.join(root, "**", "com.samsung*.csv"),
                     recursive=True)
    if not hits:
        raise SystemExit(
            "No Samsung Health CSVs (com.samsung*.csv) found under "
            f"{path}. Is this the extracted 'Download personal data' export?"
        )
    # The CSVs' common parent is the export root.
    return os.path.dirname(sorted(hits)[0]), cleanup


def load(name_glob, base):
    """Samsung CSV loader: line 1 metadata, line 2 header, utf-8-sig/BOM.
    Rows may have one extra trailing empty field; truncate/pad to header
    length. Dotted column names reduced to their last segment.
    Returns None when the dataset is absent from the export."""
    paths = sorted(glob.glob(os.path.join(base, "**", name_glob),
                             recursive=True))
    if not paths:
        return None
    with open(paths[0], encoding="utf-8-sig", newline="") as fh:
        rdr = csv.reader(fh)
        try:
            next(rdr)  # metadata line
            header = next(rdr)
        except StopIteration:
            return None
        short, seen = [], {}
        for c in header:
            s = c.split(".")[-1].strip()
            if s in seen:
                seen[s] += 1
                s = f"{s}__{seen[s]}"
            else:
                seen[s] = 0
            short.append(s)
        rows = []
        for row in rdr:
            if len(row) > len(short):
                row = row[: len(short)]
            elif len(row) < len(short):
                row = row + [""] * (len(short) - len(row))
            rows.append(row)
    if not rows:
        return None
    return pd.DataFrame(rows, columns=short)


def num(df, col):
    """Numeric column, all-NaN if the export lacks the column."""
    if col not in df.columns:
        return pd.Series([np.nan] * len(df), index=df.index, dtype=float)
    return pd.to_numeric(df[col], errors="coerce")


def dt(df, col):
    if col not in df.columns:
        return pd.Series([pd.NaT] * len(df), index=df.index)
    return pd.to_datetime(df[col], errors="coerce")


def rnd(v, n=1):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    return round(float(v), n)


def read_json_records(path):
    """Health Connect raw files: either a list or {"records": [...]}."""
    if not path or not os.path.exists(path):
        return []
    with open(path) as f:
        data = json.load(f)
    if isinstance(data, dict):
        return data.get("records", [])
    return data if isinstance(data, list) else []


def main():
    ap = argparse.ArgumentParser(
        description="Build dashboard data/ from a Samsung Health export.")
    ap.add_argument("--export", required=True,
                    help="Samsung Health export ZIP file or extracted folder")
    ap.add_argument("--out", default=os.path.join(PROJECT_ROOT, "data"),
                    help="output data directory (default: %(default)s)")
    ap.add_argument("--waist-file",
                    help="JSON list of {date, inches} or {date, cm} manual "
                         "waist measurements (default: keep existing "
                         "data/waist.json, else empty)")
    ap.add_argument("--manual-weights",
                    help="JSON list of {date, lb} or {date, kg} weigh-ins "
                         "to merge into weight.json")
    ap.add_argument("--healthconnect-daily",
                    help="optional Health Connect daily-metrics JSON "
                         "(list, or {\"records\": [...]})")
    ap.add_argument("--healthconnect-sleep",
                    help="optional Health Connect sleep-sessions JSON")
    ap.add_argument("--no-db", action="store_true",
                    help="skip writing the health.db SQLite copy")
    args = ap.parse_args()

    base, cleanup = find_export_root(args.export)
    out = args.out
    os.makedirs(out, exist_ok=True)
    counts, warnings = {}, []
    series = {}  # daily column name -> Series indexed by 'YYYY-MM-DD'

    def attach(s, col):
        if s is not None and len(s):
            series[col] = s

    def missing(label, key):
        counts[key] = 0
        warnings.append(f"No {label} data in this export; "
                        "that panel will be empty.")

    try:
        # ---------- HEART RATE (raw samples) ----------
        hr = load("com.samsung.shealth.tracker.heart_rate.*.csv", base)
        if hr is None:
            missing("heart-rate", "heart_rate_samples")
        else:
            hr["start_time"] = dt(hr, "start_time")
            hr["heart_rate"] = num(hr, "heart_rate")
            hr = hr.dropna(subset=["start_time", "heart_rate"])
            hr = hr[(hr["heart_rate"] >= 25) & (hr["heart_rate"] <= 220)]
            hr["d"] = hr["start_time"].dt.strftime("%Y-%m-%d")
            hr["hour"] = hr["start_time"].dt.hour
            g = hr.groupby("d")["heart_rate"]
            attach(g.mean().round(1), "hr_mean")
            attach(g.min(), "hr_min")
            attach(g.max(), "hr_max")
            attach(g.median(), "hr_median")
            night = hr[(hr["hour"] >= 2) & (hr["hour"] < 5)]
            attach(night.groupby("d")["heart_rate"].mean().round(1),
                   "hr_night_mean")
            counts["heart_rate_samples"] = int(len(hr))

        # ---------- STEPS / DISTANCE (pedometer max per day) ----------
        pd_ = load("com.samsung.shealth.tracker.pedometer_day_summary.*.csv",
                   base)
        if pd_ is None:
            missing("pedometer/steps", "pedometer_rows")
        else:
            pd_["day_time"] = dt(pd_, "day_time")
            pd_["step_count"] = num(pd_, "step_count")
            pd_["distance"] = num(pd_, "distance")
            pd_ = pd_.dropna(subset=["day_time", "step_count"])
            pd_["d"] = pd_["day_time"].dt.strftime("%Y-%m-%d")
            best = pd_.sort_values("step_count").groupby("d").tail(1)
            best = best.set_index("d")
            attach(best["step_count"], "steps_max")
            attach(best["distance"].round(0), "distance_m")
            counts["pedometer_rows"] = int(len(pd_))
            counts["pedometer_days"] = int(pd_["d"].nunique())

        # ---------- ACTIVE CALORIES (max per day) ----------
        cb = load("com.samsung.shealth.calories_burned.details.*.csv", base)
        if cb is None:
            missing("active-calorie", "calories_rows")
        else:
            cb["day_time"] = dt(cb, "day_time")
            cb["active_calorie"] = num(cb, "active_calorie")
            cb = cb.dropna(subset=["day_time", "active_calorie"])
            cb["d"] = cb["day_time"].dt.strftime("%Y-%m-%d")
            attach(cb.groupby("d")["active_calorie"].max().round(0),
                   "calories_active")
            counts["calories_rows"] = int(len(cb))

        # ---------- FLOORS (sum per day) ----------
        fl = load("com.samsung.health.floors_climbed.*.csv", base)
        if fl is None:
            missing("floors-climbed", "floors_rows")
        else:
            fl["start_time"] = dt(fl, "start_time")
            fl["floor"] = num(fl, "floor")
            fl = fl.dropna(subset=["start_time", "floor"])
            fl["d"] = fl["start_time"].dt.strftime("%Y-%m-%d")
            attach(fl.groupby("d")["floor"].sum(), "floors")
            counts["floors_rows"] = int(len(fl))

        # ---------- SLEEP (summed per night) + STAGES ----------
        sl = load("com.samsung.shealth.sleep.*.csv", base)
        stage_note = "No sleep-stage data in this export."
        stage_ok = False
        if sl is None:
            missing("sleep", "sleep_records")
            sl = pd.DataFrame(columns=["start_time", "datauuid", "d"])
        else:
            sl["start_time"] = dt(sl, "start_time")
            for c in ["sleep_duration", "sleep_score", "efficiency",
                      "total_light_duration", "total_rem_duration"]:
                sl[c] = num(sl, c)
            sl = sl.dropna(subset=["start_time"]).sort_values("start_time")
            sl["d"] = sl["start_time"].dt.strftime("%Y-%m-%d")
            sg = sl.groupby("d")
            attach(sg["sleep_duration"].sum().round(0), "sleep_minutes")
            attach(sg["sleep_score"].mean().round(1), "sleep_score")
            attach(sg["efficiency"].mean().round(1), "sleep_efficiency")
            attach(sg["total_light_duration"].sum().round(0),
                   "sleep_light_min")
            attach(sg["total_rem_duration"].sum().round(0), "sleep_rem_min")
            counts["sleep_records"] = int(len(sl))

            ss = load("com.samsung.health.sleep_stage.*.csv", base)
            if ss is None or "datauuid" not in sl.columns:
                missing("sleep-stage", "sleep_stage_rows")
            else:
                ss["start_time"] = dt(ss, "start_time")
                ss["end_time"] = dt(ss, "end_time")
                ss["dur_min"] = ((ss["end_time"] - ss["start_time"])
                                 .dt.total_seconds() / 60)
                ss = ss.dropna(subset=["start_time", "end_time", "dur_min"])
                ss = ss[(ss["dur_min"] > 0) & (ss["dur_min"] <= 180)]
                counts["sleep_stage_rows"] = int(len(ss))
                if len(ss) and "sleep_id" in ss.columns and "stage" in ss.columns:
                    piv = (ss.groupby(["sleep_id", "stage"])["dur_min"].sum()
                           .unstack(fill_value=0))
                    joined = piv.join(
                        sl.set_index("datauuid")[
                            ["sleep_duration", "total_light_duration",
                             "total_rem_duration"]], how="inner")
                    if {"40002", "40004"}.issubset(joined.columns) \
                            and len(joined) > 30:
                        r_light = joined["40002"].corr(
                            joined["total_light_duration"])
                        r_rem = joined["40004"].corr(
                            joined["total_rem_duration"])
                        complete = joined.dropna(
                            subset=["sleep_duration", "total_light_duration",
                                    "total_rem_duration"])
                        resid = (complete["sleep_duration"]
                                 - complete["total_light_duration"]
                                 - complete["total_rem_duration"])
                        other = complete[[c for c in ("40001", "40003")
                                          if c in joined]].sum(axis=1)
                        r_other = resid.corr(other) if len(complete) else 0
                        if r_light > 0.99 and r_rem > 0.99 and r_other > 0.99:
                            stage_ok = True
                            stage_note = (
                                "Validated: 40002=light (r=%.2f vs "
                                "total_light_duration), 40004=REM (r=%.2f vs "
                                "total_rem_duration), 40001+40003 (r=%.2f) "
                                "equals sleep_duration minus light minus "
                                "REM. 40001=awake / 40003=deep per Samsung's "
                                "documented stage codes (awake/deep split "
                                "by code, not independently verified)."
                                % (r_light, r_rem, r_other))
                    if stage_ok:
                        night_of = sl.set_index("datauuid")["d"].to_dict()
                        ss["night"] = ss["sleep_id"].map(night_of)
                        sg2 = (ss.dropna(subset=["night"])
                               .groupby(["night", "stage"])["dur_min"].sum()
                               .unstack(fill_value=0))
                        for code, col in (
                                ("40001", "sleep_awake_min"),
                                ("40002", "sleep_light_stage_min"),
                                ("40003", "sleep_deep_min"),
                                ("40004", "sleep_rem_stage_min")):
                            if code in sg2.columns:
                                attach(sg2[code].round(0), col)
                    else:
                        warnings.append(
                            "Sleep-stage codes could not be validated "
                            "against sleep totals; stage breakdown omitted.")
        counts["sleep_stage_validated"] = bool(stage_ok)

        # ---------- SpO2 (spot readings) ----------
        ox = load("com.samsung.shealth.tracker.oxygen_saturation.*.csv", base)
        if ox is None:
            missing("SpO2", "spo2_readings")
        else:
            ox["start_time"] = dt(ox, "start_time")
            ox["spo2"] = num(ox, "spo2")
            ox = ox.dropna(subset=["start_time", "spo2"])
            ox["d"] = ox["start_time"].dt.strftime("%Y-%m-%d")
            og = ox.groupby("d")["spo2"]
            attach(og.mean().round(1), "spo2_mean")
            attach(og.min(), "spo2_min")
            attach(og.max(), "spo2_max")
            counts["spo2_readings"] = int(len(ox))

        # ---------- RESPIRATORY RATE + SKIN TEMP (raw daily means) ----------
        rr = load("com.samsung.health.respiratory_rate.*.csv", base)
        if rr is None:
            missing("respiratory-rate", "resp_rate_rows")
        else:
            rr["start_time"] = dt(rr, "start_time")
            rr["average"] = num(rr, "average")
            rr = rr.dropna(subset=["start_time", "average"])
            rr["d"] = rr["start_time"].dt.strftime("%Y-%m-%d")
            attach(rr.groupby("d")["average"].mean().round(1),
                   "resp_rate_mean_raw")
            counts["resp_rate_rows"] = int(len(rr))

        st = load("com.samsung.health.skin_temperature.*.csv", base)
        if st is None:
            missing("skin-temperature", "skin_temp_rows")
        else:
            st["start_time"] = dt(st, "start_time")
            st["temperature"] = num(st, "temperature")
            st = st.dropna(subset=["start_time", "temperature"])
            st["d"] = st["start_time"].dt.strftime("%Y-%m-%d")
            attach(st.groupby("d")["temperature"].mean().round(1),
                   "skin_temp_mean_raw")
            counts["skin_temp_rows"] = int(len(st))

        # ---------- VITALS.DAILY (sleeping HR, HRV, ...) ----------
        vd = load("com.samsung.shealth.vitals.daily.*.csv", base)
        if vd is None:
            missing("vitals.daily (resting HR / HRV)", "vitals_daily_rows")
        else:
            vd["day_time"] = dt(vd, "day_time")
            for c in ["shr_average", "shrv_average", "spo2_average",
                      "respiratory_rate_average", "skin_temp_average"]:
                vd[c] = num(vd, c)
            vd = vd.dropna(subset=["day_time"]).sort_values("day_time")
            vd["d"] = vd["day_time"].dt.strftime("%Y-%m-%d")
            v = vd.set_index("d")
            attach(v["shr_average"].round(1), "shr_average")
            attach(v["shrv_average"].round(1), "shrv_average")
            attach(v["spo2_average"].round(1), "spo2_average_vitals")
            attach(v["respiratory_rate_average"].round(1), "resp_rate_vitals")
            attach(v["skin_temp_average"].round(1), "skin_temp_vitals")
            counts["vitals_daily_rows"] = int(len(vd))

        # ---------- VITALITY SCORE ----------
        vi = load("com.samsung.shealth.vitality_score.*.csv", base)
        if vi is None:
            missing("vitality-score", "vitality_rows")
        else:
            vi["day_time"] = dt(vi, "day_time")
            vi["total_score"] = num(vi, "total_score")
            vi = vi.dropna(subset=["day_time", "total_score"])
            vi["d"] = vi["day_time"].dt.strftime("%Y-%m-%d")
            attach(vi.set_index("d")["total_score"].round(1), "vitality_total")
            counts["vitality_rows"] = int(len(vi))

        # ---------- TRAINING LOAD ----------
        tl = load("com.samsung.shealth.training_load.daily.*.csv", base)
        if tl is None:
            missing("training-load", "training_load_rows")
            counts["training_load_nonzero"] = 0
        else:
            tl["time"] = dt(tl, "time")
            for c in ["acute_training_load", "chronic_training_load",
                      "accumulated_training_load"]:
                tl[c] = num(tl, c)
            tl = tl.dropna(subset=["time"]).sort_values("time")
            tl["d"] = tl["time"].dt.strftime("%Y-%m-%d")
            t = tl.set_index("d")
            attach(t["acute_training_load"].round(1), "training_load_acute")
            attach(t["chronic_training_load"].round(1),
                   "training_load_chronic")
            attach(t["accumulated_training_load"].round(1),
                   "training_load_accumulated")
            counts["training_load_rows"] = int(len(tl))
            counts["training_load_nonzero"] = int(
                ((tl["acute_training_load"] > 0)
                 | (tl["chronic_training_load"] > 0)).sum())

        # ---------- HEART HEALTH SCORE (sub-scores) ----------
        hh = load("com.samsung.shealth.heart_health_score.*.csv", base)
        if hh is None:
            missing("heart-health-score", "heart_health_rows")
        else:
            hh["day_time"] = dt(hh, "day_time")
            for c in ["exercise_score", "sleep_score",
                      "body_mass_index_score"]:
                hh[c] = num(hh, c)
            hh = hh.dropna(subset=["day_time"]).sort_values("day_time")
            hh["d"] = hh["day_time"].dt.strftime("%Y-%m-%d")
            h = hh.set_index("d")
            attach(h["sleep_score"], "heart_health_sleep_score")
            attach(h["exercise_score"], "heart_health_exercise_score")
            attach(h["body_mass_index_score"], "heart_health_bmi_score")
            counts["heart_health_rows"] = int(len(hh))

        # ---------- BUILD daily.json ----------
        # Prefer vitals.daily for resp rate / skin temp (daily aggregates);
        # fall back to raw-file daily means.
        for final, vitals, raw in (
                ("resp_rate_mean", "resp_rate_vitals", "resp_rate_mean_raw"),
                ("skin_temp_mean", "skin_temp_vitals", "skin_temp_mean_raw")):
            if vitals in series and raw in series:
                series[final] = series[vitals].combine_first(series[raw])
            elif vitals in series:
                series[final] = series[vitals]
            elif raw in series:
                series[final] = series[raw]
            series.pop(vitals, None)
            series.pop(raw, None)

        all_dates = sorted({d for s in series.values() for d in s.index
                            if isinstance(d, str)})
        if not all_dates:
            raise SystemExit("Export contained no usable dated records.")
        days = pd.date_range(all_dates[0], all_dates[-1], freq="D")
        daily = pd.DataFrame({"date_str": days.strftime("%Y-%m-%d")})
        for col in DAILY_COLS:
            daily[col] = (daily["date_str"].map(series[col])
                          if col in series else None)
        recs = []
        for r in daily.itertuples(index=False):
            d = dict(zip(daily.columns, r))
            rec = {"date": d.pop("date_str")}
            for k, v in d.items():
                if v is None or (isinstance(v, float) and np.isnan(v)):
                    rec[k] = None
                elif k in INT_COLS and float(v).is_integer():
                    rec[k] = int(v)
                else:
                    rec[k] = round(float(v), 1)
            recs.append(rec)
        with open(os.path.join(out, "daily.json"), "w") as f:
            json.dump(recs, f)
        counts["daily_days"] = len(recs)
        coverage = f"{all_dates[0]} to {all_dates[-1]}"

        # ---------- WEIGHT (+ optional manual weigh-ins) ----------
        wrecs = []
        w = load("com.samsung.health.weight.*.csv", base)
        if w is None:
            missing("weight", "weight_rows")
        else:
            w["start_time"] = dt(w, "start_time")
            w["weight"] = num(w, "weight")
            w["height"] = num(w, "height")
            w = w.dropna(subset=["start_time", "weight"])
            w = w.sort_values("start_time")
            for r in w.itertuples():
                bmi = None
                if not pd.isna(r.height) and r.height > 0:
                    bmi = round(float(r.weight)
                                / (float(r.height) / 100) ** 2, 1)
                wrecs.append({
                    "date": str(r.start_time.date()),
                    "datetime": str(r.start_time),
                    "kg": round(float(r.weight), 2),
                    "lb": round(float(r.weight) * KG_TO_LB, 1),
                    "bmi": bmi,
                    "bmi_computed": True,
                    "height_cm": (None if pd.isna(r.height)
                                  else float(r.height)),
                })
        if args.manual_weights:
            for m in read_json_records(args.manual_weights):
                kg = m.get("kg")
                if kg is None and m.get("lb") is not None:
                    kg = float(m["lb"]) / KG_TO_LB
                if kg is None or not m.get("date"):
                    continue
                wrecs.append({
                    "date": m["date"],
                    "datetime": m.get("datetime", m["date"] + " 08:00:00"),
                    "kg": round(float(kg), 2),
                    "lb": round(float(kg) * KG_TO_LB, 1),
                    "bmi": m.get("bmi"),
                    "bmi_computed": False,
                    "height_cm": m.get("height_cm"),
                    "manual": True,
                })
            wrecs.sort(key=lambda r: r["datetime"])
        with open(os.path.join(out, "weight.json"), "w") as f:
            json.dump(wrecs, f)
        counts["weight_rows"] = len(wrecs)

        # Flag same-day weigh-ins that differ implausibly (>5 kg apart).
        flagged = []
        by_day = {}
        for r in wrecs:
            by_day.setdefault(r["date"], []).append(r["kg"])
        for d, kgs in sorted(by_day.items()):
            if len(kgs) > 1 and max(kgs) - min(kgs) > 5:
                flagged.append(
                    f"Weight {d}: {len(kgs)} entries the same day spanning "
                    f"{min(kgs):.1f}–{max(kgs):.1f} kg — not credible as a "
                    "same-day change; both are plotted.")

        # ---------- EXERCISE ----------
        erecs = []
        ex = load("com.samsung.shealth.exercise.*.csv", base)
        if ex is None:
            missing("exercise", "exercise_rows")
        else:
            ex["start_time"] = dt(ex, "start_time")
            ex["duration"] = num(ex, "duration")
            ex["distance"] = num(ex, "distance")
            ex["calorie"] = num(ex, "calorie")
            ex["mean_heart_rate"] = num(ex, "mean_heart_rate")
            if "exercise_type" not in ex.columns:
                ex["exercise_type"] = ""
            ex = ex.dropna(subset=["start_time"]).sort_values("start_time")
            labels = {"1001": "Walking"}
            for r in ex.itertuples():
                code = str(r.exercise_type)
                erecs.append({
                    "date": str(r.start_time.date()),
                    "datetime": str(r.start_time),
                    "type_code": code,
                    "type_label": labels.get(code, "Type " + code),
                    "duration_min": (None if pd.isna(r.duration)
                                     else round(float(r.duration) / 60000, 1)),
                    "distance_m": rnd(r.distance, 0),
                    "calories": rnd(r.calorie, 0),
                    "mean_hr": (None if pd.isna(r.mean_heart_rate)
                                or r.mean_heart_rate == 0
                                else int(r.mean_heart_rate)),
                })
        with open(os.path.join(out, "exercise.json"), "w") as f:
            json.dump(erecs, f)
        counts["exercise_rows"] = len(erecs)

        # ---------- GLUCOSE ----------
        grecs = []
        bg = load("com.samsung.shealth.blood_glucose.*.csv", base)
        if bg is None:
            missing("blood-glucose", "glucose_rows")
        else:
            bg["start_time"] = dt(bg, "start_time")
            bg["glucose"] = num(bg, "glucose")
            bg = bg.dropna(subset=["start_time", "glucose"])
            bg = bg.sort_values("start_time")
            grecs = [{"date": str(r.start_time.date()),
                      "datetime": str(r.start_time),
                      "mmol_l": round(float(r.glucose), 1),
                      "mg_dl": round(float(r.glucose) * 18.018, 0)}
                     for r in bg.itertuples()]
        with open(os.path.join(out, "glucose.json"), "w") as f:
            json.dump(grecs, f)
        counts["glucose_rows"] = len(grecs)

        # ---------- STRESS ----------
        srecs = []
        st_ = load("com.samsung.shealth.stress.*.csv", base)
        if st_ is None:
            missing("stress", "stress_rows")
        else:
            st_["start_time"] = dt(st_, "start_time")
            st_["score"] = num(st_, "score")
            st_ = st_.dropna(subset=["start_time", "score"])
            st_ = st_.sort_values("start_time")
            srecs = [{"date": str(r.start_time.date()),
                      "datetime": str(r.start_time),
                      "score": round(float(r.score), 1)}
                     for r in st_.itertuples()]
        with open(os.path.join(out, "stress.json"), "w") as f:
            json.dump(srecs, f)
        counts["stress_rows"] = len(srecs)

        # ---------- WAIST (manual measurements, optional) ----------
        waist = []
        waist_src = args.waist_file or os.path.join(out, "waist.json")
        for m in read_json_records(waist_src):
            inches, cm = m.get("inches"), m.get("cm")
            if inches is None and cm is not None:
                inches = float(cm) / 2.54
            if cm is None and inches is not None:
                cm = float(inches) * 2.54
            if inches is None or not m.get("date"):
                continue
            waist.append({"date": m["date"],
                          "inches": round(float(inches), 1),
                          "cm": round(float(cm), 1)})
        waist.sort(key=lambda r: r["date"])
        with open(os.path.join(out, "waist.json"), "w") as f:
            json.dump(waist, f)
        counts["waist_rows"] = len(waist)

        # ---------- HEALTH CONNECT (optional snapshot) ----------
        hc_daily = read_json_records(args.healthconnect_daily)
        hc_sleep = read_json_records(args.healthconnect_sleep)
        hc = {
            "source": "Health Connect (via Android Health Connect)",
            "coverage": (f"{hc_daily[0].get('date')} to "
                         f"{hc_daily[-1].get('date')}"
                         if hc_daily else "no snapshot supplied"),
            "caveats": ([
                "Health Connect is a SEPARATE source. Its steps/HR are NOT "
                "merged into the Samsung export daily series.",
                "Basal energy in Health Connect is often a flat static "
                "estimate, not measured data — check before trusting it.",
            ] if hc_daily or hc_sleep else []),
            "daily": hc_daily,
            "sleep_sessions": hc_sleep,
        }
        with open(os.path.join(out, "healthconnect.json"), "w") as f:
            json.dump(hc, f)
        counts["healthconnect_daily_rows"] = len(hc_daily)
        counts["healthconnect_sleep_rows"] = len(hc_sleep)

        # ---------- META ----------
        meta = {
            "sample_data": False,
            "export_date": date.today().isoformat(),
            "coverage": coverage + " (Samsung Health export)",
            "generated": date.today().isoformat(),
            "row_counts": counts,
            "warnings": warnings,
            "methods": {
                "steps": "Max pedometer row per calendar day (multiple "
                         "sources/devices); distance from that row.",
                "sleep": "Summed per calendar date (nights often split "
                         "into 2 records); score/efficiency are means of "
                         "that night's records.",
                "sleep_stages": stage_note,
                "heart_rate_night": "Raw samples 02:00-05:00. BIASED "
                                    "(higher than all-day mean); use "
                                    "vitals.daily shr_average (sleeping HR) "
                                    "as the resting baseline.",
                "weight": "Stored in kg; lb = kg x 2.20462. BMI computed "
                          "from each weigh-in's recorded height when the "
                          "export leaves it blank.",
                "calories_active": "Max calories_burned.details "
                                   "active_calorie per day.",
                "floors": "Sum of floors_climbed events per day.",
                "missing": "Datasets absent from the export are empty/null, "
                           "never zero. See warnings.",
            },
            "implausible_flagged": flagged,
            "disclaimer": "Watch data are consumer-device estimates, not "
                          "clinical measurements.",
        }
        with open(os.path.join(out, "meta.json"), "w") as f:
            json.dump(meta, f, indent=2)

        # ---------- SQLITE (optional copy) ----------
        if not args.no_db:
            db_path = os.path.join(out, "health.db")
            if os.path.exists(db_path):
                os.remove(db_path)
            con = sqlite3.connect(db_path)
            pd.DataFrame(recs).to_sql("daily", con, index=False)
            for name, rows in (("weight", wrecs), ("exercise", erecs),
                               ("glucose", grecs), ("stress", srecs),
                               ("waist", waist),
                               ("healthconnect_daily", hc_daily),
                               ("healthconnect_sleep", hc_sleep)):
                if rows:
                    pd.DataFrame(rows).to_sql(name, con, index=False)
            con.commit()
            con.close()

        print(json.dumps(counts, indent=2))
        print("sleep stages validated:", stage_ok)
        for wmsg in warnings:
            print("WARNING:", wmsg)
        print("WROTE", out)
    finally:
        if cleanup:
            shutil.rmtree(cleanup, ignore_errors=True)


if __name__ == "__main__":
    main()
