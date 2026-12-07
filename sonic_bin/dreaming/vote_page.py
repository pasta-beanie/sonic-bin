"""A page for voting on a blind listening set: play each clip, press + or -, add a comment if you like.

Every vote and comment is saved at once into the set's votes.json and its VOTES.md sheet. The page never
shows what a clip is: the key (key.json) stays on disk until every clip has a vote, then a Reveal button
shows it. Local only (127.0.0.1); it reads and writes nothing outside the set's folder.

    python -m sonic_bin.dreaming vote-page [listening folder]      (default: the newest one)

Keys: space plays or pauses, up/down moves between clips, + and - vote, c writes a comment.
"""
from __future__ import annotations

import json
import re
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .dream import DREAMS, ROOT

LISTENING = DREAMS / "listening"
PORT = 8772
VOTE = {"+": "+", "-": "−", "−": "−", "": ""}
_lock = threading.Lock()


def newest() -> Path:
    sets = sorted(p for p in LISTENING.glob("*") if (p / "key.json").exists())
    if not sets:
        raise SystemExit(f"no listening set in {LISTENING}")
    return sets[-1]


def clips(folder: Path) -> list[dict]:
    """What the page may know: number, file, length, and the vote so far. Nothing about what it is."""
    key = json.loads((folder / "key.json").read_text())
    votes = load_votes(folder)
    return [{"clip": c["clip"], "file": c["file"], "seconds": c["seconds"],
             "vote": votes.get(c["clip"], {}).get("vote", ""), "comment": votes.get(c["clip"], {}).get("comment", "")}
            for c in key["clips"]]


def load_votes(folder: Path) -> dict:
    p = folder / "votes.json"
    if p.exists():
        return json.loads(p.read_text())
    out = {}                                        # votes typed into VOTES.md by hand still count
    sheet = folder / "VOTES.md"
    if sheet.exists():
        for line in sheet.read_text().splitlines():
            m = re.match(r"\|\s*(\d+)\s*\|[^|]*\|\s*([+\-−]?)\s*\|\s*(.*?)\s*\|\s*$", line)
            if m and (m.group(2) or m.group(3)):
                out[m.group(1)] = {"vote": VOTE.get(m.group(2), ""), "comment": m.group(3)}
    return out


def save_vote(folder: Path, clip: str, vote: str | None = None, comment: str | None = None) -> dict:
    """One clip's vote and/or comment, written to votes.json and the VOTES.md sheet together."""
    key = json.loads((folder / "key.json").read_text())
    known = [c["clip"] for c in key["clips"]]
    if clip not in known:
        raise ValueError(f"no clip {clip!r}")
    if vote is not None and vote not in VOTE:
        raise ValueError("a vote is +, - or empty")
    with _lock:
        votes = load_votes(folder)
        row = votes.get(clip, {"vote": "", "comment": ""})
        if vote is not None:
            row["vote"] = VOTE[vote]
        if comment is not None:
            row["comment"] = " ".join(str(comment).split())[:500].replace("|", "/")
        votes[clip] = row
        (folder / "votes.json").write_text(json.dumps(votes, indent=1, ensure_ascii=False))
        lines = ["# Votes", "", "+ liked, − not. Comment optional. The key is in KEY.md: open it after.", "",
                 "| clip | length | +/− | comment |", "|---|---|---|---|"]
        for c in key["clips"]:
            v = votes.get(c["clip"], {})
            lines.append(f"| {c['clip']} | {round(c['seconds'])} s | {v.get('vote', '')} | {v.get('comment', '')} |")
        (folder / "VOTES.md").write_text("\n".join(lines) + "\n")
    return row


def reveal(folder: Path) -> list[dict]:
    """The key, only once every clip has a + or −."""
    cs = clips(folder)
    if any(not c["vote"] for c in cs):
        raise PermissionError("vote on every clip first")
    key = json.loads((folder / "key.json").read_text())
    return [{"clip": c["clip"], "what": c["what"], "text": c["text"], "ears": c["ears"], "region": c["region"],
             "vote": next(x["vote"] for x in cs if x["clip"] == c["clip"])} for c in key["clips"]]


def handler(folder: Path):
    page = (Path(__file__).with_name("vote_page.html")).read_text()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def handle(self):
            try:
                super().handle()
            except (BrokenPipeError, ConnectionResetError):
                pass                                        # the browser cancelled a clip (a skip or a seek): nothing lost

        def _send(self, code: int, body: bytes, kind: str):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                return self._send(200, page.replace("{{SET}}", folder.name).encode(), "text/html; charset=utf-8")
            if path == "/clips":
                return self._json(clips(folder))
            if path == "/reveal":
                try:
                    return self._json(reveal(folder))
                except PermissionError as e:
                    return self._json({"error": str(e)}, 403)
            m = re.fullmatch(r"/audio/(\d{2}\.wav)", path)
            if m and (folder / m.group(1)).exists():                  # only the set's own numbered files
                data = (folder / m.group(1)).read_bytes()
                rng = self.headers.get("Range")
                if rng and (r := re.fullmatch(r"bytes=(\d*)-(\d*)", rng)):   # seeking needs ranges
                    a = int(r.group(1) or 0)
                    b = int(r.group(2)) if r.group(2) else len(data) - 1
                    part = data[a:b + 1]
                    self.send_response(206)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {a}-{a + len(part) - 1}/{len(data)}")
                    self.send_header("Content-Length", str(len(part)))
                    self.end_headers()
                    self.wfile.write(part)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self._send(404, b"not here", "text/plain")

        def do_POST(self):
            if self.path != "/vote":
                return self._send(404, b"not here", "text/plain")
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
                row = save_vote(folder, str(body.get("clip", "")), body.get("vote"), body.get("comment"))
                return self._json(row)
            except (ValueError, json.JSONDecodeError) as e:
                return self._json({"error": str(e)}, 400)

    return H


def serve(folder: str | None = None, port: int = PORT, open_browser: bool = True) -> None:
    f = Path(folder) if folder else newest()
    f = f if f.is_absolute() else ROOT / f
    if not (f / "key.json").exists():
        raise SystemExit(f"{f} is not a listening set (no key.json)")
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler(f))
    url = f"http://127.0.0.1:{port}/"
    print(f"voting on {f.name}: {url}  (votes save into {f / 'VOTES.md'}; Ctrl-C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.server_close()
