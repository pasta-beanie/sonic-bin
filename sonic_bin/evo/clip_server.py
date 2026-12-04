"""The clip page on the Pi (docs/plan-pi-nursery.md, block 7): rate clips on the phone, at home.

  python -m sonic_bin.evo.clip_server        http://<the Pi's address>:8770/ (config.toml [clips])

Serves deploy/clip_page.html, the clips and their list (clips.json) from [clips] page, and
status.json: each rating given and how far it got (saved on the Pi, sent to the nursery, counted
by it), and whether the nursery is running. Each rating (POST rate, {"id", "v": 1 | -1 | 0}) is
written as [clips] ratings/<id>.json; every 30 s the ones that have stood [clips] grace_min are
passed on to the nursery (clips.pass_on), and from then on can't be changed (409). Home network
only: it listens on the Pi's own LAN address, nothing else, and is never forwarded outside.
"""
from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..config import ROOT, load
from .clips import pass_on, passed, rating_mid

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


HAND_OVER_S = 30.0                             # how often ratings that have stood their grace are passed on
_nursery = {"t": 0.0, "v": None}


def nursery_state() -> str | None:
    """"running" or "stopped" (the nursery's user service, asked at most every 30 s); None where
    there is no systemd (not the Pi)."""
    if time.time() - _nursery["t"] > 30:
        try:
            r = subprocess.run(["systemctl", "--user", "is-active", "sonic-nursery"], capture_output=True,
                               text=True, timeout=5)
            v = "running" if r.stdout.strip() == "active" else "stopped"
        except (OSError, subprocess.SubprocessError):
            v = None
        _nursery.update(t=time.time(), v=v)
    return _nursery["v"]


def given(page: Path, ratings: Path, root: Path | None) -> dict:
    """The ratings of the clips now on the page: {id: {"v", "t", "state"}}. state: "saved" (on the
    Pi, in its grace), "sent" (passed on to the nursery) or "counted" (the nursery's breeder has
    counted it: its message id is in the population's state.json)."""
    try:
        ids = [c["id"] for c in json.loads((page / "clips.json").read_text())]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    done = passed(root) if root else set()
    try:
        counted = set(json.loads((root / "state.json").read_text()).get("counted", [])) if root else set()
    except (OSError, ValueError, AttributeError):
        counted = set()
    out = {}
    for gid in ids:
        f = ratings / f"{gid}.json"
        try:
            d = json.loads(f.read_text())
            state = ("counted" if rating_mid(f, d) in counted else "sent") if gid in done else "saved"
            out[gid] = {"v": int(d["v"]), "t": d.get("t", 0), "state": state}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return out


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, page: Path, ratings: Path, html: Path, root: Path | None, grace_min: float, **k):
        self.page, self.ratings, self.html, self.root, self.grace_min = page, ratings, html, root, grace_min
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
        if path == "/status.json":
            s = {"ratings": given(self.page, self.ratings, self.root), "nursery": nursery_state(),
                 "grace_min": self.grace_min}
            return self._reply(200, json.dumps(s).encode(), "application/json")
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
        if self.root and gid in passed(self.root):
            return self.send_error(409)                     # already sent to the nursery: it stands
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


def serve(page: Path, ratings: Path, host: str, port: int, html: Path = PAGE_HTML, root: Path | None = None,
          grace_min: float = 2.0) -> ThreadingHTTPServer:
    page.mkdir(parents=True, exist_ok=True)
    ratings.mkdir(parents=True, exist_ok=True)
    return ThreadingHTTPServer((host, port), partial(Handler, page=page, ratings=ratings, html=html, root=root,
                                                     grace_min=grace_min))


def hand_over(ratings: Path, root: Path, grace_s: float, stop: threading.Event):
    """Every HAND_OVER_S: pass on the ratings that have stood their grace (a thread of the server)."""
    while not stop.is_set():
        try:
            got = pass_on(ratings, root, grace_s)
            if got["new_ratings"]:
                print(f"passed on: {got}", flush=True)
        except Exception as e:                          # never let it stop the page
            print(f"passing ratings on failed: {type(e).__name__}: {e}", flush=True)
        stop.wait(HAND_OVER_S)


def main() -> int:
    C = load().get("clips", {})
    host = lan_address()
    if host.startswith("127.") or host == "0.0.0.0":
        print("no home network address yet: trying again later")
        return 1
    port, grace = int(C.get("port", 8770)), float(C.get("grace_min", 2))
    ratings, root = ROOT / C.get("ratings", "renders/clips-chip-ratings"), ROOT / load()["nursery"]["root"]
    srv = serve(ROOT / C.get("page", "renders/clips-chip"), ratings, host, port, root=root, grace_min=grace)
    threading.Thread(target=hand_over, args=(ratings, root, 60.0 * grace, threading.Event()), daemon=True).start()
    print(f"the clip page: http://{host}:{port}/", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
