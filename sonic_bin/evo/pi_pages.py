"""Ben's private page on the Pi (docs/plan-pi-nursery.md, block 7): the dream desk and the Nursery page.

  python -m sonic_bin.evo.pi_pages           http://<the Pi's address>:8770/ (config.toml [clips] port;
                                             the service is still called sonic-clip-page)

/ is the dream desk (deploy/dream_page.html): the dreams the Mac sent, each played, voted + (it
becomes a founder, with Ben's comment) or - (dropped), final after a minute's grace. Its web
addresses and logic are sonic_bin/dreaming/desk.py's (desk.answer); this program serves them and,
every HAND_OVER_S, settles the votes that have stood their grace. Home network only: it listens on the
Pi's own LAN address, nothing else, and is never forwarded outside.

The organism clips this page held before (rated like / dislike on the phone, 2 to 7 Dec) are gone:
every rating given reached the nursery; the code is at git tag before-remove-clip-page. This program
was evo/clip_server.py until then.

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
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from ..config import ROOT, load
from .overnight import LOG, THERMAL
from .tree import nursery_node, nursery_tree
from ..dreaming import desk
from ..web.pages import PageHandler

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


HAND_OVER_S = 30.0                             # how often dream votes that have stood their grace are settled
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


class Handler(PageHandler):
    def __init__(self, *a, dreams: Path, root: Path | None, log: Path, **k):
        self.dreams, self.root, self.log = dreams, root, log
        super().__init__(*a, **k)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if desk.answer(self, "GET", path, self.dreams):
            return
        if path == "/nursery":
            return self.reply(200, NURSERY_HTML.read_bytes(), "text/html; charset=utf-8")
        if path == "/nursery.json":
            try:
                q = {k: int(v[0]) for k, v in parse_qs(query).items() if k in ("after", "before")}
            except ValueError:
                return self.reply(400)
            if any(v < 0 for v in q.values()):
                return self.reply(400)
            return self.reply_json({**log_lines(self.log, q.get("after"), q.get("before")),
                                    "nursery": nursery_status(self.log)})
        if path in ("/tree.json", "/node.json"):
            if self.root is None:
                return self.reply(404)
            q = {k: v[0] for k, v in parse_qs(query).items()}
            if path == "/node.json":
                d = nursery_node(self.root, q.get("id", "")) if ID.fullmatch(q.get("id", "")) else None
                if d is None:
                    return self.reply(404)
            else:
                try:
                    hours = float(q.get("hours", 24))
                except ValueError:
                    return self.reply(400)
                if not 0 < hours <= 24 * 7:                        # a week at most: ~70 births an hour
                    return self.reply(400)
                d = nursery_tree(self.root, hours)
            return self.reply_json(d)
        self.reply(404)

    def do_HEAD(self):
        self.reply(405)

    def do_POST(self):
        if not desk.answer(self, "POST", self.path.split("?", 1)[0], self.dreams):
            self.reply(404)


def serve(dreams: Path, host: str, port: int, root: Path | None = None, log: Path = LOG) -> ThreadingHTTPServer:
    dreams.mkdir(parents=True, exist_ok=True)
    return ThreadingHTTPServer((host, port), partial(Handler, dreams=dreams, root=root, log=log))


def hand_over(dreams: Path, root: Path, stop: threading.Event):
    """Every HAND_OVER_S: settle the dream votes that have stood their grace (a thread of the server)."""
    from ..dreaming.desk import settle
    while not stop.is_set():
        try:
            for did, v, fid in settle(dreams, root):
                line = f"dream {did}: " + (f"founder {fid}" if v == 1 else "dropped")
                print(line, flush=True)
                _log(f"dreams: {line} (Ben's vote)")
        except Exception as e:                          # never let it stop the page
            print(f"settling dream votes failed: {type(e).__name__}: {e}", flush=True)
        stop.wait(HAND_OVER_S)


def _log(text: str) -> None:
    """One line in the nursery's log, so the Nursery page shows it (a single append: whole lines)."""
    try:
        with open(LOG, "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def main() -> int:
    cfg = load()
    host = lan_address()
    if host.startswith("127.") or host == "0.0.0.0":
        print("no home network address yet: trying again later")
        return 1
    port = int(cfg.get("clips", {}).get("port", 8770))
    root = ROOT / cfg["nursery"]["root"]
    from ..dreaming.desk import page_path
    dreams = ROOT / page_path()
    srv = serve(dreams, host, port, root=root)
    threading.Thread(target=hand_over, args=(dreams, root, threading.Event()), daemon=True).start()
    print(f"the dream desk: http://{host}:{port}/", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
