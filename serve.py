#!/usr/bin/env python3
"""serve.py - DraftDesk local web UI + JSON API.

Reads ONLY: (a) the local STL data clone (meta CSVs, via stl_data) and (b) the
tables produced by build_tables.py (derived/, gitignored). No data leaves the
machine: the server binds to localhost only.

Endpoints:
  /                      static UI (static/)
  /api/summary           corpus coverage
  /api/meta              patches, patch majors, champions, teams
  /api/advisor           draft advisor query (GET params)
  /api/team              team scouting profile
  /api/table/<name>      built tables: pickslots|objectives|teams|fearless

CLI: python serve.py [PORT]   (default 8765)
"""
import csv
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from advisor import DraftAdvisor
from stl_data import meta_dir

PROJECT = Path(__file__).resolve().parent
STATIC = PROJECT / "static"
DERIVED = PROJECT / "derived"

ADV = None
META_CACHE = None


def get_adv():
    global ADV
    if ADV is None:
        ADV = DraftAdvisor()
    return ADV


def get_meta():
    global META_CACHE
    if META_CACHE is not None:
        return META_CACHE
    adv = get_adv()
    patches = sorted({g["patch"] for g in adv.games.values() if g.get("patch")})
    champs = []
    with open(meta_dir() / "characters.csv", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("title") == "lol":
                champs.append(row["name"])
    teams = []
    with open(meta_dir() / "teams.csv", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("title") == "lol":
                teams.append({"id": row["team_id"], "name": row["name"]})
    teams.sort(key=lambda t: t["name"])
    META_CACHE = {
        "patches": patches,
        "patch_majors": sorted({p.split(".")[0] for p in patches if p}),
        "champions": sorted(champs),
        "teams": teams,
    }
    return META_CACHE


def load_table(name):
    allowed = {"pickslots", "objectives", "teams", "fearless", "summary"}
    if name not in allowed:
        return None
    path = DERIVED / f"{name}.json"
    if not path.exists():
        return {"error": f"table {name} not built yet - run build_tables.py"}
    return json.loads(path.read_text())


class Handler(BaseHTTPRequestHandler):
    server_version = "DraftDesk/0.3"

    def log_message(self, fmt, *args):  # quiet
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, path):
        if path in ("/", "/index.html"):
            path = "/index.html"
        f = (STATIC / path.lstrip("/")).resolve()
        if not str(f).startswith(str(STATIC.resolve())) or not f.is_file():
            self._json({"error": "not found"}, 404)
            return
        ctype = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8",
                 "css": "text/css; charset=utf-8", "svg": "image/svg+xml"}.get(f.suffix.lstrip("."),
                                                                               "application/octet-stream")
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        path, q = url.path, parse_qs(url.query)

        if path == "/api/summary":
            self._json(load_table("summary"))
        elif path == "/api/meta":
            self._json(get_meta())
        elif path == "/api/advisor":
            try:
                adv = get_adv()
                patch = (q.get("patch") or [None])[0]
                side = (q.get("side") or ["blue"])[0]
                min_games = int((q.get("min_games") or ["20"])[0])
                top = min(int((q.get("top") or ["10"])[0]), 30)
                own = [s for s in ((q.get("own") or [""])[0]).split(",") if s]
                enemy = [s for s in ((q.get("enemy") or [""])[0]).split(",") if s]
                banned = [s for s in ((q.get("banned") or [""])[0]).split(",") if s]
                rows, excluded = adv.recommend(patch, side, own=own, enemy=enemy,
                                               banned=banned, min_games=min_games, top=top)
                self._json({"rows": rows, "excluded_low_sample": excluded,
                            "min_games": min_games, "side": side, "patch": patch})
            except Exception as e:  # noqa: BLE001 - API boundary
                self._json({"error": str(e)[:200]}, 400)
        elif path == "/api/team":
            adv = get_adv()
            tid = (q.get("id") or [""])[0]
            patch = (q.get("patch") or [None])[0]
            if not tid:
                self._json({"error": "id required"}, 400)
                return
            rep = adv.team_report(tid, patch=patch)
            teams_table = load_table("teams")
            if isinstance(teams_table, dict) and tid in teams_table:
                rep["objectives"] = teams_table[tid]
            self._json(rep)
        elif path.startswith("/api/table/"):
            self._json(load_table(path.rsplit("/", 1)[-1]))
        elif path.startswith("/api/") or path == "/favicon.ico":
            self._json({"error": "not found"}, 404)
        else:
            self._static(path)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    srv = ThreadingHTTPServer(("localhost", port), Handler)
    print(f"DraftDesk serving on http://localhost:{port} (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
