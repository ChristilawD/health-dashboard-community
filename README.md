# Health Data Dashboard (Community Edition)

A self-hosted, single-page dashboard for your **Samsung Health** data:
period selector (3D / 7D / 30D / 90D / 12M / All + custom dates), KPI
cards, and charts for heart rate (including sleeping/resting HR), sleep
and sleep stages, steps, active calories, floors, weight, waist
(optional, manual), SpO₂, HRV, respiratory rate, skin temperature,
vitality / heart-health scores, exercise sessions, blood glucose, and
stress — plus an optional Health Connect panel and an honest
"gaps & caveats" panel that tells you what your export does *not* contain.

It ships with **generated sample data**, so it demos immediately. A small
Python pipeline converts your own Samsung Health export into the JSON the
page reads. No accounts, no cloud, no tracking, no CDN — Chart.js is
vendored locally.

![Health Data Dashboard showing sample data: KPI cards for resting HR, sleep, steps, weight, SpO₂ and HRV above a heart-rate chart](docs/images/dashboard-overview.jpg)

*The dashboard with its bundled sample data (90-day view, dark theme).*

> ## ⚠️ Privacy: LAN-only, no authentication
>
> This dashboard serves **personal health data with no login at all**.
> Anyone who can reach the page can read everything on it.
>
> - Run it on your **home LAN only** (or behind your own VPN/Tailscale).
> - **Never** port-forward it, put it on a public host, or expose it
>   through a tunnel.
> - Treat the `data/` folder like medical records: back it up privately,
>   and never commit your real data to a public git repo (see
>   [Updating your data](#updating-your-data) and `.gitignore`).
>
> Watch data are consumer-device estimates, **not clinical
> measurements**. This is a viewing tool, not medical advice.

---

## Quick start (sample data, 2 minutes)

- [ ] Clone or download this repo.
- [ ] Start it with Docker:

  ```bash
  docker compose up -d
  ```

- [ ] Open <http://localhost:8083> (or `http://<your-server>:8083`).

You should see the dashboard with a yellow **"Sample data"** banner and
three years of generated demo data. If port 8083 is taken, change the
left-hand port in `docker-compose.yml`.

No Docker? Any static file server works, e.g.:

```bash
python3 -m http.server 8083
```

(Opening `index.html` as a `file://` URL will *not* work — browsers block
the JSON fetches. Use a server.)

---

## Use your own Samsung Health data

### Step 1 — Export from Samsung Health (on your phone)

- [ ] Open the **Samsung Health** app.
- [ ] Tap **⋮ (menu) → Settings**.
- [ ] Tap **Download personal data** (wording varies slightly by app
      version; it may be under *Privacy*).
- [ ] Confirm the download. Samsung prepares a ZIP of CSV files; large
      histories can take a few minutes and may arrive as a download
      notification or a file in your **Downloads** folder.
- [ ] Copy the ZIP to the computer where you'll run the pipeline
      (USB, Nearby Share, your file-sync of choice — it's your health
      data, so prefer a private channel).

What you should have: one ZIP containing many CSVs named like
`com.samsung.shealth.tracker.heart_rate.<timestamp>.csv`,
`com.samsung.shealth.sleep.<timestamp>.csv`,
`com.samsung.health.weight.<timestamp>.csv`, etc., usually nested inside
a `Samsung Health/samsunghealth_<account>_<timestamp>/` folder. You do
**not** need to unzip or rename anything — the pipeline handles the ZIP
and the nesting.

> Don't see "Download personal data"? Make sure Samsung Health is up to
> date and you're signed in to your Samsung account. The same export is
> also available from your Samsung account's privacy/download pages on
> the web, but the in-app route is the one this pipeline is tested
> against.

### Step 2 — Install the pipeline's dependencies (once)

- [ ] Python 3.9 or newer.
- [ ] Install pandas + numpy (only the pipeline needs them; the
      dashboard itself is static HTML/JS):

  ```bash
  pip install -r requirements.txt
  # or, on Debian/Ubuntu: sudo apt install python3-pandas python3-numpy
  ```

### Step 3 — Build your data

- [ ] Run the pipeline, pointing it at your export ZIP (or the extracted
      folder — either works):

  ```bash
  python3 tools/build_health_data.py --export ~/Downloads/samsung-health-export.zip
  ```

- [ ] Read the output. It prints row counts per dataset and a
      `WARNING:` line for every dataset your export doesn't contain
      (that's normal — see [Troubleshooting](#troubleshooting)).
- [ ] Check `data/meta.json`: coverage dates, row counts, warnings, and
      the methods notes should describe *your* data. `sample_data`
      should now be `false`.

This overwrites the sample JSON in `data/` with yours. It also writes
`data/health.db`, a SQLite copy of the same data for your own queries
(the web server refuses to serve it; skip it with `--no-db`).

### Step 4 — Serve it

- [ ] `docker compose up -d` (or restart it if already running:
      `docker compose restart`).
- [ ] Open <http://localhost:8083>. The sample-data banner should be
      gone and the charts should show your data. Hard-refresh
      (Ctrl/Cmd+Shift+R) if you still see sample data.

### Optional extras

**Waist measurements** (manual tape measurements — Samsung Health has no
waist series): create `waist.json` as a list of
`{"date": "2026-01-05", "inches": 41.5}` (or `"cm"`), then rebuild with
`--waist-file waist.json`. Once `data/waist.json` exists, later rebuilds
keep it automatically.

**Manual weigh-ins** (e.g. from a bathroom scale you log elsewhere):
a JSON list of `{"date": "2026-01-05", "lb": 210.4}` (or `"kg"`), merged
in with `--manual-weights manual_weights.json`.

**Health Connect (automated, optional)** — shown as a separate panel,
never merged into the Samsung series. Health Connect has no server
API, so an exporter app on the phone pushes daily JSON to a small
receiver that imports it automatically: set it up once, then it stays
current hands-off. **Full step-by-step guide:
[docs/health-connect.md](docs/health-connect.md)** — install the
exporter, grant permissions, start the receiver
(`docker compose --profile healthconnect up -d`), connect the
webhook, verify. LAN only; never expose the receiver to the internet.

Manual alternative: `tools/import_health_connect.py --in <folder>`
imports exporter daily-JSON files (or a webhook payload) into
`data/healthconnect.json`, merging by date. The older
`--healthconnect-daily/--healthconnect-sleep` build flags still work
for pre-shaped JSON.

---

## Configuration

Edit `config.json` (no rebuild needed — refresh the page):

```json
{
  "displayName": "",
  "weightUnit": "lb",
  "waistUnit": "in",
  "baseline": {
    "enabled": false,
    "date": "",
    "label": "Baseline",
    "note": ""
  }
}
```

| Option | Meaning |
|---|---|
| `displayName` | Optional name shown in the title/subtitle. Leave `""` for none. |
| `weightUnit` | `"lb"` or `"kg"` for weight KPI/chart. |
| `waistUnit` | `"in"` or `"cm"` for the waist chart. |
| `baseline.enabled` | Show a baseline panel (e.g. before a medication, program, or surgery). |
| `baseline.date` | `YYYY-MM-DD`. The panel averages the 90 days ending on this date (resting HR, all-day HR, sleep, steps, latest weight). |
| `baseline.label` | Panel heading, e.g. `"Pre-program baseline"`. |
| `baseline.note` | Optional note under the numbers. Empty = a default explanation. |

---

## Updating your data

- [ ] Export again from Samsung Health (Step 1 above).
- [ ] Re-run the pipeline with the new ZIP (Step 3). Your
      `data/waist.json` is preserved; pass `--manual-weights` again if
      you use it.
- [ ] Refresh the page (restart the container only if you changed
      `index.html`, `config.json`, or `assets/`).

**Git warning:** the bundled *sample* `data/*.json` files are tracked in
git on purpose. `.gitignore` alone does not untrack them, so after you
build real data into `data/`, a careless `git add -A && git push` would
publish your health data. Before pushing a fork anywhere, either keep
your data in a separate folder (`--out /path/outside/repo` and mount
that), or untrack it once:

```bash
git rm -r --cached data/ && git commit -m "Stop tracking health data"
```

---

## Troubleshooting

**A chart/panel is empty.** Most likely your export doesn't contain that
dataset — availability depends on watch model, region, and Samsung
Health version. Check the `WARNING:` lines from the pipeline and the
dashboard's own "Gaps & caveats" panel. Common ones:

- *Resting HR / HRV empty* → no `vitals.daily` in the export (newer
  watches/features only). All-day HR still works.
- *Sleep stages empty* → no stage file, or the stage codes couldn't be
  validated against your sleep totals (the pipeline refuses to guess).
- *Glucose / stress / scores empty* → simply not in your export; those
  panels hide themselves.
- *Weight sparse* → that's your weigh-in history, faithfully plotted.
  Same-day entries differing by >5 kg are flagged in `meta.json`.

**"Could not load data: data/daily.json → 404"** → you haven't built
data yet, or you're opening the page via `file://`. Run the pipeline
(Step 3) and serve over HTTP.

**Pipeline says "No Samsung Health CSVs found"** → the ZIP/folder isn't
a Samsung Health personal-data export, or it's a partial download.
Re-export and check the ZIP contains `com.samsung*.csv` files.

**Still seeing sample data after building** → hard-refresh; if the
banner persists, confirm `data/meta.json` has `"sample_data": false`
and that Docker is mounting this repo's `data/` (not a stale copy).

**Dates look shifted** → timestamps are taken as local wall time exactly
as stored in the export; the pipeline does no timezone conversion, by
design.

---

## How it works / project layout

```text
index.html                  Page markup (sections hide when data is absent)
config.json                 Display name, units, optional baseline panel
assets/
  chart.umd.min.js          Chart.js 4.4.1, vendored (MIT, see LICENSE)
  css/dashboard.css         Light/dark theme
  js/dashboard.js           Loading, KPIs, charts, period filtering
  favicon.svg
data/                       JSON the page reads (sample data bundled;
                            replaced by your build — see git warning)
tools/
  build_health_data.py      Samsung Health export -> data/*.json (+SQLite)
  make_sample_data.py       Regenerate the synthetic sample data
docker-compose.yml          nginx:alpine, port 8083, read-only mounts
nginx.conf                  Static serving; .db downloads denied
requirements.txt            Pipeline-only Python deps (pandas, numpy)
docs/data-format.md         JSON schemas, for tinkerers
```

Data rules worth knowing (also recorded in `data/meta.json` after each
build): missing days are `null` (unknown), never zero; steps are the
max pedometer row per day; sleep is summed per night; the raw
02:00–05:00 heart-rate average is biased and shown for reference only —
sleeping HR from `vitals.daily` is the resting baseline; sleep-stage
codes are validated against sleep totals before they're trusted.

Regenerate sample data any time (e.g. to restore the demo):

```bash
python3 tools/make_sample_data.py            # --days / --seed optional
```

## License

MIT — see [LICENSE](LICENSE). Chart.js is vendored unmodified under its
own MIT license (attribution in LICENSE).
