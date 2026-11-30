"""Tiny local web server: static UI from web/ plus a JSON API. Standard library only.

    python -m scout.server [--port 8765]
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import pathlib
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .analysis import Scout
from .report import report
from .store import Store

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"
SCOUT: Scout | None = None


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
        if u.path == "/api/catalogue":
            return self._json(SCOUT.catalogue())
        if u.path == "/api/backdrop":
            m = int(q["map"])
            return self._json({"map": m, "n": 256, "data": SCOUT.backdrop(m), "extent": SCOUT.extent(m)})
        if u.path == "/api/report":
            return self._json(report(SCOUT, q["team"], int(q["map"])))
        path = WEB / (u.path.lstrip("/") or "index.html")
        if not path.resolve().is_relative_to(WEB) or not path.is_file():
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
        body = json.loads(self.rfile.read(n) or b"{}")
        if u.path == "/api/query":
            return self._json(SCOUT.query(body))
        self._json({"error": "not found"}, 404)


def main(argv=None):
    global SCOUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data")
    a = ap.parse_args(argv)
    t0 = time.time()
    SCOUT = Scout(Store.get(a.data))
    print(f"loaded {SCOUT.n:,} casts from {len(SCOUT.s.games):,} maps in {time.time() - t0:.1f}s")
    print(f"open http://localhost:{a.port}")
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
