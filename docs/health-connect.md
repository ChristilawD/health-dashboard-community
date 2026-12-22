# Health Connect: automated setup guide

This guide connects your Android phone's **Health Connect** data to the
dashboard's Health Connect panel, hands-off: the phone exports on a
schedule, a small receiver on your home server imports each delivery
automatically, and the panel stays current with zero manual steps.

> **⚠️ Privacy first.** Health data is sensitive. The dashboard and the
> receiver in this guide have **no login** — the receiver's only check
> is a bearer token. Run both **on your home LAN only** (or reachable
> only through your own VPN/Tailscale). **Never port-forward** ports
> 8083 or 8890, and never put them on a public hostname.

## How it works

```
Phone (Health Connect)
  └─ exporter app, scheduled ──POST JSON + bearer token──▶ receiver (port 8890)
                                                              ├─ saves raw day JSON to healthconnect-inbox/
                                                              └─ imports into data/healthconnect.json
Dashboard (nginx, port 8083) ──serves data/ read-only──▶ your browser
```

Health Connect itself has no server/cloud API — only apps on the phone
can read it, with your permission. That's why an exporter app is
involved. This guide uses the open-source
[kas-cor/healthconnect-export](https://github.com/kas-cor/healthconnect-export)
app: it writes one `health_YYYY-MM-DD.json` per day and can POST the
same records to a webhook on a schedule (daily, weekly, or every
2 hours), with catch-up for missed days.

## Prerequisites

- [ ] Android phone, **Android 14 or newer** recommended (Health
      Connect is built in; on Android 13 and older install the
      "Health Connect" app from Google Play first)
- [ ] Something writing data into Health Connect — e.g. Samsung
      Health, Google Fit, a watch companion app. If Samsung Health is
      your source, enable its Health Connect sync: Samsung Health →
      ☰ / Settings → **Health Connect** → turn on the data types you
      want shared. Without this, Health Connect (and therefore the
      exporter) sees nothing from Samsung Health.
- [ ] A home server / NAS / spare PC on the **same LAN** as the phone,
      running Docker with Compose v2 (`docker compose version` works)
- [ ] This repo cloned on that server, dashboard already running
      (see the main README quick start)
- [ ] The server's LAN IP address (e.g. `192.168.1.50` — yours will
      differ; find it with `hostname -I` on the server). A DHCP
      reservation for the server in your router is strongly
      recommended so the address never changes.

## Step 1 — Install the exporter app on the phone

- [ ] Download the latest release APK from
      https://github.com/kas-cor/healthconnect-export/releases
      (the app is not on Google Play; installing an APK from GitHub
      means allowing "install unknown apps" for your browser/file
      manager when Android asks — only do this for sources you trust)
- [ ] Open the app. It will ask for Health Connect permissions.
- [ ] Grant the data types you want on the dashboard. The panel uses:
      **Steps, Heart rate, Distance, Active calories burned, Basal
      metabolic rate / total calories, Sleep**. Granting more types
      (weight, SpO₂, blood pressure…) is harmless — extra sections are
      ignored by the importer — but only grant what you're comfortable
      exporting.
- [ ] **Background read (Android 14+):** when prompted, also allow
      reading Health Connect **in the background**. Without this,
      scheduled exports silently get no data; only manual in-app
      exports work. If you missed the prompt: Android Settings →
      Apps → Health Connect → App permissions → the exporter app →
      allow background access.
- [ ] **History access (optional):** if the app offers access to data
      older than 30 days, accept it if you want a longer first sync.
      By default a newly-granted app can only read other apps' records
      from **30 days before the first permission grant**.
- [ ] **Battery exemption:** in the app's Schedule tab, accept the
      optional battery-optimization (Doze) exemption if offered, and
      in Android Settings → Apps → the exporter app → Battery, choose
      **Unrestricted**. Aggressive OEM battery savers are the #1 cause
      of "scheduled export never runs."
- [ ] In the app, pick your preferred data source if asked (e.g.
      Samsung Health) — this prevents double-counting when several
      apps write the same metric.

## Step 2 — Start the receiver on the server

On the server, in the repo folder:

- [ ] Generate a token and save it somewhere safe (password manager).
      The exporter app needs the exact same value:

      ```bash
      openssl rand -hex 24
      ```

- [ ] Put it in a `.env` file next to `docker-compose.yml` (this file
      is git-ignored; never commit it):

      ```bash
      echo "HEALTH_CONNECT_TOKEN=<paste-the-token-here>" > .env
      chmod 600 .env
      ```

- [ ] Start dashboard + receiver together:

      ```bash
      docker compose --profile healthconnect up -d
      ```

      The receiver refuses to start without a token (fail-closed), so
      if it exits immediately, check `.env`. The dashboard container
      mounts `data/` **read-only**; the receiver is the only writer.
      Raw deliveries land in `healthconnect-inbox/` (also git-ignored).

- [ ] Verify the receiver is up (from the server or any LAN device):

      ```bash
      curl http://<server-ip>:8890/healthz
      # {"ok": true, "last_import": null, "last_days": 0}
      ```

      `last_import: null` is correct before the first delivery.

## Step 3 — Connect the exporter to the receiver

In the exporter app on the phone:

- [ ] Open the webhook / integrations settings.
- [ ] **URL:** `http://<server-ip>:8890/health-connect`
      (replace `<server-ip>` with your server's LAN address from the
      prerequisites — for example `http://192.168.1.50:8890/health-connect`).
      It is plain HTTP on your LAN; that's expected here, and exactly
      why this must never be exposed to the internet.
- [ ] **Bearer token:** paste the token from Step 2, exactly, no
      spaces. (The app adds the `Bearer ` prefix itself.)
- [ ] Turn on **auto-send after export** / automatic delivery.
- [ ] Tap **Test webhook** (sends today's data).
- [ ] **What success looks like:**
  - Phone: the test reports success (HTTP 200).
  - Server: `curl http://<server-ip>:8890/healthz` now shows a
    `last_import` timestamp and `last_days` ≥ 1.
  - Server: `healthconnect-inbox/` contains `health_YYYY-MM-DD.json`
    for today, and `data/healthconnect.json` has been updated.
  - Receiver logs (`docker compose logs health-connect-receiver`)
    show the POST with a 200 response.

## Step 4 — Verify in the dashboard

- [ ] Open `http://<server-ip>:8083` and hard-refresh (Ctrl+F5).
- [ ] Scroll to the **Health Connect** panel. You should see a table
      with today's date, heart rate, steps, distance and energy, plus
      the latest sleep summary if sleep was granted.
- [ ] **First-sync expectations:** the test sends today only. For
      history, run a manual export in the app with a date range
      (last 7/30 days, or custom) with auto-send on — each day is
      imported and merged; existing days are never wiped. Remember
      the 30-day rule from Step 1: without history access, older
      records from other apps simply won't be in the export.
- [ ] Numbers may differ from the Samsung export series above the
      panel. That's expected and documented in the panel itself —
      Health Connect is a separate feed, never merged.

## Step 5 — Automation settings (set and forget)

- [ ] In the exporter app's Schedule tab, choose **Daily** (good
      default; pick an hour after you usually wake up, so last night's
      sleep is complete) — or enable the **every-2-hours** webhook if
      you want today's steps/HR to stay fresh during the day. Both can
      run together; re-delivering a day just replaces that day.
- [ ] Leave auto-send on. Missed days (phone off, away from home) are
      caught up automatically by the app on its next run, up to
      30 days back.
- [ ] Receiver and dashboard both use `restart: unless-stopped`, so
      they come back after a server reboot. Confirm Docker itself
      starts on boot (`sudo systemctl enable docker` on most distros).
- [ ] Updating: `git pull && docker compose --profile healthconnect
      up -d --build` (no build step is actually needed for the
      receiver — it's stdlib Python mounted from `tools/` — but the
      command is harmless). Your `.env`, `data/` and inbox survive.

That's it — from here the panel updates itself.

## Alternative: folder sync instead of webhook

Prefer not to run a receiver? Export to files and import on a timer:

1. In the exporter app, enable scheduled export + Google Drive sync
   (or export locally and sync the folder with Syncthing/Nextcloud).
2. On the server, point the importer at the synced folder:

   ```bash
   python3 tools/import_health_connect.py --in ~/healthconnect-sync --out data
   ```

   It accepts a folder of `health_YYYY-MM-DD.json` files, a single
   file, or a webhook payload file. Merging is by date and
   idempotent — safe to run as often as you like.
3. Automate it with cron:

   ```cron
   17 * * * * cd /path/to/health-dashboard-community && /usr/bin/python3 tools/import_health_connect.py --in ~/healthconnect-sync --out data >> /tmp/health-import.log 2>&1
   ```

   …or a systemd timer (`~/.config/systemd/user/health-import.service`
   + `.timer` with `OnCalendar=hourly`, then
   `systemctl --user enable --now health-import.timer`).

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Test webhook fails with **401** | Token mismatch | Re-paste the token in the app and check `.env` on the server; no spaces, no `Bearer ` prefix in the app field. Restart receiver after changing `.env`: `docker compose --profile healthconnect up -d` |
| **Connection refused / timeout** | Wrong IP/port, receiver down, firewall | Check `curl http://<server-ip>:8890/healthz` from another LAN device; confirm the server IP hasn't changed (DHCP reservation); allow port 8890 in the server firewall for the LAN only |
| Test succeeds but **panel is empty** | Browser cache, or no metrics granted | Hard-refresh (Ctrl+F5); check `data/healthconnect.json` has rows; grant Steps/Heart rate/Sleep in Health Connect permissions |
| Panel shows **only today** | 30-day history rule / no range export yet | Run a manual range export in the app (Step 4); accept history access if offered |
| **Duplicates / inflated steps** | Several apps write the same metric | Pick a preferred data source in the exporter app; check which apps write Steps in Health Connect settings |
| **Missed days** | Phone off, battery saver, background-read denied | App catch-up fills up to 30 days on next run; set battery Unrestricted and grant background read (Step 1); check the app's Schedule tab delivery log |
| Samsung data **missing entirely** | Samsung Health not syncing to Health Connect | Samsung Health → Settings → Health Connect → enable sharing per data type, then re-export |
| Receiver container **exits immediately** | No token | Set `HEALTH_CONNECT_TOKEN` in `.env` (Step 2) — it fails closed on purpose |

## Security & privacy

- **LAN only.** Never port-forward 8083/8890 or put them behind a
  public hostname/tunnel without real authentication in front. The
  token stops casual LAN poking; it is not internet-grade security,
  and the traffic is unencrypted HTTP.
- **Token handling:** generate it randomly, store it in `.env`
  (chmod 600, git-ignored) and your password manager. If it leaks,
  change it in both places and restart the receiver.
- **Your data stays home:** raw deliveries in `healthconnect-inbox/`
  and imported data in `data/` are git-ignored. If you fork this
  repo, double-check before pushing anywhere (see README warning).
- The exporter app is a third-party open-source project; review it
  like any app you grant health permissions to. Alternatives:
  Health Connect's built-in **Scheduled export** ZIP is restore-only
  (not parseable), and Health.md is a paid exporter with CSV/JSON
  output — the importer here targets the kas-cor daily-JSON format.
