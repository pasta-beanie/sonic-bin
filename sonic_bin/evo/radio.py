"""The radio (7 Dec 2026): sonic-bin on bnsh.io, for anyone, played from the Pi.

The Pi renders *fours*: four organisms from its living population (one for each part, chosen as the
live set chooses its opening four), heard together in the world exactly as an audition hears them,
RADIO_S long from after the opening build. The page on bnsh.io/sonic-bin/ plays them one after
another with a crossfade, like a radio, and shows which organism plays which part.

Visitors can vote + or - on each organism they hear and write a note under it. Each is counted on
the Pi:

  vote   one vote from a visitor (by "visitor"), straight into the nursery's inbox: the breeder
         counts it within a second, exactly as a clip-page rating
  kick   off since 7 Dec (Ben): the page has no kick button and the server refuses one. The kicks given
         before stay counted (a strong down-vote, VISITOR_KICK, that never retired anything)
  note   kept in the population's visitor-notes.jsonl (the Mac's pull brings it back for /notes).
         Visitors' notes are never shown on the page: nothing a stranger types is published

One vote per visitor per organism; a few notes each. A visitor is a salted hash of their
address (the raw address is never stored). A part that makes no sound in its world takes notes but
no votes or kicks (GLOSSARY: Silent part), as on the habitat page.

  python -m sonic_bin.evo.radio make [N]    render N fours now and add them (default [radio] per_run)
  python -m sonic_bin.evo.radio refill      the timer's cycle: per_run new fours, keep the newest target
  python -m sonic_bin.evo.radio serve       the public door: [radio] host:port (127.0.0.1:8771), which
                                            only the Cloudflare tunnel reaches (docs/radio.md)

The server answers:
  GET  /radio.json            the fours, newest first, each with its parts and the visitors' tallies
  GET  /fours/<id>.mp3        one four
  GET  /stats.json            the nursery (running or not, living, births) and every verdict counted
  GET  /verdicts.json?mids=   how far each of this visitor's verdicts got: sent or counted
  POST /verdict               {"four", "role", "id", "kind": "vote" | "note", "v": 1 | -1, "text"}
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from ..config import ROOT, load
from .mailbox import InboxBox, line, vote

RADIO_S = 90.0             # one four on the radio
SKIP_S = 32.0              # the opening build (accents come in at bar 7, 28 s): never on the radio
FADE_S = 4.0               # each four fades in and out over this; the page crossfades on top
RADIO_LUFS = -16.0         # a little under the old clip page's -15: listened to, not judged on a phone (taste call)
TARGET = 10                # fours the radio holds
PER_RUN = 1                # fours made per refill (one at a time: two in a row took the Pi to 78.5 °C, 7 Dec)
HOT_C = 68.0               # no rendering above this (the nursery pauses at 80; a render adds several degrees)
VISITOR = "visitor"        # a visitor's vote is by this (evo/taste.py VISITOR_WEIGHT)
VISITOR_KICK = -2          # a visitor's kick, while there were kicks: a strong down-vote, never a retire
KICKS = False              # visitors can't kick (Ben, 7 Dec); the kicks given before stay counted
KICK_WHY = "visitor kick on the bnsh.io radio"
NOTES = "visitor-notes.jsonl"   # in the population, beside habitat-notes.jsonl
MAX_NOTE = 500
NOTES_PER_ORGANISM = 3     # per visitor
POSTS_PER_HOUR = 60        # per visitor, every kind
ORIGINS = ("https://bnsh.io", "https://www.bnsh.io", "http://localhost:5173", "http://localhost:5174",
           "http://127.0.0.1:5173", "http://127.0.0.1:5174")      # the site, and its dev server on the Mac
ROLES = ("drone", "pad", "texture", "accents")
FOUR_ID = re.compile(r"r\d{10}[a-f0-9]{4}")
GID = re.compile(r"[a-z][a-z0-9_]{1,39}")
CACHE_S = 15.0             # radio.json and stats.json are kept this long in memory: light on the Pi
                           # however many listeners ask (a verdict clears them, so tallies stay true)


def conf() -> dict:
    c = load()
    R = c.get("radio", {})
    return {"root": ROOT / c["nursery"]["root"], "page": ROOT / R.get("page", "renders/radio"),
            "host": R.get("host", "127.0.0.1"), "port": int(R.get("port", 8771)),
            "target": int(R.get("target", TARGET)), "per_run": int(R.get("per_run", PER_RUN)),
            "origins": tuple(R.get("origins", ORIGINS))}


# --- making fours -------------------------------------------------------------------------------
def pick_four(root: Path, rng=None) -> dict:
    """Four organisms (part -> id) from the living, as the live set picks its opening four: fitter and
    liked ones likelier, a different one for each part where there are enough."""
    from ..nodes.evolution import opening
    four = opening("ambient", {}, main=Path(root).parent.parent, rng=rng)
    if set(four) != set(ROLES):
        raise RuntimeError("the population has no living ambient organisms")
    return four


def temperature() -> float | None:
    from .overnight import THERMAL
    try:
        return int(THERMAL.read_text().strip()) / 1000.0
    except (OSError, ValueError):
        return None


def make_one(page: Path, root: Path, four: dict | None = None) -> dict:
    """Render one four into page/fours/<id>.mp3; returns its entry for radio.json."""
    import numpy as np
    from ..tools.safe_render import write as safe_write
    from . import audition
    from .population import Population
    four = dict(four or pick_four(root))
    r = audition.hear_four(four, SKIP_S + RADIO_S)
    if not r.healthy:
        raise RuntimeError(f"{four}: the safety muted it")
    a = r.audio[int(SKIP_S * r.sr):].copy()
    n = int(FADE_S * r.sr)
    ramp = np.linspace(0.0, 1.0, n)[:, None]
    a[:n] *= ramp
    a[-n:] *= ramp[::-1]
    fid = f"r{int(time.time()):010d}{secrets.token_hex(2)}"
    (page / "fours").mkdir(parents=True, exist_ok=True)
    wav = Path(tempfile.gettempdir()) / f"{fid}.wav"
    try:
        safe_write(wav, a, r.sr, lufs=RADIO_LUFS)         # limiter, checked (raises if it fails)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-b:a", "160k",
                        str(page / "fours" / f"{fid}.mp3")], check=True)
    finally:
        wav.unlink(missing_ok=True)
    g, pop = r.group, Population(root)
    parts = {}
    for role in ROLES:
        gid = four[role]
        parts[role] = {"id": gid, "gen": pop.lineage.get(gid, {}).get("generation", 0),
                       "silent": g.silent(role) if g is not None else None}
    t = pop.genome(four["drone"]).get("tuning", {})
    key = f"{t.get('mode', '')} on {float(t.get('root_hz', 0)):.0f} Hz".strip()
    return {"id": fid, "made": int(time.time()), "seconds": RADIO_S, "key": key, "parts": parts}


def read_list(page: Path) -> list:
    try:
        return json.loads((Path(page) / "radio.json").read_text())
    except (OSError, ValueError):
        return []


def write_list(page: Path, items: list) -> None:
    page.mkdir(parents=True, exist_ok=True)
    tmp = page / f".radio.json.{os.getpid()}.part"
    tmp.write_text(json.dumps(items))
    tmp.replace(page / "radio.json")                    # whole: the server reads it meanwhile


def refill(page: Path, root: Path, target: int = TARGET, per_run: int = PER_RUN, hot_c: float = HOT_C) -> dict:
    """per_run new fours (fewer if the Pi is hot), newest first, keeping the newest `target`."""
    made, errors = [], []
    for _ in range(per_run):
        t = temperature()
        if t is not None and t > hot_c:
            errors.append(f"{t:.0f} °C: too warm to render")
            break
        try:
            made.append(make_one(page, root))
            print("made", made[-1]["id"], made[-1]["parts"]["drone"]["id"], file=sys.stderr, flush=True)
        except Exception as ex:                          # one bad four never stops the radio
            errors.append(str(ex))
    items = made[::-1] + read_list(page)
    keep, gone = items[:target], items[target:]
    write_list(page, keep)
    for f in gone:
        (page / "fours" / f"{f['id']}.mp3").unlink(missing_ok=True)
    return {"made": [f["id"] for f in made], "dropped": [f["id"] for f in gone], "on_air": len(keep),
            "errors": errors}


# --- the visitors' verdicts ---------------------------------------------------------------------
class Refused(Exception):
    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code, self.why = code, why


class Ledger:
    """Every verdict visitors gave, one JSON line each (page/verdicts.jsonl), and the rules on them:
    one vote or kick per visitor per organism, NOTES_PER_ORGANISM notes, POSTS_PER_HOUR posts."""

    def __init__(self, page: Path, root: Path):
        self.page, self.root = Path(page), Path(root)
        self.path = self.page / "verdicts.jsonl"
        self._lock = threading.Lock()
        self._posts: dict = {}                            # visitor -> deque of times
        self.rows = self._read()
        self.salt = self._salt()

    def _salt(self) -> bytes:
        p = self.page / ".visitor-salt"
        if not p.exists():
            self.page.mkdir(parents=True, exist_ok=True)
            p.write_text(secrets.token_hex(16))
            p.chmod(0o600)
        return p.read_text().strip().encode()

    def _read(self) -> list:
        try:
            return [json.loads(s) for s in self.path.read_text().splitlines() if s.strip()]
        except (OSError, ValueError):
            return []

    def visitor(self, address: str) -> str:
        return hashlib.sha256(self.salt + address.encode()).hexdigest()[:16]

    def _rate(self, who: str) -> None:
        q = self._posts.setdefault(who, deque())
        now = time.time()
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= POSTS_PER_HOUR:
            raise Refused(429, "that's a lot of verdicts for one hour: try again later")
        q.append(now)

    def give(self, who: str, four: dict, role: str, gid: str, kind: str, v: int = 0, text: str = "") -> dict:
        """Check one verdict against the four it was heard in and the rules, then count it."""
        if role not in ROLES or four["parts"].get(role, {}).get("id") != gid:
            raise Refused(400, "that organism isn't playing that part in this four")
        silent = four["parts"][role].get("silent")
        if kind == "kick" and not KICKS:
            raise Refused(400, "kicks are off on the radio: vote − instead")
        with self._lock:
            self._rate(who)
            mine = [r for r in self.rows if r["who"] == who and r["id"] == gid]
            if kind in ("vote", "kick"):
                if silent:
                    raise Refused(409, f"this part makes no sound here ({silent} plays instead): a note only")
                if any(r["kind"] in ("vote", "kick") for r in mine):
                    raise Refused(409, "you've already judged this organism")
                value = (1 if v > 0 else -1) if kind == "vote" else VISITOR_KICK
                if kind == "vote" and v not in (1, -1):
                    raise Refused(400, "a vote is + or -")
                why = KICK_WHY if kind == "kick" else f"{'+' if value > 0 else '-'} on the bnsh.io radio ({role})"
                mid = "v" + uuid.uuid4().hex[:11]
                InboxBox(self.root).send_lines([line(vote(gid, value, VISITOR, why), mid=mid)])
                row = {"kind": kind, "value": value}
            elif kind == "note":
                text = " ".join(str(text or "").split())[:MAX_NOTE]
                if not text:
                    raise Refused(400, "an empty note")
                if sum(r["kind"] == "note" for r in mine) >= NOTES_PER_ORGANISM:
                    raise Refused(429, "that's enough notes on this organism")
                mid = "n" + uuid.uuid4().hex[:11]
                d = {"kind": "note", "id": gid, "text": text, "role": role, "world": "ambient",
                     "four": four["id"], "visitor": who, "t": round(time.time(), 3)}
                with open(self.root / NOTES, "a", encoding="utf-8") as f:
                    f.write(json.dumps(d, ensure_ascii=False) + "\n")
                row = {"kind": "note"}
            else:
                raise Refused(400, "a verdict is a vote, a kick or a note")
            row.update(id=gid, role=role, four=four["id"], who=who, mid=mid, t=round(time.time(), 3))
            self.page.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            self.rows.append(row)
        return {"mid": mid, "kind": kind, "id": gid, "state": "counted" if kind == "note" else "sent"}

    def counted(self) -> set:
        try:
            return set(json.loads((self.root / "state.json").read_text()).get("counted", []))
        except (OSError, ValueError, AttributeError):
            return set()

    def states(self, mids: list) -> dict:
        """sent (in the nursery's inbox) or counted (the breeder has it); notes are kept at once."""
        counted, known = self.counted(), {r["mid"]: r for r in self.rows}
        out = {}
        for m in mids:
            r = known.get(m)
            if r is None:
                continue
            # the breeder remembers only its newest message ids: an older one it has long counted
            old = time.time() - r["t"] > 600
            out[m] = "counted" if r["kind"] == "note" or m in counted or old else "sent"
        return out

    def tallies(self, ids=None) -> dict:
        out = {}
        for r in self.rows:
            if ids is not None and r["id"] not in ids:
                continue
            t = out.setdefault(r["id"], {"up": 0, "down": 0, "kicks": 0, "notes": 0})
            if r["kind"] == "vote":
                t["up" if r["value"] > 0 else "down"] += 1
            elif r["kind"] == "kick":
                t["kicks"] += 1
            else:
                t["notes"] += 1
        return out

    def totals(self) -> dict:
        t = {"votes": 0, "kicks": 0, "notes": 0, "visitors": len({r["who"] for r in self.rows})}
        for r in self.rows:
            t[{"vote": "votes", "kick": "kicks", "note": "notes"}[r["kind"]]] += 1
        return t


# --- the public door ----------------------------------------------------------------------------
def nursery_numbers(root: Path) -> dict:
    try:
        st = json.loads((Path(root) / "state.json").read_text())
    except (OSError, ValueError):
        st = {}
    return {"living": len(st.get("living", [])), "births": st.get("births", st.get("counter", 0))}


class Answers:
    """The two answers every listener asks for, made at most once every CACHE_S."""

    def __init__(self):
        self._lock = threading.Lock()
        self._kept: dict = {}                             # path -> (made at, data)

    def get(self, path: str, make):
        with self._lock:
            hit = self._kept.get(path)
            if hit and time.monotonic() - hit[0] < CACHE_S:
                return hit[1]
        data = make()
        with self._lock:
            self._kept[path] = (time.monotonic(), data)
        return data

    def clear(self):
        with self._lock:
            self._kept.clear()


class Handler(BaseHTTPRequestHandler):
    server_version = "sonic-bin-radio"
    sys_version = ""

    def __init__(self, *a, page: Path, root: Path, ledger: Ledger, origins: tuple, answers: Answers, **k):
        self.page, self.root, self.ledger, self.origins, self.answers = page, root, ledger, origins, answers
        super().__init__(*a, **k)

    def _cors(self):
        o = self.headers.get("Origin")
        if o in self.origins:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")

    def _json(self, code: int, d, cache: str = "no-store"):
        body = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _who(self) -> str:
        # Behind the tunnel every connection comes from 127.0.0.1; Cloudflare names the visitor
        addr = self.client_address[0]
        if addr in ("127.0.0.1", "::1") and self.headers.get("CF-Connecting-IP"):
            addr = self.headers["CF-Connecting-IP"].strip()[:64]
        return self.ledger.visitor(addr)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_GET(self):
        path, _, q = self.path.partition("?")
        if path == "/radio.json":
            return self._json(200, self.answers.get(path, self._radio))
        if path == "/stats.json":
            return self._json(200, self.answers.get(path, self._stats))
        if path == "/verdicts.json":
            mids = [m for m in parse_qs(q).get("mids", [""])[0].split(",") if re.fullmatch(r"[vn][0-9a-f]{11}", m)]
            return self._json(200, self.ledger.states(mids[:100]))
        m = re.fullmatch(r"/fours/(r\d{10}[a-f0-9]{4})\.mp3", path)
        if m and (f := self.page / "fours" / f"{m.group(1)}.mp3").is_file():
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=604800, immutable")
            self._cors()
            self.end_headers()
            self.wfile.write(data)
            return
        self._json(404, {"error": "not here"})

    def _radio(self) -> list:
        items = read_list(self.page)
        ids = {p["id"] for f in items for p in f["parts"].values()}
        tal = self.ledger.tallies(ids)
        for f in items:
            for p in f["parts"].values():
                p["visitors"] = tal.get(p["id"], {"up": 0, "down": 0, "kicks": 0, "notes": 0})
        return items

    def _stats(self) -> dict:
        from .clip_server import nursery_state
        return {"nursery": nursery_state(), **nursery_numbers(self.root),
                "verdicts": self.ledger.totals(), "on_air": len(read_list(self.page))}

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/verdict":
            return self._json(404, {"error": "not here"})
        o = self.headers.get("Origin")
        if o and o not in self.origins:
            return self._json(403, {"error": "not from this page"})
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= 2048:
            return self._json(413 if n else 400, {"error": "too long"})
        try:
            d = json.loads(self.rfile.read(n))
            fid, role, gid, kind = str(d["four"]), str(d["role"]), str(d["id"]), str(d["kind"])
            v = int(d.get("v", 0))
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "not a verdict"})
        if not FOUR_ID.fullmatch(fid) or not GID.fullmatch(gid):
            return self._json(400, {"error": "not a verdict"})
        four = next((f for f in read_list(self.page) if f["id"] == fid), None)
        if four is None:
            return self._json(410, {"error": "that four has gone off air"})
        try:
            out = self.ledger.give(self._who(), four, role, gid, kind, v, d.get("text", ""))
            self.answers.clear()                         # the tallies changed
            return self._json(200, out)
        except Refused as e:
            return self._json(e.code, {"error": e.why})

    def log_message(self, fmt, *args):
        pass                                             # no visitor addresses in any log


def serve(page: Path, root: Path, host: str = "127.0.0.1", port: int = 8771, origins: tuple = ORIGINS):
    from functools import partial
    ledger = Ledger(page, root)
    return ThreadingHTTPServer((host, port), partial(Handler, page=Path(page), root=Path(root), ledger=ledger,
                                                     origins=tuple(origins), answers=Answers()))


def main(argv) -> int:
    c = conf()
    if argv[:1] == ["serve"]:
        srv = serve(c["page"], c["root"], c["host"], c["port"], c["origins"])
        print(f"the radio: http://{c['host']}:{c['port']}/radio.json", flush=True)
        srv.serve_forever()
        return 0
    if argv[:1] == ["make"]:
        n = int(argv[1]) if len(argv) > 1 else c["per_run"]
        print(json.dumps(refill(c["page"], c["root"], max(c["target"], n), n)))
        return 0
    if argv[:1] == ["refill"]:
        print(json.dumps(refill(c["page"], c["root"], c["target"], c["per_run"])))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
