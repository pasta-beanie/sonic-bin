"""The radio (7 Dec 2026): sonic-bin on bnsh.io, for anyone, played from the Pi.

The Pi renders *fours*: four organisms from its living population (one for each part, chosen as the
live set chooses its opening four), heard together in the world exactly as an audition hears them,
RADIO_S long from after the opening build. The page on bnsh.io/sonic-bin/ plays them one after
another with a crossfade, like a radio, and shows which organism plays which part.

Visitors can vote + or - on each organism they hear and write a note under it. Each is counted on
the Pi:

  vote   one vote from a visitor (by "visitor"), straight into the nursery's inbox: the breeder
         counts it within a second
  kick   off since 7 Dec (Ben): the page has no kick button and the server refuses one. The kicks given
         before stay counted (a strong down-vote, VISITOR_KICK, that never retired anything)
  note   kept in the population's visitor-notes.jsonl (the Mac's pull brings it back for /notes).
         Visitors' notes are never shown on the page: nothing a stranger types is published

One vote per visitor per organism; a few notes each. A visitor is a salted hash of their
address (the raw address is never stored). The votes and notes themselves are given through
evo/verdicts.py, as Ben's on the habitat page are: it applies the silent-part rule (a part that makes
no sound in its world takes notes but no votes), keeps the notes and says whether a vote is counted.
This module keeps the radio's own rules (one vote each, how many notes, how often) and its ledger.

  python -m sonic_bin.evo.radio make [N]    render N fours now and add them (default [radio] per_run)
  python -m sonic_bin.evo.radio refill      the timer's cycle: per_run new fours, keep the newest target
  python -m sonic_bin.evo.radio serve       the public door: [radio] host:port (127.0.0.1:8771), which
                                            only the Cloudflare tunnel reaches (docs/radio.md)

The server answers:
  GET  /radio.json            the fours, newest first, each with its parts, its liner note (one plain
                              line from the genes, evo/liner.py), its ears line (what the mix sounds
                              like, ears_for) and the visitors' tallies
  GET  /fours/<id>.mp3        one four
  GET  /api/history           the last HISTORY fours that went on air, newest first: {"tracks": [...]},
                              each slim (id, made, seconds, key, liner, ears, parts' ids and gens) with
                              "on_air" true while its MP3 is still playable. "Played" means put on air
                              by the Pi (a station log): the Pi never knows what any listener heard
  GET  /stats.json            the nursery (running or not, living, births), every verdict counted and
                              crowd vs curator as two numbers (tools/crowd.public) and the
                              steward's diary's newest lines of tonight (diary_lines)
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
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from ..config import DEFAULTS as _SETTINGS, ROOT, population_root, section
from . import notes
from .verdicts import Silent, Verdicts, Visitor
from ..web.pages import LIMITS, Bad, PageHandler

RADIO_S = 90.0             # one four on the radio
SKIP_S = 32.0              # the opening build (accents come in at bar 7, 28 s): never on the radio
FADE_S = 4.0               # each four fades in and out over this; the page crossfades on top
RADIO_LUFS = -16.0         # a little under the old clip page's -15: listened to, not judged on a phone (taste call)
TARGET = _SETTINGS["radio"]["target"]      # 10:               # fours the radio holds
HISTORY = 20               # fours /api/history remembers (page/history.json, rewritten by each refill)
PER_RUN = _SETTINGS["radio"]["per_run"]    # 1:               # fours made per refill (one at a time: two in a row took the Pi to 78.5 °C, 7 Dec)
HOT_C = 68.0               # no rendering above this (the nursery pauses at 80; a render adds several degrees)
VISITOR_KICK = -2          # a visitor's kick, while there were kicks: a strong down-vote, never a retire
KICKS = False              # visitors can't kick (Ben, 7 Dec); the kicks given before stay counted
KICK_WHY = "visitor kick on the bnsh.io radio"
NOTES_PER_ORGANISM = 3     # per visitor
POSTS_PER_HOUR = 60        # per visitor, every kind
ORIGINS = ("https://bnsh.io", "https://www.bnsh.io", "http://localhost:5173", "http://localhost:5174",
           "http://127.0.0.1:5173", "http://127.0.0.1:5174")      # the site, and its dev server on the Mac
ROLES = ("drone", "pad", "texture", "accents")
FOUR_ID = re.compile(r"r\d{10}[a-f0-9]{4}")
GID = re.compile(r"[a-z][a-z0-9_]{1,39}")
MID = re.compile(r"[vn][0-9a-f]{11}|[0-9a-f]{12}")   # a note's (n...), a vote's (the mailbox's; v... before 7 Dec)
CACHE_S = 15.0             # radio.json and stats.json are kept this long in memory: light on the Pi
                           # however many listeners ask (a verdict clears them, so tallies stay true)


def conf() -> dict:
    R = section("radio")
    return {"root": population_root(), "page": ROOT / R["page"],
            "host": R["host"], "port": int(R["port"]),
            "target": int(R["target"]), "per_run": int(R["per_run"]),
            "origins": tuple(R["origins"] or ORIGINS)}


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
    parts, fossils = {}, {}
    for role in ROLES:
        gid = four[role]
        parts[role] = {"id": gid, "gen": pop.lineage.get(gid, {}).get("generation", 0),
                       "silent": g.silent(role) if g is not None else None,
                       "family": family_for(pop, gid, fossils)}
    t = pop.genome(four["drone"]).get("tuning", {})
    key = f"{t.get('mode', '')} on {float(t.get('root_hz', 0)):.0f} Hz".strip()
    item = {"id": fid, "made": int(time.time()), "seconds": RADIO_S, "key": key, "parts": parts,
            "liner": liner_for(pop, four, parts)}
    heard = ears_for(a, r.sr)
    if heard:
        item["ears"] = heard
    return item


def ears_for(audio, sr: int, hot_c: float = HOT_C) -> str:
    """What the four sounds like, from Ears listening to the 90 s mix just rendered (still in memory):
    one line of plain words (ears/describe.for_radio). About 15 s of one core on the Pi, +4 °C at most
    (8 Dec). Skipped above hot_c and on any failure: "" and the four goes on air without it."""
    t = temperature()
    if t is not None and t > hot_c:
        print(f"no ears line: {t:.0f} °C", file=sys.stderr, flush=True)
        return ""
    try:
        from ..ears.describe import for_radio
        from ..ears.features import analyse
        from .fitness import metrics
        return for_radio(metrics(analyse(audio, sr, None), len(audio) / sr))[:200]
    except Exception as ex:
        print("no ears line:", ex, file=sys.stderr, flush=True)
        return ""


def family_for(pop, gid: str, fossils: dict | None = None) -> list:
    """An organism's parents and grandparents for the page's family tree strip, small: [{"id", "gen",
    "parents": [{"id", "gen"}]}], [] for a founder. Read from the record in play, and from the fossils
    only for an ancestor that has left it. `fossils` is a dict shared by the four parts of one four, so
    the archive is read once per four and dropped after it. gen is None for an ancestor found in neither.
    Nothing but ids and generations: no fitness, votes or notes."""
    fossils = {} if fossils is None else fossils

    def entry(x: str) -> dict:
        if x in pop.lineage:
            return pop.lineage[x]
        if "all" not in fossils:
            from .population import history
            fossils["all"] = history(pop.root)
        return fossils["all"].get(x, {})

    def gen(x: str):
        g = entry(x).get("generation")
        return int(g) if isinstance(g, (int, float)) else None

    try:
        return [{"id": p, "gen": gen(p),
                 "parents": [{"id": q, "gen": gen(q)} for q in list(entry(p).get("parents") or [])[:2]]}
                for p in list(entry(gid).get("parents") or [])[:2]]
    except Exception as ex:                          # a four goes on air with or without its family
        print("no family:", ex, file=sys.stderr, flush=True)
        return []


def liner_for(pop, four: dict, parts: dict) -> str:
    """The four's liner note (evo/liner.py): one plain line from the four organisms' genes alone (no
    listening, so no heat). "" if it can't be written: a four goes on air with or without one."""
    try:
        from . import liner
        return liner.line({r: pop.genome(four[r]) for r in ROLES}, {r: parts[r].get("silent") for r in ROLES})
    except Exception as ex:
        print("no liner note:", ex, file=sys.stderr, flush=True)
        return ""


def read_list(page: Path) -> list:
    try:
        return json.loads((Path(page) / "radio.json").read_text())
    except (OSError, ValueError):
        return []


def write_list(page: Path, items: list, name: str = "radio.json") -> None:
    page.mkdir(parents=True, exist_ok=True)
    tmp = page / f".{name}.{os.getpid()}.part"
    tmp.write_text(json.dumps(items))
    tmp.replace(page / name)                            # whole: the server reads it meanwhile


def slim(four: dict) -> dict:
    """A four as the history keeps it: only what radio.json already publishes, and of each part only
    its id and generation (no family, no visitors' tallies)."""
    out = {k: four[k] for k in ("id", "made", "seconds", "key", "liner", "ears") if k in four}
    out["parts"] = {r: {"id": p.get("id"), "gen": p.get("gen")} for r, p in (four.get("parts") or {}).items()}
    return out


def read_history(page: Path) -> list:
    try:
        items = json.loads((Path(page) / "history.json").read_text())
    except (OSError, ValueError):
        return []
    return [f for f in items if isinstance(f, dict) and "id" in f] if isinstance(items, list) else []


def write_history(page: Path, on_air: list) -> None:
    """The fours on air now, then the history before, without repeats, the newest HISTORY. Built from the
    whole playlist on air, so a write that was lost is made good by the next refill."""
    seen, out = set(), []
    for f in [slim(f) for f in on_air] + read_history(page):
        if f["id"] not in seen:
            seen.add(f["id"])
            out.append(f)
    write_list(page, out[:HISTORY], "history.json")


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
    try:
        write_history(page, keep)
    except Exception as ex:                              # the history never stops the radio
        print("no history:", ex, file=sys.stderr, flush=True)
    for f in gone:
        (page / "fours" / f"{f['id']}.mp3").unlink(missing_ok=True)
    return {"made": [f["id"] for f in made], "dropped": [f["id"] for f in gone], "on_air": len(keep),
            "errors": errors}


# --- the visitors' verdicts ---------------------------------------------------------------------
Refused = Bad              # a verdict refused: code and why (web/pages.py)


class Ledger:
    """Every verdict visitors gave, one JSON line each (page/verdicts.jsonl), and the rules on them:
    one vote or kick per visitor per organism, NOTES_PER_ORGANISM notes, POSTS_PER_HOUR posts."""

    def __init__(self, page: Path, root: Path):
        self.page, self.root = Path(page), Path(root)
        self.verdicts = Verdicts(self.root, main_root=self.root)   # the nursery's inbox here; the radio has no donors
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
            raw = self.path.read_bytes()
        except OSError:
            return []
        out = []
        for s in raw.split(b"\n"):           # a damaged line (bad bytes or bad json) is skipped, the rest still count
            try:
                s = s.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if not s.strip():
                continue
            try:
                out.append(json.loads(s))
            except ValueError:
                continue
        return out

    def visitor(self, address: str) -> str:
        return hashlib.sha256(self.salt + address.encode()).hexdigest()[:16]

    def _rate(self, who: str) -> None:
        q = self._posts.setdefault(who, deque())
        now = time.time()
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= POSTS_PER_HOUR:
            raise Refused(429, "that's a lot of verdicts for one hour: try again later")

    def give(self, who: str, four: dict, role: str, gid: str, kind: str, v: int = 0, text: str = "") -> dict:
        """Check one verdict against the four it was heard in and the radio's rules, then give it."""
        if role not in ROLES or four["parts"].get(role, {}).get("id") != gid:
            raise Refused(400, "that organism isn't playing that part in this four")
        if kind == "kick" and not KICKS:
            raise Refused(400, "kicks are off on the radio: vote − instead")
        if kind not in ("vote", "note"):
            raise Refused(400, "a verdict is a vote or a note")
        text = notes.visitor_text(text)              # a stranger's text, as it will be kept (control characters out, 500 max)
        if kind == "note" and not text:
            raise Refused(400, "an empty note")
        silent = four["parts"][role].get("silent") or ""
        visitor = Visitor(who, four["id"])
        with self._lock:
            self._rate(who)                              # refused verdicts (409, 429) use none of the hour's budget
            mine = [r for r in self.rows if r["who"] == who and r["id"] == gid]
            if kind == "vote":
                if v not in (1, -1):
                    raise Refused(400, "a vote is + or -")
                if any(r["kind"] in ("vote", "kick") for r in mine):
                    raise Refused(409, "you've already judged this organism")
                try:
                    d = self.verdicts.judge(gid, v, role, "ambient", "", silent, visitor)
                except Silent:
                    raise Refused(409, f"this part makes no sound here ({silent} plays instead): a note only") from None
                mid, row = d["mid"], {"kind": "vote", "value": v}
            else:
                if sum(r["kind"] == "note" for r in mine) >= NOTES_PER_ORGANISM:
                    raise Refused(429, "that's enough notes on this organism")
                try:
                    self.verdicts.judge(gid, 0, role, "ambient", text, silent, visitor)
                except ValueError:
                    raise Refused(400, "an empty note") from None
                mid, row = "n" + uuid.uuid4().hex[:11], {"kind": "note"}
            self._posts[who].append(time.time())         # only a verdict that is given uses the budget
            row.update(id=gid, role=role, four=four["id"], who=who, mid=mid, t=round(time.time(), 3))
            self.page.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a+b") as f:         # a torn line with no newline must not swallow this row
                f.seek(0, 2)
                size = f.tell()
                lead = b""
                if size:
                    f.seek(size - 1)
                    lead = b"" if f.read(1) == b"\n" else b"\n"
                f.write(lead + (json.dumps(row) + "\n").encode("utf-8"))
            self.rows.append(row)
        return {"mid": mid, "kind": kind, "id": gid, "state": "counted" if kind == "note" else "sent"}

    def states(self, mids: list) -> dict:
        """sent (in the nursery's inbox) or counted (the breeder has it); notes are kept at once."""
        known = {r["mid"]: r for r in self.rows}
        mine = [m for m in mids if m in known]
        votes = self.verdicts.status([m for m in mine if known[m]["kind"] != "note"])
        return {m: votes.get(m, "counted") for m in mine}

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


DIARY_FILE = "steward-diary.json"   # put in the population by the Mac's Pi sync (tools/pi_sync.tell_diary)
DIARY_HOURS = 12.0                  # "tonight": older lines are not shown
DIARY_LINES = 2


def diary_lines(root: Path, now: float | None = None) -> list:
    """The steward's diary for the page's footer: the newest DIARY_LINES lines of the last DIARY_HOURS,
    [{"time": "21:14", "text": "..."}], oldest first; [] when the steward hasn't acted tonight (or the
    Mac never sent any). Only the steward's own sentences: plain text, cut to 200 characters."""
    now = time.time() if now is None else now
    try:
        lines = json.loads((Path(root) / DIARY_FILE).read_text()).get("lines", [])
        out = []
        for ln in lines:
            t, hm, text = float(ln["t"]), str(ln["time"]), str(ln["text"]).strip()
            if text and now - DIARY_HOURS * 3600 <= t <= now + 300 and re.fullmatch(r"\d\d:\d\d", hm):
                out.append({"time": hm, "text": text[:200]})
        return out[-DIARY_LINES:]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return []


def crowd_line(root: Path) -> dict | None:
    """Crowd vs curator, the public half (tools/crowd.public): {"agreed", "of"} over the last organisms
    Ben and the listeners both decided on. Totals only. None if it can't be read: the page leaves it out."""
    try:
        from ..tools.crowd import public
        return public(root)
    except Exception as ex:
        print("no crowd line:", ex, file=sys.stderr, flush=True)
        return None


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


class Handler(PageHandler):
    server_version = "sonic-bin-radio"
    sys_version = ""

    def __init__(self, *a, page: Path, root: Path, ledger: Ledger, origins: tuple, answers: Answers, **k):
        self.page, self.root, self.ledger, self.origins, self.answers = page, root, ledger, origins, answers
        super().__init__(*a, **k)

    def extra_headers(self):
        """CORS: the site (bnsh.io, ORIGINS) may read every answer."""
        o = self.headers.get("Origin")
        if o in self.origins:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")

    def _who(self) -> str:
        # Behind the tunnel every connection comes from 127.0.0.1; Cloudflare names the visitor
        addr = self.client_address[0]
        if addr in ("127.0.0.1", "::1") and self.headers.get("CF-Connecting-IP"):
            addr = self.headers["CF-Connecting-IP"].strip()[:64]
        return self.ledger.visitor(addr)

    def do_OPTIONS(self):
        self.send_response(204)
        self.extra_headers()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_GET(self):
        path, _, q = self.path.partition("?")
        if path == "/radio.json":
            return self.reply_json(code=200, obj=self.answers.get(path, self._radio))
        if path == "/stats.json":
            return self.reply_json(code=200, obj=self.answers.get(path, self._stats))
        if path == "/verdicts.json":
            mids = [m for m in parse_qs(q).get("mids", [""])[0].split(",") if re.fullmatch(MID, m)]
            return self.reply_json(code=200, obj=self.ledger.states(mids[:100]))
        if path == "/api/history":
            return self.reply_json(code=200, obj=self.answers.get(path, self._history), cache="public, max-age=60")
        m = re.fullmatch(r"/fours/(r\d{10}[a-f0-9]{4})\.mp3", path)
        if m and (f := self.page / "fours" / f"{m.group(1)}.mp3").is_file():
            return self.reply(200, f.read_bytes(), "audio/mpeg", cache="public, max-age=604800, immutable")
        self.reply_json(code=404, obj={"error": "not here"})

    def _radio(self) -> list:
        items = read_list(self.page)
        ids = {p["id"] for f in items for p in f["parts"].values()}
        tal = self.ledger.tallies(ids)
        for f in items:
            for p in f["parts"].values():
                p["visitors"] = tal.get(p["id"], {"up": 0, "down": 0, "kicks": 0, "notes": 0})
        return items

    def _history(self) -> dict:
        on_air = read_list(self.page)
        ids = {f["id"] for f in on_air}
        tracks = [slim(f) for f in (read_history(self.page) or on_air)[:HISTORY]]   # none yet: what's on air
        for f in tracks:
            f["on_air"] = f["id"] in ids
        return {"tracks": tracks}

    def _stats(self) -> dict:
        from .pi_pages import nursery_state
        return {"nursery": nursery_state(), **nursery_numbers(self.root),
                "verdicts": self.ledger.totals(), "on_air": len(read_list(self.page)),
                "crowd": crowd_line(self.root), "diary": diary_lines(self.root)}

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/verdict":
            return self.reply_json(code=404, obj={"error": "not here"})
        o = self.headers.get("Origin")
        if o and o not in self.origins:
            return self.reply_json(code=403, obj={"error": "not from this page"})
        try:
            d = self.read_json(LIMITS["radio verdict"])
        except Bad as e:
            return self.refuse(e)
        try:
            fid, role, gid, kind = str(d["four"]), str(d["role"]), str(d["id"]), str(d["kind"])
            v = int(d.get("v", 0))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):   # OverflowError: "v": 1e999
            return self.reply_json(code=400, obj={"error": "not a verdict"})
        if not FOUR_ID.fullmatch(fid) or not GID.fullmatch(gid):
            return self.reply_json(code=400, obj={"error": "not a verdict"})
        four = next((f for f in read_list(self.page) if f["id"] == fid), None)
        if four is None:
            return self.reply_json(code=410, obj={"error": "that four has gone off air"})
        try:
            out = self.ledger.give(self._who(), four, role, gid, kind, v, d.get("text", ""))
            self.answers.clear()                         # the tallies changed
            return self.reply_json(code=200, obj=out)
        except Bad as e:
            return self.refuse(e)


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
