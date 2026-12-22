#!/usr/bin/env python3
"""LAN-only webhook receiver for Health Connect exporter deliveries.

Accepts the kas-cor/healthconnect-export webhook POST ({"messages":
[DailyHealthRecord, ...]}), saves each day to an inbox folder, and
immediately imports it into the dashboard data directory — so a
scheduled export on the phone becomes a hands-off dashboard update.

Security: this is a tiny stdlib HTTP server with exactly one check, a
bearer token. It FAILS CLOSED: if HEALTH_CONNECT_TOKEN is not set in
the environment, the receiver refuses to start (override only for a
quick local test with --allow-no-token). Even with a token, NEVER
expose this port to the internet — LAN or VPN/Tailscale only. The
dashboard itself has no authentication either; keep both private.

Usage:
    HEALTH_CONNECT_TOKEN=$(openssl rand -hex 24) \\
      python3 tools/health_connect_webhook.py --port 8890 --out data

Endpoints:
    POST /health-connect   exporter delivery (Bearer token required)
    GET  /healthz          {"ok": true, "last_import": ...} (no auth,
                           no health data — safe for uptime checks)
"""

import argparse
import hmac
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_health_connect import extract_records, import_records  # noqa: E402

MAX_BODY = 32 * 1024 * 1024  # detailed readings can be large; still bounded


class Receiver:
    def __init__(self, out_dir, inbox_dir, token):
        self.out_dir = Path(out_dir)
        self.inbox_dir = Path(inbox_dir)
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.token = token
        self.last_import = None
        self.last_days = 0

    def handle_delivery(self, payload):
        records = extract_records(payload)
        if not records:
            return 400, {"ok": False, "error": "no records in payload"}
        # Save each day to the inbox first (audit trail / re-import),
        # atomically, then import into the dashboard data directory.
        for record in records:
            if isinstance(record, dict) and record.get("date"):
                target = self.inbox_dir / f"health_{record['date']}.json"
                fd, tmp = tempfile.mkstemp(dir=str(self.inbox_dir),
                                           prefix=".inbox-", suffix=".tmp")
                with os.fdopen(fd, "w") as fh:
                    json.dump(record, fh, indent=1)
                os.replace(tmp, target)
        imported, warnings = import_records(records, self.out_dir)
        self.last_import = datetime.now(timezone.utc).isoformat()
        self.last_days = imported
        return 200, {"ok": True, "imported_days": imported,
                     "warnings": warnings}


def make_handler(receiver):
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("/") in ("/healthz", ""):
                self._reply(200, {"ok": True,
                                  "last_import": receiver.last_import,
                                  "last_days": receiver.last_days})
            else:
                self._reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if self.path.rstrip("/") != "/health-connect":
                self._reply(404, {"ok": False, "error": "not found"})
                return
            if receiver.token:
                auth = self.headers.get("Authorization", "")
                expected = f"Bearer {receiver.token}"
                if not hmac.compare_digest(auth, expected):
                    self._reply(401, {"ok": False, "error": "bad token"})
                    return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY:
                self._reply(413, {"ok": False, "error": "bad body size"})
                return
            try:
                payload = json.loads(self.rfile.read(length))
            except ValueError:
                self._reply(400, {"ok": False, "error": "invalid JSON"})
                return
            try:
                code, obj = receiver.handle_delivery(payload)
            except Exception as exc:  # never leak a stack trace to the LAN
                print(f"import failed: {exc}", file=sys.stderr)
                code, obj = 500, {"ok": False, "error": "import failed"}
            self._reply(code, obj)

        def log_message(self, fmt, *args):
            print(f"{self.address_string()} {fmt % args}", file=sys.stderr)

    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8890)
    ap.add_argument("--out", default="data",
                    help="dashboard data directory (default: data)")
    ap.add_argument("--inbox", default="healthconnect-inbox",
                    help="folder for raw daily JSON (default: healthconnect-inbox)")
    ap.add_argument("--allow-no-token", action="store_true",
                    help="DANGEROUS: run without a bearer token (local test only)")
    args = ap.parse_args(argv)

    token = os.environ.get("HEALTH_CONNECT_TOKEN", "")
    if not token and not args.allow_no_token:
        print("ERROR: HEALTH_CONNECT_TOKEN is not set; refusing to start "
              "without a bearer token. Set one (openssl rand -hex 24) or "
              "pass --allow-no-token for a local test only.", file=sys.stderr)
        return 2
    receiver = Receiver(args.out, args.inbox, token)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(receiver))
    print(f"Health Connect receiver on {args.host}:{args.port} "
          f"(POST /health-connect, GET /healthz) — LAN ONLY, "
          f"never expose to the internet.", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
