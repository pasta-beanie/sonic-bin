"""The page server: what every one of sonic-bin's small web servers needs, written once.

The habitat page (web/bridge.py), the blind-set vote page (dreaming/vote_page.py), the Pi pages (the
dream desk and the Nursery page, evo/pi_pages.py) and the radio (evo/radio.py) each have a handler
built on PageHandler. It gives them:

  reply(code, body, kind, cache, headers)   an answer, with its length and Cache-Control (no-store
                                            unless said otherwise), plus the handler's extra_headers()
  reply_json(obj, code, cache)              the same for JSON
  read_json(limit)                          the request's JSON body; raises Bad for an empty, too
                                            long (over limit bytes) or unreadable one
  audio(path, kind)                         a file a player can seek in (byte ranges: 206, 416)
  refuse(bad)                               Bad as an answer: {"error": why} with its code

and keeps quiet: no request lines in any log (no visitor addresses either), and a browser that hangs
up mid-answer (a skip or a seek) is not an error.

LIMITS holds every page's limit on what a POST may carry, so they can be compared in one place.
"""
from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler
from pathlib import Path

LIMITS = {                       # bytes a POST may carry
    "habitat verdict": 16000,    # a vote with a note of up to 2000 characters
    "habitat command": 1000,     # a key, a slider, a mute
    "workbench render": 64000,   # an organism's edited genes
    "blind-set vote": 10000,     # a vote and a comment of up to 500 characters
    "dream desk vote": 4096,     # a vote and a comment of up to 500 characters
    "radio verdict": 2048,       # a vote or a note of up to 500 characters (a stranger's: kept small)
}


class Bad(Exception):
    """A request refused: code (400, 413 ...) and why, in words for the page."""

    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code, self.why = code, why


class PageHandler(BaseHTTPRequestHandler):
    def extra_headers(self) -> None:
        """Headers every answer of this page carries (the radio's CORS); none by default."""

    def reply(self, code: int, body: bytes = b"", kind: str = "text/plain; charset=utf-8",
              cache: str = "no-store", headers: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.extra_headers()
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, obj, code: int = 200, cache: str = "no-store") -> None:
        self.reply(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json", cache)

    def refuse(self, bad: Bad) -> None:
        self.reply_json({"error": bad.why}, bad.code)

    def read_json(self, limit: int):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise Bad(400, "no length") from None
        if n > limit:
            raise Bad(413, "too long")
        if n <= 0:
            raise Bad(400, "an empty request")
        try:
            return json.loads(self.rfile.read(n))
        except (ValueError, RecursionError):              # RecursionError: brackets nested a thousand deep
            raise Bad(400, "not JSON") from None

    def audio(self, path: Path, kind: str) -> None:
        """A file with byte ranges: a phone's player seeks with them."""
        data = Path(path).read_bytes()
        rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        a, b = 0, len(data) - 1
        if rng and not rng.group(1) and not rng.group(2):
            rng = None                                   # "bytes=-": not a range, the whole file
        if rng and not rng.group(1):                     # "bytes=-500": the last 500 bytes
            a = max(0, len(data) - int(rng.group(2)))
            if int(rng.group(2)) == 0 or not data:
                return self.reply(416)
        elif rng:
            a = int(rng.group(1))
            b = min(b, int(rng.group(2))) if rng.group(2) else b
            if a > b:
                return self.reply(416)
        headers = {"Accept-Ranges": "bytes"}
        if rng:
            headers["Content-Range"] = f"bytes {a}-{b}/{len(data)}"
        self.reply(206 if rng else 200, data[a:b + 1], kind, headers=headers)

    def log_message(self, fmt, *args):
        pass                                         # quiet, and no visitor addresses in any log

    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError):
            pass                                     # the browser hung up (a skip or a seek): nothing lost
