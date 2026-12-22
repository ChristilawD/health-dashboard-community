#!/usr/bin/env python3
"""Import Health Connect exporter JSON into data/healthconnect.json.

Health Connect has no server API; data leaves the phone via an exporter
app. This tool targets the open-source kas-cor/healthconnect-export app
(https://github.com/kas-cor/healthconnect-export), which writes one
health_YYYY-MM-DD.json file per day and can POST the same records to a
webhook wrapped in a {"messages": [...]} envelope. Each record looks
like (fields vary with the data types selected in the app):

    {
      "date": "2026-05-23",
      "steps": {"total_steps": 12453, "records_count": 480},
      "heart_rate": {"avg_bpm": 72.5, "min_bpm": 55, "max_bpm": 142,
                     "records_count": 18, "samples": [...]},
      "sleep": {"total_duration_minutes": 420,
                "sleep_stages": {"Deep sleep": 90, "Light sleep": 195,
                                 "REM sleep": 105, "Awake": 30},
                "records_count": 1},
      "metadata": {"app_version": "...", "export_timestamp": "...",
                   "timezone": "...", "source_device": "..."}
    }

The importer is deliberately tolerant: it accepts a folder of daily
files, a single daily file, a {"messages": [...]} webhook payload, or a
bare list of records, and maps several plausible field names for the
metrics the dashboard panel shows (steps, heart rate, distance, basal /
active / total energy, sleep stages). Unrecognized top-level sections
are reported once as warnings, never fatal. Partial days import what
they have; missing metrics stay null/absent, never zero.

Merge behavior: days are keyed by date. Importing a day replaces that
day's daily record and sleep aggregate; other days are untouched.
Re-importing the same files is idempotent. The output file is written
atomically (temp file + rename) so the dashboard never serves a
half-written healthconnect.json.

Usage:
    python3 tools/import_health_connect.py --in ~/healthconnect-inbox
    python3 tools/import_health_connect.py --in health_2026-05-23.json --out data
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

# Dashboard daily field -> candidate (section, key) locations in an
# exporter record, tried in order. Section None means top level.
FIELD_MAP = {
    "hr_average_bpm": [("heart_rate", "avg_bpm"), ("heart_rate", "average_bpm"),
                       ("heart_rate", "mean_bpm"), (None, "hr_average_bpm")],
    "hr_max_bpm": [("heart_rate", "max_bpm"), (None, "hr_max_bpm")],
    "step_count": [("steps", "total_steps"), ("steps", "steps"),
                   ("steps", "count"), (None, "step_count"), (None, "steps")],
    "distance_walking_running_meters": [
        ("distance", "total_meters"), ("distance", "meters"),
        ("distance", "distance_meters"), ("distance", "total_distance_meters"),
        (None, "distance_walking_running_meters"), (None, "distance_meters")],
    "basal_energy_burned_kcal": [
        ("basal_calories", "total_calories"), ("basal_calories", "calories"),
        ("basal_metabolic_rate", "kcal_per_day"),
        ("calories", "basal_calories"), ("calories", "basal_kcal"),
        (None, "basal_energy_burned_kcal")],
    "active_energy_burned_kcal": [
        ("active_calories", "total_calories"), ("active_calories", "calories"),
        ("calories", "active_calories"), ("calories", "active_kcal"),
        (None, "active_energy_burned_kcal")],
    "total_energy_burned_kcal": [
        ("calories", "total_calories"), ("calories", "calories"),
        ("total_calories", "total_calories"), ("total_calories", "calories"),
        (None, "total_energy_burned_kcal")],
}

KNOWN_SECTIONS = {
    "date", "metadata", "steps", "heart_rate", "sleep", "calories",
    "active_calories", "basal_calories", "basal_metabolic_rate",
    "distance", "floors_climbed", "weight", "body_fat", "blood_pressure",
    "blood_glucose", "oxygen_saturation", "body_temperature",
    "respiratory_rate", "hydration", "resting_heart_rate", "exercises",
    "nutrition", "speed", "menstruation",
}

STAGE_MAP = {
    "deep": "sleep_deep_duration_sec",
    "light": "sleep_core_duration_sec",
    "core": "sleep_core_duration_sec",
    "rem": "sleep_rem_duration_sec",
    "awake": "sleep_awake_duration_sec",
}

CAVEATS = [
    "Health Connect is a SEPARATE source. Its steps/HR are NOT merged "
    "into the Samsung export daily series.",
    "Imported from an exporter app; values depend on which apps write "
    "to Health Connect and which data types were granted.",
]


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _lookup(record, candidates):
    for section, key in candidates:
        if section is None:
            value = record.get(key)
        else:
            sec = record.get(section)
            value = sec.get(key) if isinstance(sec, dict) else None
        value = _num(value)
        if value is not None:
            return value
    return None


def convert_record(record, warnings):
    """One exporter DailyHealthRecord -> (daily dict, sleep dict|None)."""
    date = record.get("date")
    if not isinstance(date, str) or len(date) != 10:
        warnings.append(f"skipping record without a YYYY-MM-DD date: {date!r}")
        return None, None
    for key in record:
        if key not in KNOWN_SECTIONS:
            warnings.append(f"{date}: unrecognized section {key!r} ignored")
    daily = {"date": date}
    for field, candidates in FIELD_MAP.items():
        value = _lookup(record, candidates)
        if value is not None:
            daily[field] = value
    if len(daily) == 1:
        warnings.append(f"{date}: no dashboard metrics found in record")

    sleep = None
    sec = record.get("sleep")
    if isinstance(sec, dict):
        stages = sec.get("sleep_stages") or {}
        total_min = _num(sec.get("total_duration_minutes"))
        entry = {"date": date}
        if total_min is not None:
            entry["sleep_in_bed_duration_sec"] = total_min * 60
        if isinstance(stages, dict):
            for name, minutes in stages.items():
                minutes = _num(minutes)
                if minutes is None:
                    continue
                lowered = str(name).lower()
                for token, field in STAGE_MAP.items():
                    if token in lowered:
                        entry[field] = entry.get(field, 0) + minutes * 60
                        break
                else:
                    warnings.append(f"{date}: unrecognized sleep stage {name!r}")
        if len(entry) > 1:
            sleep = entry
    return daily, sleep


def extract_records(payload):
    """Accept messages-envelope, bare list, or single record."""
    if isinstance(payload, dict) and isinstance(payload.get("messages"), list):
        return payload["messages"]
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        return [payload]
    return []


def load_existing(out_dir):
    path = Path(out_dir) / "healthconnect.json"
    if path.exists():
        try:
            data = json.loads(path.read_text())
            if isinstance(data, dict):
                return data
        except (ValueError, OSError):
            pass
    return {"source": "Health Connect (exporter import)", "coverage": "",
            "caveats": list(CAVEATS), "daily": [], "sleep_sessions": []}


def import_records(records, out_dir):
    """Merge exporter records into <out_dir>/healthconnect.json.

    Returns (days_imported, warnings). Atomic write.
    """
    warnings = []
    data = load_existing(out_dir)
    daily_by_date = {r["date"]: r for r in data.get("daily", [])
                     if isinstance(r, dict) and r.get("date")}
    # Sleep aggregates are keyed by date; sessions with real start/end
    # times (from other producers) are preserved untouched.
    sleep_by_date = {}
    timed_sessions = []
    for s in data.get("sleep_sessions", []):
        if isinstance(s, dict) and s.get("date") and not s.get("start_datetime"):
            sleep_by_date[s["date"]] = s
        elif isinstance(s, dict):
            timed_sessions.append(s)

    imported = 0
    for record in records:
        if not isinstance(record, dict):
            warnings.append(f"skipping non-object record: {type(record).__name__}")
            continue
        daily, sleep = convert_record(record, warnings)
        if daily is None:
            continue
        daily_by_date[daily["date"]] = daily
        if sleep is not None:
            sleep_by_date[sleep["date"]] = sleep
        imported += 1

    daily_list = [daily_by_date[d] for d in sorted(daily_by_date)]
    sleep_list = timed_sessions + [sleep_by_date[d] for d in sorted(sleep_by_date)]
    data["daily"] = daily_list
    data["sleep_sessions"] = sleep_list
    if daily_list:
        data["coverage"] = f"{daily_list[0]['date']} to {daily_list[-1]['date']}"
    if not data.get("source"):
        data["source"] = "Health Connect (exporter import)"
    if not data.get("caveats"):
        data["caveats"] = list(CAVEATS)

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(out_path), prefix=".healthconnect-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=1)
            fh.write("\n")
        os.replace(tmp, out_path / "healthconnect.json")
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return imported, warnings


def collect_input_files(path):
    p = Path(path)
    if p.is_dir():
        return sorted(p.glob("*.json"))
    if p.is_file():
        return [p]
    return []


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--in", dest="inp", required=True,
                    help="folder of health_YYYY-MM-DD.json files, or one JSON file")
    ap.add_argument("--out", default="data",
                    help="dashboard data directory (default: data)")
    args = ap.parse_args(argv)

    files = collect_input_files(args.inp)
    if not files:
        print(f"ERROR: no JSON files found at {args.inp}", file=sys.stderr)
        return 1
    records, warnings = [], []
    for f in files:
        try:
            records.extend(extract_records(json.loads(f.read_text())))
        except (ValueError, OSError) as exc:
            warnings.append(f"{f.name}: could not parse ({exc})")
    imported, import_warnings = import_records(records, args.out)
    for w in warnings + import_warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    print(f"Imported {imported} day(s) from {len(files)} file(s) "
          f"into {args.out}/healthconnect.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
