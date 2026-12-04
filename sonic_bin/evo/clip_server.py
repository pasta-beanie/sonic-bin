"""The clip page on the Pi (docs/plan-pi-nursery.md, block 7): rate clips on the phone, at home.

  python -m sonic_bin.evo.clip_server        http://<the Pi's address>:8770/ (config.toml [clips])

Serves deploy/clip_page.html, the clips and their list (clips.json) from [clips] page, and the
ratings already given (ratings.json). Each rating (POST rate, {"id", "v": 1 | -1 | 0}) is written
as [clips] ratings/<id>.json, the one-file-per-organism form `clips nursery` takes in every two
hours. Home network only: it listens on the Pi's own LAN address, nothing else, and is never
forwarded outside.
"""
from __future__ import annotations

import json
import re
import socket
import sys
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..config import ROOT, load

PAGE_HTML = ROOT / "deploy" / "clip_page.html"
ID = re.compile(r"[a-z]\d{5}")                 # g00001 (evolve mode), c00001 (chip)


def lan_address() -> str:
    """The address this machine has on the home network: the one its route out uses. Connecting
    a UDP socket sends nothing; it only picks the route."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.1.1", 9))
        return s.getsockname()[0]
    finally:
        s.close()


def given(page: Path, ratings: Path) -> dict:
    """The ratings of the clips now on the page, as the page keeps them: {id: {"v", "t"}}."""
    try:
        ids = [c["id"] for c in json.loads((page / "clips.json").read_text())]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    out = {}
    for gid in ids:
        try:
            d = json.loads((ratings / f"{gid}.json").read_text())
            out[gid] = {"v": int(d["v"]), "t": d.get("t", 0)}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, page: Path, ratings: Path, html: Path, **k):
        self.page, self.ratings, self.html = page, ratings, html
        super().__init__(*a, directory=str(page), **k)

    def _reply(self, code: int, body: bytes, kind: str):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            return self._reply(200, self.html.read_bytes(), "text/html; charset=utf-8")
        if path == "/ratings.json":
            return self._reply(200, json.dumps(given(self.page, self.ratings)).encode(), "application/json")
        if path == "/clips.json" or re.fullmatch(r"/clips/[a-z]\d{5}\.mp3", path):
            return super().do_GET()
        self.send_error(404)

    def do_HEAD(self):
        self.send_error(405)

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/rate":
            return self.send_error(404)
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= 512:
            return self.send_error(413 if n else 400)
        try:
            d = json.loads(self.rfile.read(n))
            gid, v = str(d["id"]), int(d["v"])
        except (ValueError, KeyError, TypeError):
            return self.send_error(400)
        if not ID.fullmatch(gid) or v not in (-1, 0, 1):
            return self.send_error(400)
        self.ratings.mkdir(parents=True, exist_ok=True)
        tmp = self.ratings / f".{gid}.part"
        tmp.write_text(json.dumps({"v": v, "t": int(time.time() * 1000)}))
        tmp.replace(self.ratings / f"{gid}.json")           # whole: the refill never reads half a rating
        self._reply(200, b'{"ok": true}', "application/json")

    def end_headers(self):
        if self.path.split("?", 1)[0] == "/clips.json":
            self.send_header("Cache-Control", "no-store")   # the refill rewrites it
        super().end_headers()

    def log_message(self, fmt, *args):
        pass


def serve(page: Path, ratings: Path, host: str, port: int, html: Path = PAGE_HTML) -> ThreadingHTTPServer:
    page.mkdir(parents=True, exist_ok=True)
    ratings.mkdir(parents=True, exist_ok=True)
    return ThreadingHTTPServer((host, port), partial(Handler, page=page, ratings=ratings, html=html))


def main() -> int:
    C = load().get("clips", {})
    host = lan_address()
    if host.startswith("127.") or host == "0.0.0.0":
        print("no home network address yet: trying again later")
        return 1
    port = int(C.get("port", 8770))
    srv = serve(ROOT / C.get("page", "renders/clips-chip"), ROOT / C.get("ratings", "renders/clips-chip-ratings"), host, port)
    print(f"the clip page: http://{host}:{port}/", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
