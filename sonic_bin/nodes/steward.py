"""The steward (7 Dec): hold the four by default; when the mix stays out of its healthy range, audition
one compatible organism in one part, keep it if it helped, put the old one back if it didn't.

It listens to the finished mix (what the speakers get) and never to votes or TouchDesigner: it
decides with neither. It acts only through the group's own swap path (Group.offer + Group.kick: the
newcomer comes in at the next bar line and crossfades over XFADE_S, as every swap does), and it
runs off the audio thread: check() is handed the last WINDOW_S of audio and the group, reads them,
and may hand the group an offer, like the breeder's newcomers.

  hold       the default. Nothing is judged while the music settles: SETTLE_S after an entrance,
             a chord change or a swap (the crossfade plus the 12 s room's tail). Quiet is a state,
             not a fault: a window under QUIET_DB is never judged.
  audition   a condition (low-mid build-up over the healthy range, or too little spectral
             movement under it) held for SUSTAIN checks in a row, after settling: one part that
             condition points at, off cooldown, gets one candidate (the population's organism for that
             part that best answers the condition). Rarely, in a long healthy hold, an exploratory
             audition of a random part (so the music can still surprise).
  judge      once the newcomer has settled, its windows are compared with the ones before it: the
             condition's measure better by MARGIN and the mix's health kept (no new peak problem, no
             loudness jump up) -> keep; worse, or health lost -> revert; neither by DEADLINE_S
             after settling -> revert (ambiguous: back to what was known).
  revert     the previous organism is offered back through the same swap path.
  cooldown   a part the steward touched is left alone for COOLDOWN_S (keep or revert), so it never
             swaps one slot back and forth.

mode "shadow": it decides and logs exactly as it would, and acts on nothing. "act": it acts. Every
decision is logged as (time s, what, part, why, numbers). Given a diary (nodes/diary.py), an acting
steward also has each audition, keep and revert written down as one plain sentence.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

WINDOW_S = 20.0                 # the audio each check looks at
SETTLE_S = 24.0                 # after an entrance, chord change or swap: the crossfade (8 s) + the room's tail (12 s) + a little
SUSTAIN = 3                     # a condition must hold this many checks in a row (a check a bar: ~12 s)
COOLDOWN_S = 150.0
DEADLINE_S = 60.0               # an audition with no clear verdict this long after settling goes back
MARGIN = {"lowmid": 0.8, "movement": 0.08}   # how much better (dB, share) counts as an improvement
QUIET_DB = -50.0                # a window this quiet (RMS dBFS) is quiet, and quiet is allowed
EXPLORE_AFTER_S = 180.0         # an exploratory audition only after this long holding, healthy
EXPLORE_P = 0.04                # ... and then with this chance a check
LOUDER_MAX_DB = 3.0             # a kept newcomer may not make the mix this much louder
PEAK_MAX_DB = -1.5              # nor push its peaks over this (before the speakers' limiter at -1)
# the healthy range (calibrated on the original world, 7 Dec: tools/steward_run.py calibrate; Ben's saved
# four, his last reaction's four and config.toml's donors, seed 17, 300 s each, 195 windows after the
# opening): low-mid share's 95th percentile (-2.9 dB) + 1 dB; movement's 5th percentile (2.28) x 0.8
HEALTHY = {"lowmid_max_db": -1.9, "movement_min": 1.82}
# which parts a condition points at, likeliest first (low-mid: by where each part sits, register_hz)
SUSPECTS = {"movement": ("texture", "accents", "pad")}
LOWMID_HZ = 250.0
BANDS = np.geomspace(50.0, 6000.0, 25)


def measures(x: np.ndarray, sr: int) -> dict:
    """A window's numbers: level and peak (dBFS), low-mid share (150-400 Hz of 30 Hz-8 kHz, dB) and
    spectral movement (mean change of 24 log bands' levels from one second to the next, dB per second,
    so a level change alone counts little)."""
    m = np.asarray(x, np.float64)
    m = m.mean(axis=1) if m.ndim == 2 else m
    rms = float(np.sqrt((m ** 2).mean())) if len(m) else 0.0
    out = {"level_db": round(20 * math.log10(max(1e-9, rms)), 2),
           "peak_db": round(20 * math.log10(max(1e-9, float(np.abs(x).max()) if len(m) else 0.0)), 2)}
    n = sr
    frames = len(m) // n
    if frames < 3:
        return {**out, "lowmid_db": None, "movement": None}
    f = np.fft.rfftfreq(n, 1 / sr)
    S = np.abs(np.fft.rfft(m[:frames * n].reshape(frames, n) * np.hanning(n), axis=1)) ** 2
    tot = S.sum(axis=0)
    full = tot[(f >= 30) & (f < 8000)].sum()
    low = tot[(f >= 150) & (f < 400)].sum()
    idx = np.searchsorted(f, BANDS)
    band = np.stack([S[:, a:b].sum(axis=1) for a, b in zip(idx[:-1], idx[1:])], axis=1)
    bdb = 10 * np.log10(band + 1e-20)
    bdb -= bdb.mean(axis=1, keepdims=True)                     # the shape, not the level
    mov = float(np.abs(np.diff(bdb, axis=0)).mean())
    return {**out, "lowmid_db": round(10 * math.log10(max(1e-20, low / max(1e-20, full))), 2), "movement": round(mov, 3)}


def departures(M: dict, healthy: dict = HEALTHY) -> list[str]:
    """The conditions this window is in ([]: healthy, or quiet)."""
    if M["level_db"] < QUIET_DB or M.get("lowmid_db") is None:
        return []
    bad = []
    if M["lowmid_db"] > healthy["lowmid_max_db"]:
        bad.append("lowmid")
    if M["movement"] < healthy["movement_min"]:
        bad.append("movement")
    return bad


def _better(cond: str, before: float, after: float) -> float:
    """How much better `after` is than `before` for this condition (positive: better)."""
    return (before - after) if cond == "lowmid" else (after - before) / max(1e-6, before)


def register_hz(role: str, g: dict, root: float) -> float:
    """Roughly where a part sits (Hz), from its genes and the key's root (organism.py's REGISTER: the
    drone on the root, the pad four times it, clouds and accents eight times, folded under the ceiling)."""
    s = g.get(role, {})
    if role == "drone":
        return root * 2 ** s.get("octave", 0) * 1.2
    if role == "pad":
        return root * 4 * 2 ** s.get("octave", 0) * 1.5
    hz = root * 8 * 2 ** (s.get("octave", 0) if role == "texture" else s.get("octave", 2) - 1)
    while hz > 800.0:
        hz /= 2
    return hz


def lowmid_suspects(group) -> list:
    """The parts likeliest to fill 150-400 Hz: nearest LOWMID_HZ (in octaves), louder first among equals."""
    root = float(getattr(getattr(group, "sc", None), "root", 55.0))
    rows = []
    for r, s in group.seats.items():
        g = s.node.genome
        d = abs(math.log2(max(1.0, register_hz(r, g, root)) / LOWMID_HZ))
        rows.append((d - 0.5 * float(g.get(r, {}).get("level", 0.3)), r))
    return [r for _, r in sorted(rows)]


def lean(cond: str, role: str, g: dict) -> float:
    """How well an organism's genes for `role` might answer a condition (higher: likelier to help):
    for low-mid build-up, a part that sits higher or quieter; for too little movement, a busier one."""
    s = g.get(role, {})
    if cond == "lowmid" and role in ("texture", "accents"):     # quieter, or an octave up out of the band
        return s.get("octave", 0) * 0.8 - 2.0 * s.get("level", 0.3)
    if cond == "lowmid":
        if role == "pad":
            return 0.5 * s.get("octave", 0) + (0.5 if s.get("voicing") == "spread" else 0) - s.get("level", 0.3) - 0.5 * (s.get("wave") == "saw")
        return -s.get("octave", 0) - s.get("level", 0.3) - 0.5 * s.get("fifth", 0.4) - 0.3 * s.get("warmth", 0.3)
    if role == "texture":
        return s.get("density_hz", 20) / 60 + s.get("shimmer", 0.4) + s.get("scan_jitter", 0.1) - s.get("cloud_s", 8) / 16
    if role == "accents":
        return s.get("per_min", 3) / 12 + s.get("level", 0.2)
    return s.get("lfo_depth", 0.5) / 1.5 + s.get("bright", 0.4)


@dataclass
class Audition:
    role: str
    cond: str                   # the condition that prompted it ("explore": no condition)
    old: str                    # the organism it replaced (what a revert brings back)
    new: str
    asked_at: float             # when the offer was made
    before: dict                # the prompting measure before (median of the last windows)
    settled_at: float | None = None
    after: list = field(default_factory=list)
    verdict: object = None      # cond "range" (the homeostat's last resort): a function, is the part in its range now?


class Steward:
    def __init__(self, pool: dict, mode: str = "shadow", seed: int = 1, healthy: dict | None = None, diary=None):
        """pool: part -> {id: genome}, the organisms it may audition (never written). mode: "shadow"
        (decide and log, act on nothing) or "act". diary: nodes/diary.Diary, told of every audition,
        keep and revert after it is decided (None: no diary); it only watches."""
        self.pool = pool
        self.mode = mode
        self.diary = diary
        self.rng = np.random.default_rng(seed + 4242)
        self.healthy = dict(healthy or HEALTHY)
        self.log: list = []
        self.history: list = []                 # (t, measures) of every check
        self.streak: dict = {}                  # condition -> checks in a row
        self.cool: dict = {}                    # part -> free again at
        self.aud: Audition | None = None
        self.since = 0.0                        # last change heard (entrance, chord, swap)
        self.hold_since = 0.0
        self.seen = (0, 0)                      # (chords, swaps) the group had at the last check
        self.genomes: dict = {}                 # id -> genome of everyone it has seen play (for reverts)
        self.own = True                         # False (the homeostat's, nodes/homeostat.py): it starts no audition by itself

    def _say(self, t: float, what: str, role: str | None, why: str, **nums) -> None:
        self.log.append({"t": round(t, 1), "what": what, "role": role, "why": why, "mode": self.mode, **nums})
        if self.diary is not None and what in ("audition", "keep", "revert"):
            self.diary.note(self.log[-1], self.aud)

    # --- every check (a bar) ----------------------------------------------------------
    def check(self, t: float, window: np.ndarray, sr: int, group) -> None:
        M = measures(window, sr)
        self.history.append((round(t, 2), M))
        for r, s in group.seats.items():
            self.genomes.setdefault(s.node.gid, s.node.genome)
        changes = (len(group.chords), len(group.swaps))
        entering = [r for r, s in group.seats.items() if not s.playing or s.age * 4.0 < SETTLE_S]
        if changes != self.seen:
            self.since = t
            self.seen = changes
        settled = t - self.since >= SETTLE_S and t >= WINDOW_S and not entering
        if self.aud is not None:
            self._judge(t, M, settled, group)
            return
        if not settled or not self.own:
            return
        conds = departures(M, self.healthy)
        for c in ("lowmid", "movement"):
            self.streak[c] = self.streak.get(c, 0) + 1 if c in conds else 0
        due = [c for c in ("lowmid", "movement") if self.streak[c] >= SUSTAIN]
        if due:
            cond = due[0]
            if self._audition(t, cond, group, M):
                return
            self._say(t, "hold", None, f"{cond} out of range but no part free to try (cooldown or no candidate)", **M)
            self.streak[cond] = 0
            return
        if t - self.hold_since >= EXPLORE_AFTER_S and not conds and self.rng.random() < EXPLORE_P:
            if self._audition(t, "explore", group, M):
                return
        if t - self.hold_since >= 60.0 and (not self.log or self.log[-1]["what"] != "hold" or t - self.log[-1]["t"] >= 120.0):
            self._say(t, "hold", None, "healthy" if not conds else f"{'/'.join(conds)} not yet sustained", **M)

    def _audition(self, t: float, cond: str, group, M: dict) -> bool:
        if cond == "explore":
            roles = list(self.rng.permutation(list(group.seats)))
        elif cond == "lowmid":
            roles = lowmid_suspects(group)
        else:
            roles = list(SUSPECTS.get(cond, ()))
        for role in roles:
            if self.cool.get(role, -1.0) > t:
                continue
            seat = group.seats[role]
            if not seat.playing or seat.offer is not None or group.silent(role):
                continue                            # (a part that makes no sound here can't be the cause)
            here = group.here()
            pool = [(gid, g) for gid, g in self.pool.get(role, {}).items() if gid not in here]
            if not pool:
                continue
            if cond == "explore":
                gid, g = pool[int(self.rng.integers(len(pool)))]
            else:
                gid, g = max(pool, key=lambda p: lean(cond, role, p[1]))
            before = self._recent(cond if cond != "explore" else None)
            self.aud = Audition(role, cond, seat.node.gid, gid, t, before)
            self.genomes[gid] = g
            self._say(t, "audition", role, f"{cond}: {seat.node.gid} -> {gid}" if cond != "explore"
                      else f"exploring in a healthy stretch: {seat.node.gid} -> {gid}", before=before, **M)
            if self.mode == "act":
                group.offer(role, gid, g, {"parents": [], "steward": cond})
                group.kick(role, seat.node.gid)
            else:                                   # shadow: it would have; nothing changes, so nothing to judge
                self.aud = None
                self.cool[role] = t + COOLDOWN_S
                self.hold_since = t
                self.streak = {}
            return True
        return False

    def try_part(self, t: float, role: str, why: str, group, verdict) -> bool:
        """The homeostat's last resort: audition one other organism (drawn at random) in this part.
        It is kept if verdict() says the part sits in its range with it and the mix stayed healthy,
        and the old one comes back if not. False: nobody to try, or the part is not free."""
        seat = group.seats[role]
        if self.aud is not None or self.cool.get(role, -1.0) > t or not seat.playing or seat.offer is not None:
            return False
        here = group.here()
        pool = [(gid, g) for gid, g in self.pool.get(role, {}).items() if gid not in here]
        if not pool:
            return False
        gid, g = pool[int(self.rng.integers(len(pool)))]
        self.aud = Audition(role, "range", seat.node.gid, gid, t, self._recent(None), verdict=verdict)
        self.genomes[gid] = g
        M = self.history[-1][1] if self.history else {}
        self._say(t, "audition", role, f"{why}: {seat.node.gid} -> {gid}", before=self.aud.before, **M)
        if self.mode == "act":
            group.offer(role, gid, g, {"parents": [], "steward": "range"})
            group.kick(role, seat.node.gid)
        else:
            self.aud = None
            self.cool[role] = t + COOLDOWN_S
        return True

    def _recent(self, cond: str | None, n: int = 3) -> dict:
        rows = [m for _, m in self.history[-n:] if m.get("lowmid_db") is not None]
        if not rows:
            return {}
        return {k: float(np.median([m[k] for m in rows])) for k in ("lowmid_db", "movement", "level_db", "peak_db")}

    def _judge(self, t: float, M: dict, settled: bool, group) -> None:
        a = self.aud
        swapped = group.seats[a.role].node.gid == a.new or self.mode == "shadow"
        if a.settled_at is None:
            if swapped and settled:
                a.settled_at = t
            elif t - a.asked_at > SETTLE_S + DEADLINE_S + 16.0:
                self._end(t, "revert", "the newcomer never settled in time", group)
            return
        if M.get("lowmid_db") is None:
            return
        a.after.append(M)
        if len(a.after) < SUSTAIN:
            return
        now = {k: float(np.median([m[k] for m in a.after[-SUSTAIN:]])) for k in ("lowmid_db", "movement", "level_db", "peak_db")}
        b = a.before
        healthy = now["peak_db"] <= max(PEAK_MAX_DB, b.get("peak_db", -99) + 0.5) and now["level_db"] - b.get("level_db", now["level_db"]) <= LOUDER_MAX_DB
        if a.cond == "range":                       # the homeostat's: is the part in its range with the newcomer?
            ok = a.verdict() if a.verdict is not None else None
            nums = {"before": {k: round(v, 3) for k, v in b.items()}, "after": {k: round(v, 3) for k, v in now.items()}}
            if not healthy:
                self._end(t, "revert", "the mix's health got worse", group, **nums)
            elif ok:
                self._end(t, "keep", "the part sits in its range with it and the mix stayed healthy", group, **nums)
            elif t - a.settled_at >= DEADLINE_S:
                self._end(t, "revert", "still out of its range with the newcomer: back to what was known", group, **nums)
            return
        if a.cond == "explore":                     # nothing to fix: it must not make either measure worse
            conds = departures(now, self.healthy)
            gain = min(_better("lowmid", b["lowmid_db"], now["lowmid_db"]) / MARGIN["lowmid"],
                       _better("movement", b["movement"], now["movement"]) / MARGIN["movement"])
            need = 0.0
            worse = not healthy or bool(conds) or gain <= -1.0
            better = not worse
        else:
            key = "lowmid_db" if a.cond == "lowmid" else "movement"
            gain = _better(a.cond, b[key], now[key])
            need = MARGIN[a.cond]
            better = healthy and gain >= need
            worse = (not healthy) or gain <= -need
        nums = {"before": {k: round(v, 3) for k, v in b.items()}, "after": {k: round(v, 3) for k, v in now.items()},
                "gain": round(gain, 3)}
        if a.cond == "explore" and better and len(a.after) >= 2 * SUSTAIN:
            self._end(t, "keep", "explored: the mix stayed healthy with it", group, **nums)
        elif a.cond != "explore" and better:
            self._end(t, "keep", f"{a.cond} improved by {gain:.2f} (needed {need}) and the mix stayed healthy", group, **nums)
        elif worse and len(a.after) >= SUSTAIN:
            why = "the mix's health got worse" if not healthy else (f"{a.cond} got worse by {-gain:.2f}" if a.cond != "explore"
                                                                    else "the mix got worse with it (low-mid up or movement down by more than the margin)")
            self._end(t, "revert", why, group, **nums)
        elif t - a.settled_at >= DEADLINE_S:
            self._end(t, "revert", f"no clear change by the deadline ({DEADLINE_S:.0f} s): back to what was known", group, **nums)

    def _end(self, t: float, what: str, why: str, group, **nums) -> None:
        a = self.aud
        self._say(t, what, a.role, why, **nums)
        if what == "revert" and self.mode == "act" and group.seats[a.role].node.gid == a.new:
            group.offer(a.role, a.old, self.genomes[a.old], {"parents": [], "steward": "revert"})
            group.kick(a.role, a.new)
        self.cool[a.role] = t + COOLDOWN_S
        self.aud = None
        self.hold_since = t
        self.streak = {}
