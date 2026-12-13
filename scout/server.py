"""Tiny local web server: static UI from web/ plus a JSON API. Standard library only.

    python -m scout.server [--port 8765] [--host 127.0.0.1]

Endpoints (GET unless noted):
    /api/catalogue                       teams, maps, abilities, patches
    /api/backdrop?map=                   map silhouette + world extent + callouts
    POST /api/query                      utility heatmap + hotspots for a filter
    /api/operator?team=&map=&side=       Operator profiler
    /api/tells?team=&map=                site tells + readability curve (ML, cross-validated)
    /api/drift?team=&map=&side=&recent=  what changed in the team's recent maps
    /api/report?team=&map=&us=           printable dossier (utility, Operator, tells, drift, answers)
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import pathlib
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import callouts
from .analysis import Scout
from .drift import Drift
from .operator import OperatorProfiler
from .report import report
from .store import Store
from .tells import SiteTells

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"


class Engine:
    """Every analysis behind one object, with a small memo so repeated views are instant."""

    def __init__(self, store: Store):
        self.scout = Scout(store)
        self.op = OperatorProfiler(self.scout)
        self.tells_ = SiteTells(self.scout)
        self.drift_ = Drift(self.scout)
        self._memo: dict = {}
        self._lock = threading.Lock()

    def _cached(self, key, fn):
        with self._lock:
            if key in self._memo:
                return self._memo[key]
        val = fn()
        with self._lock:
            self._memo[key] = val
        return val

    def catalogue(self):
        return self._cached(("cat",), self.scout.catalogue)

    def backdrop(self, m: int):
        name = self.scout.s.maps[m]
        x0, y0, side = self.scout.extent(m)
        cs = [{**c, "px": (c["x"] - x0) / side * 256, "py": (1 - (c["y"] - y0) / side) * 256}
              for c in callouts.callouts(name)]
        return {"map": m, "name": name, "n": 256, "data": self.scout.backdrop(m), "extent": [x0, y0, side],
                "callouts": cs}

    def query(self, f: dict):
        return self.scout.query(f)

    def operator(self, team, m, side="D", weapon="operator"):
        return self._cached(("op", team, m, side, weapon), lambda: self.op.profile(team, m, side or None, weapon))

    def tells(self, team, m):
        return self._cached(("tells", team, m), lambda: self.tells_.analyse(team, m))

    def drift(self, team, m, side="D", recent=4):
        return self._cached(("drift", team, m, side, recent), lambda: self.drift_.analyse(team, m, side, recent))

    def report(self, team, m, us=None):
        def build():
            extras = {"operator": self.operator(team, m, "D"), "operator_attack": self.operator(team, m, "A"),
                      "tells": self.tells(team, m), "drift": self.drift(team, m, "D"),
                      "drift_attack": self.drift(team, m, "A")}
            return report(self.scout, team, m, us=us, extras=extras)
        return self._cached(("report", team, m, us), build)


ENGINE: Engine | None = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        E = ENGINE
        try:
            if u.path == "/api/catalogue":
                return self._json(E.catalogue())
            if u.path == "/api/backdrop":
                return self._json(E.backdrop(int(q["map"])))
            if u.path == "/api/operator":
                return self._json(E.operator(q["team"], int(q["map"]), q.get("side", "D"), q.get("weapon", "operator")))
            if u.path == "/api/tells":
                return self._json(E.tells(q["team"], int(q["map"])))
            if u.path == "/api/drift":
                return self._json(E.drift(q["team"], int(q["map"]), q.get("side", "D"), int(q.get("recent", 4))))
            if u.path == "/api/report":
                return self._json(E.report(q["team"], int(q["map"]), q.get("us") or None))
        except (KeyError, ValueError, IndexError) as ex:
            return self._json({"error": f"bad request: {ex}"}, 400)
        path = (WEB / (u.path.lstrip("/") or "index.html")).resolve()
        if not path.is_relative_to(WEB) or not path.is_file():
            path = WEB / "index.html"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "bad json"}, 400)
        if u.path == "/api/query":
            return self._json(ENGINE.query(body))
        self._json({"error": "not found"}, 404)


def main(argv=None):
    global ENGINE
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--data")
    a = ap.parse_args(argv)
    t0 = time.time()
    ENGINE = Engine(Store.get(a.data))
    print(f"loaded {ENGINE.scout.n:,} casts, {len(ENGINE.scout.s.kills.get('g', [])):,} kills "
          f"from {len(ENGINE.scout.s.games):,} maps in {time.time() - t0:.1f}s")
    print(f"open http://{a.host}:{a.port}")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
