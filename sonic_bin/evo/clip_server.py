"""The clip page on the Pi (docs/plan-pi-nursery.md, block 7): rate clips on the phone, at home.

  python -m sonic_bin.evo.clip_server        http://<the Pi's address>:8770/ (config.toml [clips])

Serves deploy/clip_page.html, the clips and their list (clips.json) from [clips] page, and
status.json: each rating given and how far it got (saved on the Pi, sent to the nursery, counted
by it), and whether the nursery is running. Each rating (POST rate, {"id", "v": 1 | -1 | 0}) is
written as [clips] ratings/<id>.json; every 30 s the ones that have stood [clips] grace_min are
passed on to the nursery (clips.pass_on), and from then on can't be changed (409). Home network
only: it listens on the Pi's own LAN address, nothing else, and is never forwarded outside.

/nursery is the read-only Nursery page: the nursery's log (logs/overnight.log) as it grows, and
one status line (breeding, paused because it is too hot, or stopped). nursery.json gives the
lines, each named by the byte it starts at: ?after=<byte> the lines since, ?before=<byte> the 100
before, neither the last 100. tree.json?hours=<h> is the family tree the page draws (births in the
last h hours, at most a week, with their parents and the pool); node.json?id=<id> one organism's details.
It only reads; nothing on this page can pause or change the nursery.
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
from urllib.parse import parse_qs

from ..config import ROOT, load
from .clips import pass_on, passed, rating_mid
from .overnight import LOG, THERMAL
from .tree import nursery_node, nursery_tree

PAGE_HTML = ROOT / "deploy" / "clip_page.html"
NURSERY_HTML = ROOT / "deploy" / "nursery_page.html"
CHUNK = 256 * 1024                             # the most of the log one answer reads at a time
ID = re.compile(r"[a-z][a-z0-9_]{1,23}")      # a00001 (ambient offspring), nebula (a founder); g/c ids of old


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


def _lines(data: bytes, at: int) -> list:
    """[[byte, text], ...]: the whole lines in data, which starts at byte `at` of the log."""
    out = []
    for raw in data.split(b"\n")[:-1]:
        out.append([at, raw.decode("utf-8", "replace")])
        at += len(raw) + 1
    return out


def _read(path: Path, a: int, b: int) -> bytes:
    with open(path, "rb") as f:
        f.seek(a)
        return f.read(max(0, b - a))


def log_lines(path: Path, after: int | None = None, before: int | None = None, n: int = 100) -> dict:
    """Whole lines of the nursery's log, each with the byte it starts at, its name. after: the lines
    since (so after a dropped link none repeats; "more" when there are more than one read holds).
    before: the n lines before it. Neither: the last n. "older" when there are lines before the
    first one given; "reset" when `after` is past the end (the log was replaced): the last n instead."""
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    if after is not None and after <= size:
        data = _read(path, after, min(size, after + CHUNK))
        data = data[:data.rfind(b"\n") + 1]                   # a line still being written waits
        end = after + len(data)
        return {"lines": _lines(data, after), "end": end, "more": after < end < size}
    if before is None:
        tail = _read(path, max(0, size - CHUNK), size)
        end = size - len(tail) + tail.rfind(b"\n") + 1
    else:
        end = min(before, size)
    span, lines = CHUNK, []
    while True:
        start = max(0, end - span)
        data = _read(path, start, end)
        cut = data.find(b"\n") + 1 if start > 0 else 0       # the first piece belongs to an older line
        if start == 0 or cut:
            lines = _lines(data[cut:], start + cut)
        if len(lines) >= n or start == 0:
            break
        span *= 2
    lines = lines[-n:]
    return {"lines": lines, "end": end, "older": bool(lines) and lines[0][0] > 0, "reset": after is not None}


_turns: dict = {}
_turns_lock = threading.Lock()


def log_turns(path: Path) -> dict:
    """{"pause": the heat pause in force (its log text) or None, "stop": why the last run stopped,
    or None}: from the log's start, pause, resume and STOP lines, read on from where the last look
    ended, so each line is read once."""
    with _turns_lock:
        t = _turns.setdefault(path, {"pos": 0, "pause": None, "stop": None})
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        if size < t["pos"]:
            t.update(pos=0, pause=None, stop=None)            # a new log
        if size > t["pos"]:
            with open(path, "rb") as f:
                f.seek(t["pos"])
                for raw in f:
                    if not raw.endswith(b"\n"):
                        break                                 # still being written
                    t["pos"] += len(raw)
                    text = raw.decode("utf-8", "replace")[20:].strip()
                    if text.startswith("start:"):
                        t.update(pause=None, stop=None)
                    elif text.startswith("pause:"):
                        t["pause"] = text[6:].strip()
                    elif text.startswith("resume:"):
                        t["pause"] = None
                    elif text.startswith("STOP:"):
                        t["stop"] = text[5:].strip()
        return {"pause": t["pause"], "stop": t["stop"]}


def nursery_status(log: Path) -> dict:
    """The Nursery page's status line: state "breeding", "paused" (too hot) or "stopped" (None
    where there is no systemd), why, and the Pi's temperature now."""
    t, service = log_turns(log), nursery_state()
    state = None if service is None else "stopped" if service != "running" else "paused" if t["pause"] else "breeding"
    try:
        temp = round(int(THERMAL.read_text().strip()) / 1000.0, 1)
    except (OSError, ValueError):
        temp = None
    return {"state": state, "why": t["stop"] if state == "stopped" else t["pause"] if state == "paused" else None,
            "temp_c": temp}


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
    def __init__(self, *a, page: Path, ratings: Path, html: Path, root: Path | None, grace_min: float, log: Path,
                 **k):
        self.page, self.ratings, self.html, self.root, self.grace_min = page, ratings, html, root, grace_min
        self.log = log
        super().__init__(*a, directory=str(page), **k)

    def _reply(self, code: int, body: bytes, kind: str):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path in ("/", "/index.html"):
            return self._reply(200, self.html.read_bytes(), "text/html; charset=utf-8")
        if path == "/nursery":
            return self._reply(200, NURSERY_HTML.read_bytes(), "text/html; charset=utf-8")
        if path == "/nursery.json":
            try:
                q = {k: int(v[0]) for k, v in parse_qs(query).items() if k in ("after", "before")}
            except ValueError:
                return self.send_error(400)
            if any(v < 0 for v in q.values()):
                return self.send_error(400)
            body = {**log_lines(self.log, q.get("after"), q.get("before")), "nursery": nursery_status(self.log)}
            return self._reply(200, json.dumps(body).encode(), "application/json")
        if path in ("/tree.json", "/node.json"):
            if self.root is None:
                return self.send_error(404)
            q = {k: v[0] for k, v in parse_qs(query).items()}
            if path == "/node.json":
                d = nursery_node(self.root, q.get("id", "")) if ID.fullmatch(q.get("id", "")) else None
                if d is None:
                    return self.send_error(404)
            else:
                try:
                    hours = float(q.get("hours", 24))
                except ValueError:
                    return self.send_error(400)
                if not 0 < hours <= 24 * 7:                        # a week at most: ~70 births an hour
                    return self.send_error(400)
                d = nursery_tree(self.root, hours)
            return self._reply(200, json.dumps(d).encode(), "application/json")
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
          grace_min: float = 2.0, log: Path = LOG) -> ThreadingHTTPServer:
    page.mkdir(parents=True, exist_ok=True)
    ratings.mkdir(parents=True, exist_ok=True)
    return ThreadingHTTPServer((host, port), partial(Handler, page=page, ratings=ratings, html=html, root=root,
                                                     grace_min=grace_min, log=log))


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
    ratings, root = ROOT / C.get("ratings", "renders/clips-ambient-ratings"), ROOT / load()["nursery"]["root"]
    srv = serve(ROOT / C.get("page", "renders/clips-ambient"), ratings, host, port, root=root, grace_min=grace)
    threading.Thread(target=hand_over, args=(ratings, root, 60.0 * grace, threading.Event()), daemon=True).start()
    print(f"the clip page: http://{host}:{port}/", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
