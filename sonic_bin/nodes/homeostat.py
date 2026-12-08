"""The homeostat steward (8 Dec, Ben's design after Ashby's homeostat): each of the four parts has two
essential variables, its loudness and its brightness, heard on its own before the shared room, and a
safe range for each (RANGES, measured on a four Ben liked: tools/homeostat_run.py ranges).

  in range     nothing happens. Quiet is a state, not a fault: a part that makes no sound in its
               window is not judged.
  out          a variable outside its range at every check for GRACE_S: the part is rewired, Ashby's
               uniselector step. Three of its gains jump to random values (never a correction worked
               out from the error): its level (LEVEL_DB), its send to the shared room (x 2^-SEND_OCT
               to 2^SEND_OCT) and its coupling, a weight (-COUPLE_MAX..COUPLE_MAX dB per dB) on how
               far one other part, drawn at random, sits from the middle of its own loudness range.
               The new values glide in over a few seconds (engine: Engine.wire), so a jump is a
               shift, never a click.
  wait         WAIT_S for the glide and a full window of the new wiring, then it is checked again.
               In range: settled, and the wiring stays. Still out: another rewire, at once.
  last resort  FAILS_MAX rewires in a row without settling: the old steward's way (nodes/steward.py),
               one other organism auditioned in that part, kept if the part sits in its range with it
               and the mix stayed healthy, the old one put back if not. Either way the part is left
               alone for the steward's cooldown.

Brightness alone: a part's level, room send and coupling cannot move its own brightness (it is heard
before the room), so a part that is only too bright or too dark goes straight to the last resort after
GRACE_S: three level jumps that could not help would only sound like a fault.

A part whose organism changes (a swap of any kind) starts again from neutral wiring. mode "shadow":
it decides and logs, and touches nothing. Every rewire, settle and last resort is logged as an entry
and as one plain sentence (Rewires: logs/steward-rewires.txt, the Mac only; not the steward's diary,
which the public radio page shows).

It runs where the steward runs (the main thread live, between blocks offline): check() is handed the
last of the mix, the last of each part (PartRing) and the group.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .steward import COOLDOWN_S, SETTLE_S, Steward

log = logging.getLogger("sonic-bin")

ROLES = ("drone", "pad", "texture", "accents")
RING_S = 64                     # the parts' ring holds this much
WINDOW_S = {"drone": 20.0, "pad": 20.0, "texture": 20.0, "accents": 60.0}   # sparse accents: a longer look
GRACE_S = 45.0                  # out of range this long before a rewire
WAIT_S = 32.0                   # after a rewire: the glide (~9 s) and a window of the new wiring
FAILS_MAX = 3                   # rewires in a row without settling before the last resort
LEVEL_DB = (-12.0, 6.0)         # a rewired level lands anywhere in here (and coupling never takes it outside)
SEND_OCT = 1.0                  # a rewired room send: x0.5 .. x2 of the world's
COUPLE_MAX = 0.6                # a rewired coupling weight: dB of level per dB the other part is off its middle
COUPLE_REACH_DB = 6.0           # ... counted no further than this
QUIET_DB = -70.0                # a part's window under this makes no sound: not judged
BRIGHT_BAND = (30.0, 12000.0)
PATH = Path(__file__).resolve().parents[2] / "logs" / "steward-rewires.txt"

# The safe ranges: (low, high) of loudness (K-weighted, dB) and brightness (spectral centroid, Hz) for
# each part alone, before the room. Measured 8 Dec on Ben's saved four of 5 Dec 23:44 (a00716, a00724,
# a00557, a00715; three seeds, 300 s each, after the opening): the 5th to 95th percentile of the
# windows, widened by 2 dB and by a sixth of an octave. tools/homeostat_run.py ranges prints them.
# The accents have none: that four's accents organism never plays (a00715, 0 notes a minute), so accents
# are not judged until a liked session with accents gives them a range.
RANGES: dict = {
    "drone": {"loud_db": (-37.2, -27.2), "bright_hz": (47.0, 60.0)},
    "pad": {"loud_db": (-39.9, -29.8), "bright_hz": (232.0, 339.0)},
    "texture": {"loud_db": (-40.7, -29.1), "bright_hz": (334.0, 611.0)},
}


class PartRing:
    """The last RING_S of each part on its own (mono, before the room), written by the audio thread
    (Engine.parts_tap), read by the main thread: the same shape as Ears' live ring, one column a part."""

    def __init__(self, sr: int, seconds: float = RING_S, roles=ROLES):
        self.roles = tuple(roles)
        self.capacity = int(sr * seconds)
        self.ring = np.zeros((self.capacity, len(self.roles)), np.float32)
        self.written = 0
        self._row = np.zeros((8192, len(self.roles)), np.float32)

    def write(self, layer_buf: np.ndarray, parts: dict, n: int) -> None:
        """layer_buf: (layers, block, 2); parts: part -> its layers' indices. Audio thread."""
        if n > len(self._row):
            self._row = np.zeros((n, len(self.roles)), np.float32)
        row = self._row[:n]
        for j, r in enumerate(self.roles):
            ix = parts.get(r)
            if ix:
                row[:, j] = layer_buf[ix[0], :n].sum(axis=1)
                for i in ix[1:]:
                    row[:, j] += layer_buf[i, :n].sum(axis=1)
                row[:, j] *= 0.5
            else:
                row[:, j] = 0.0
        cap = self.capacity
        w = self.written % cap
        a = min(n, cap - w)
        self.ring[w:w + a] = row[:a]
        if n > a:
            self.ring[:n - a] = row[a:]
        self.written += n

    def last(self, seconds: float, sr: int) -> np.ndarray | None:
        """The last `seconds` (frames, parts), or None if that much has not been written yet."""
        n = int(seconds * sr)
        w = self.written
        if n > w or n > self.capacity:
            return None
        cap = self.capacity
        e = w % cap
        if e >= n:
            return self.ring[e - n:e].copy()
        return np.concatenate([self.ring[cap - (n - e):], self.ring[:e]])


_K: dict = {}


def part_measures(x: np.ndarray, sr: int) -> dict:
    """One part's window: loud_db (K-weighted mean level, the loudness scale without its gate) and
    bright_hz (the centre of its spectrum's energy, 30 Hz-12 kHz); both None when it makes no sound."""
    from scipy import signal
    from ..dsp.meter import k_weight_ba
    m = np.asarray(x, np.float64)
    if sr not in _K:
        _K[sr] = k_weight_ba(sr)
    b1, a1, b2, a2 = _K[sr]
    y = signal.lfilter(b2, a2, signal.lfilter(b1, a1, m))
    ms = float((y * y).mean()) if len(y) else 0.0
    loud = -0.691 + 10 * math.log10(max(1e-12, ms))
    if loud < QUIET_DB or len(m) < sr:
        return {"loud_db": None, "bright_hz": None}
    n = sr
    frames = len(m) // n
    S = (np.abs(np.fft.rfft(m[:frames * n].reshape(frames, n) * np.hanning(n), axis=1)) ** 2).sum(axis=0)
    f = np.fft.rfftfreq(n, 1 / sr)
    k = (f >= BRIGHT_BAND[0]) & (f < BRIGHT_BAND[1])
    tot = float(S[k].sum())
    bright = float((S[k] * f[k]).sum() / tot) if tot > 0 else None
    return {"loud_db": round(loud, 2), "bright_hz": None if bright is None else round(bright, 1)}


def outside(M: dict, rng: dict) -> list:
    """Which of a part's variables are out of its range, as (variable, "low" or "high"); [] in range,
    or silent."""
    out = []
    for key in ("loud_db", "bright_hz"):
        v, lim = M.get(key), rng.get(key)
        if v is None or not lim:
            continue
        if v < lim[0]:
            out.append((key, "low"))
        elif v > lim[1]:
            out.append((key, "high"))
    return out


@dataclass
class Wiring:
    level_db: float = 0.0
    send: float = 1.0
    other: str | None = None    # the part it listens to
    weight: float = 0.0         # dB of its level per dB the other is off the middle of its loudness range

    def neutral(self) -> bool:
        return self.level_db == 0.0 and self.send == 1.0 and self.weight == 0.0


@dataclass
class Watch:
    """What the homeostat remembers of one part."""
    gid: str = ""
    out_since: float | None = None
    wait_until: float = 0.0
    fails: int = 0              # rewires since it last sat in range
    last: dict | None = None    # its latest measures
    recent: tuple = ()          # its last three


NAMES = {"loud_db": {"low": "too quiet", "high": "too loud"}, "bright_hz": {"low": "too dark", "high": "too bright"}}


def _what(out: list) -> str:
    return " and ".join(NAMES[k][side] for k, side in out)


def _num(key: str, v: float) -> str:
    return f"{v:.1f} dB" if key == "loud_db" else f"{v:.0f} Hz"


def sentence(e: dict) -> str:
    """One homeostat entry in plain words."""
    what, role = e.get("what"), e.get("role") or "part"
    the = "the accents" if role == "accents" else f"the {role}"
    verb = "were" if role == "accents" else "was"
    if what == "rewire":
        w = e["wiring"]
        bits = [f"level {w['level_db']:+.1f} dB", f"room send x{w['send']:.2f}"]
        if w.get("other"):
            bits.append(f"listening to the {w['other']} ({w['weight']:+.2f})")
        k, side = e["out"][0]
        lo, hi = e["range"][k]
        return (f"{the} {verb} {_what(e['out'])} for {e['for_s']:.0f} s ({_num(k, e['measures'][k])}, safe "
                f"{_num(k, lo)} to {_num(k, hi)}), so I rewired {'them' if role == 'accents' else 'it'} "
                f"(try {e['fails']}): {', '.join(bits)}.")
    if what == "settled":
        n = e["fails"]
        return f"{the} settled after {n} rewire{'s' if n != 1 else ''} and I'm leaving the wiring as it is."
    if what == "last resort":
        if not e["fails"]:
            return (f"{the} {verb} {_what(e['out'])}, which no rewiring can change, so I'm trying another organism there.")
        return (f"{the} {verb} still {_what(e['out'])} after {e['fails']} rewires, so I'm going back to trying "
                f"another organism there.")
    if what == "reset":
        return f"{the} changed organism ({e.get('swap', '')}), so {'their' if role == 'accents' else 'its'} wiring went back to neutral."
    return ""


class Rewires:
    """The homeostat's own log, one plain line a decision (the Mac only)."""

    def __init__(self, path=None, now=time.time):
        self.path = Path(path) if path else PATH
        self.now = now
        self._lock = threading.Lock()

    def note(self, entry: dict) -> str | None:
        if entry.get("mode") != "act":
            return None
        try:
            text = sentence(entry)
            if not text:
                return None
            line = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.now())) + " " + text
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            return line
        except Exception:                       # the music never waits for a log
            log.exception("homeostat: a line could not be written")
            return None


class Homeostat:
    """pool, mode, seed, diary: the steward's (its last resort). ranges: part -> {"loud_db": (lo, hi),
    "bright_hz": (lo, hi)} (RANGES). rewires: Rewires, or None (the entries are still in .log)."""

    def __init__(self, pool: dict, mode: str = "shadow", seed: int = 1, ranges: dict | None = None,
                 diary=None, rewires=None, healthy: dict | None = None):
        self.mode = mode
        self.ranges = {r: dict(v) for r, v in (ranges or RANGES).items()}
        self.rewires = rewires
        self.steward = Steward(pool, mode=mode, seed=seed, healthy=healthy, diary=diary)
        self.steward.own = False                # it tracks, judges and reverts; it starts nothing by itself
        self.rng = np.random.default_rng(seed + 9191)
        self.log: list = []
        self.history: list = []                 # (t, {part: measures}) of every check
        self.wiring = {r: Wiring() for r in ROLES}
        self.sent: dict = {}
        self.watch = {r: Watch() for r in ROLES}

    # (what LiveSteward reads of a steward)
    @property
    def aud(self):
        return self.steward.aud

    @property
    def pool(self):
        return self.steward.pool

    @pool.setter
    def pool(self, v):
        self.steward.pool = v

    @property
    def since(self):
        return self.steward.since

    @since.setter
    def since(self, v):
        self.steward.since = v

    @property
    def hold_since(self):
        return self.steward.hold_since

    @hold_since.setter
    def hold_since(self, v):
        self.steward.hold_since = v

    def _say(self, t: float, what: str, role: str, **more) -> None:
        e = {"t": round(t, 1), "what": what, "role": role, "mode": self.mode, **more}
        e["why"] = sentence(e)
        self.log.append(e)
        if self.rewires is not None:
            self.rewires.note(e)

    # --- every check (a bar) ----------------------------------------------------------
    def check(self, t: float, window: np.ndarray, sr: int, group, parts: np.ndarray | None = None) -> None:
        """window: the last of the mix (the steward's). parts: the last RING_S or less of each part
        (frames, 4), ROLES' order; None: nothing of the parts is judged this check."""
        n0 = len(self.steward.log)
        self.steward.check(t, window, sr, group)
        self.log.extend(e for e in self.steward.log[n0:] if e["what"] != "hold")
        if parts is None:
            return
        M = {}
        for j, r in enumerate(ROLES):
            n = int(WINDOW_S[r] * sr)
            M[r] = part_measures(parts[-n:, j], sr) if len(parts) >= n else {"loud_db": None, "bright_hz": None}
        self.history.append((round(t, 2), M))
        for r in ROLES:
            self._part(t, r, M[r], group)
        self._send(group, M)

    def _part(self, t: float, r: str, M: dict, group) -> None:
        w, seat = self.watch[r], group.seats[r]
        w.last = M
        w.recent = (w.recent + (M,))[-3:]
        if seat.node.gid != w.gid:              # another organism: neutral wiring, and time to settle
            if w.gid and not self.wiring[r].neutral():
                self._say(t, "reset", r, swap=f"{w.gid} -> {seat.node.gid}")
            self.wiring[r] = Wiring()
            self.watch[r] = w = Watch(gid=seat.node.gid, last=M,      # (the first sight of a part: its seat's age says if it has settled)
                                      wait_until=t + SETTLE_S + WINDOW_S[r] if w.gid else 0.0)
        a = self.steward.aud
        if (a is not None and a.role == r) or not seat.playing or seat.age * 4.0 < SETTLE_S + WINDOW_S[r]:
            w.out_since = None
            return
        if t < w.wait_until:
            return
        if getattr(group, "quorum", {}).get(r, 1.0) < 0.99:     # backed off, or on its way (quorum sensing): its choice, no fault
            w.out_since = None
            return
        out = outside(M, self.ranges.get(r, {}))
        if not out:
            if w.fails and M.get("loud_db") is not None:
                self._say(t, "settled", r, fails=w.fails, measures=M, wiring=vars(self.wiring[r]).copy())
                w.fails = 0
            w.out_since = None
            return
        if w.out_since is None:
            w.out_since = t
        if not w.fails and t - w.out_since < GRACE_S:
            return
        if self.steward.cool.get(r, -1.0) > t:  # just auditioned there: left alone
            return
        rng = {k: list(self.ranges[r][k]) for k, _ in out}
        if w.fails >= FAILS_MAX or (not w.fails and all(k == "bright_hz" for k, _ in out)):   # (see "brightness alone")
            self._last_resort(t, r, out, M, rng, group)
            return
        others = [o for o in ROLES if o != r and group.seats[o].playing and self.ranges.get(o, {}).get("loud_db")]
        other = others[int(self.rng.integers(len(others)))] if others else None
        new = Wiring(level_db=round(float(self.rng.uniform(*LEVEL_DB)), 1),
                     send=round(float(2.0 ** self.rng.uniform(-SEND_OCT, SEND_OCT)), 2),
                     other=other, weight=round(float(self.rng.uniform(-COUPLE_MAX, COUPLE_MAX)), 2) if other else 0.0)
        w.fails += 1
        self.wiring[r] = new
        w.wait_until = t + WAIT_S
        self._say(t, "rewire", r, out=out, measures=M, range=rng, for_s=t - w.out_since, fails=w.fails,
                  wiring=vars(new).copy())

    def _last_resort(self, t: float, r: str, out: list, M: dict, rng: dict, group) -> None:
        w = self.watch[r]
        self._say(t, "last resort", r, out=out, measures=M, range=rng, fails=w.fails)
        if w.fails:                             # the wiring that did not help goes back to neutral
            self.wiring[r] = Wiring()
        w.fails = 0
        w.out_since = None

        def verdict() -> bool | None:           # is the part in its range with the newcomer?
            rows = [m for m in self.watch[r].recent if m.get("loud_db") is not None]
            if not rows:
                return None
            return not any(outside(m, self.ranges.get(r, {})) for m in rows)

        n0 = len(self.steward.log)
        if not self.steward.try_part(t, r, f"{r} {_what(out)} after rewires", group, verdict):
            self.steward.cool[r] = t + COOLDOWN_S          # nobody to try: left alone for a while all the same
        self.log.extend(self.steward.log[n0:])

    def level_db(self, r: str, M: dict) -> float:
        """Part r's level now: its wiring's, plus its coupling to the part it listens to."""
        w = self.wiring[r]
        x = w.level_db
        lim = self.ranges.get(w.other or "", {}).get("loud_db")
        v = (M.get(w.other) or {}).get("loud_db") if w.other else None
        if w.weight and lim and v is not None:
            off = max(-COUPLE_REACH_DB, min(COUPLE_REACH_DB, v - 0.5 * (lim[0] + lim[1])))
            x += w.weight * off
        return round(max(LEVEL_DB[0], min(LEVEL_DB[1], x)), 2)

    def _send(self, group, M: dict) -> None:
        """Hand the group each part's level and room send, when they changed (acting only)."""
        if self.mode != "act":
            return
        for r in ROLES:
            want = (self.level_db(r, M), self.wiring[r].send)
            if self.sent.get(r, (0.0, 1.0)) != want:      # (never rewired: never sent, the sound untouched)
                group.wire(r, *want)
                self.sent[r] = want
