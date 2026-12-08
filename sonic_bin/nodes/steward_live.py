"""The steward in the live set (7 Dec, Ben's choice): the session's main loop calls poll(), and once a
bar (BAR_S of audio) the steward (nodes/steward.py) is handed the last WINDOW_S the speakers got
(Ears' live ring) and the group playing, exactly as tools/steward_run.py hands them offline.

  config.toml [steward] mode   "off": no steward (the set plays exactly as before it existed)
                               "shadow": it decides and logs, and acts on nothing
                               "act": it auditions, keeps and reverts through the group's swap path

  config.toml [steward] homeostat = true   the homeostat steward (nodes/homeostat.py) in its place, in the
                               same mode: each part is heard on its own (a PartRing on the engine), rewired
                               when it leaves its range, and the steward's audition is its last resort.
                               false: the steward exactly as before, and nothing is added to the engine

Acting, each audition, keep and revert is one sentence in the steward's diary (nodes/diary.py), which
the habitat page shows under "what changed tonight". Its candidates are the population's living
organisms (never one Ben kicked out), read again every POOL_EVERY_S; nothing in the population is
written, and no vote, fitness or taste is touched.

It runs on the main thread, like the evolution's newcomers, so nothing it does is on the audio
thread. Anything that goes wrong in it is logged and the music plays on; after FAILS_MAX failures in
a row it stops for the session.
"""
from __future__ import annotations

import logging

import numpy as np

from ..config import filled

from .steward import WINDOW_S, Steward

log = logging.getLogger("sonic-bin")

MODES = ("off", "shadow", "act")
BAR_S = 4.0                 # a check this often, in audio time (as tools/steward_run.py)
POOL_EVERY_S = 300.0        # the candidates are read again this often
FAILS_MAX = 3
CHUNK_S = 1.0               # the ring is copied this much at a time (short copies: the audio thread never waits)
ROLES = ("drone", "pad", "texture", "accents")


def mode_of(cfg: dict | None) -> str:
    """[steward] mode, "off" for anything it does not know."""
    m = str(filled("steward", cfg)["mode"]).strip().lower()
    return m if m in MODES else "off"


def window(ring, f1: int, n: int, sr: int) -> np.ndarray | None:
    """The n frames before f1 of the live ring (ears/tap.RingWriter), or None if they are not all there."""
    f0, cap = f1 - n, ring.capacity
    if f0 < 0 or n > cap or f1 > ring.written:
        return None
    out = np.empty((n,) + tuple(ring.ring.shape[1:]), np.float32)
    step = max(1, int(CHUNK_S * sr))
    f = f0
    while f < f1:
        k = min(step, f1 - f, cap - f % cap)        # never across the ring's wrap
        out[f - f0: f - f0 + k] = ring.ring[f % cap: f % cap + k]
        f += k
    if ring.written - f0 > cap:                     # overwritten while copying
        return None
    return out


class LiveSteward:
    """console: the group's (nodes/console.py). ring: Ears' live ring. candidates: a function giving
    {id: genome} of the organisms it may audition (read only). mode: "shadow" or "act". sounding: a
    function saying whether the set is playing; while it is stopped nothing is checked, and it
    settles again (steward.SETTLE_S) once it plays."""

    def __init__(self, console, ring, sr: int, candidates, mode: str = "shadow", diary=None, seed: int = 1,
                 sounding=lambda: True, parts=None, rewires=None):
        self.console, self.ring, self.sr = console, ring, int(sr)
        self.parts, self.rewires = parts, rewires   # the homeostat's: each part's ring (None: the plain steward), its log
        self.candidates = candidates
        self.sounding = sounding    # is the set playing (not stopped)? A stopped set is never judged
        self.mode, self.diary, self.seed = mode, diary, seed
        self.steward: Steward | None = None
        self._group = None
        self._next = None           # the frame count the next check is due at
        self._pool_at = None        # audio time the candidates were last read
        self._said = 0              # how many of the steward's log entries have been logged
        self.fails = 0
        self.off = False

    def _pool(self) -> dict:
        both = dict(self.candidates() or {})
        return {r: both for r in ROLES}

    def poll(self) -> None:
        """Call often from the main thread: cheap until a bar of audio has passed."""
        if self.off:
            return
        try:
            self._poll()
        except Exception:
            self.fails += 1
            log.exception("steward: a check failed (%d of %d); the music plays on", self.fails, FAILS_MAX)
            if self.fails >= FAILS_MAX:
                self.off = True
                log.error("steward: stopped for this session after %d failures in a row", FAILS_MAX)

    def _poll(self) -> None:
        w = int(self.ring.written)
        bar = int(BAR_S * self.sr)
        if self._next is None:
            self._next = w + bar
        if w < self._next:
            return
        self._next = w + bar
        g = self.console.group()
        if g is None:
            self._group = self.steward = None
            return
        t = w / self.sr
        if g is not self._group or self.steward is None:       # a new group (start, reload): a new steward
            self._group = g
            if self.parts is not None:
                from .homeostat import Homeostat
                self.steward = Homeostat(self._pool(), mode=self.mode, seed=self.seed, diary=self.diary,
                                         rewires=self.rewires)
            else:
                self.steward = Steward(self._pool(), mode=self.mode, seed=self.seed, diary=self.diary)
            self.steward.since = self.steward.hold_since = t
            self._pool_at, self._said = t, 0
        elif t - self._pool_at >= POOL_EVERY_S and self.steward.aud is None:
            self.steward.pool = self._pool()
            self._pool_at = t
        if not self.sounding():
            self.steward.since = t
            return
        x = window(self.ring, w, int(WINDOW_S * self.sr), self.sr)
        if x is None:
            return
        if self.parts is not None:
            from .homeostat import RING_S
            self.steward.check(t, x, self.sr, g, self.parts.last(min(RING_S, self.parts.written / self.sr), self.sr))
        else:
            self.steward.check(t, x, self.sr, g)
        self.fails = 0
        for d in self.steward.log[self._said:]:
            if d["what"] != "hold":
                log.info("steward (%s): %s %s: %s", d["mode"], d["what"], d["role"] or "", d["why"])
        self._said = len(self.steward.log)


def for_session(cfg: dict, console, ring, sr: int, evolution, diary_path=None,
                sounding=lambda: True, engine=None, rewires_path=None) -> LiveSteward | None:
    """The live set's steward from config.toml [steward], or None: mode "off", no live ring, or no
    population to audition from (evolve = false)."""
    mode = mode_of(cfg)
    if mode == "off":
        return None
    if ring is None or evolution is None:
        log.warning("steward: %s asked for, but %s: no steward this session", mode,
                    "Ears' live tap is not running" if ring is None else "there is no population to audition from")
        return None
    from .diary import Diary

    def candidates() -> dict:
        out = {}
        for gid in evolution.pop.living():
            g = evolution.genome(gid)
            if g is not None:
                out[gid] = g
        return out

    parts = rewires = None
    if bool(filled("steward", cfg)["homeostat"]):
        if engine is None:
            log.warning("steward: the homeostat was asked for but there is no engine to listen to: the plain steward")
        else:
            from .homeostat import PartRing, Rewires
            parts = engine.parts_tap = PartRing(int(sr))
            rewires = Rewires(rewires_path) if mode == "act" else None
    log.info("steward: %s%s (config.toml [steward])", mode, ", as a homeostat" if parts is not None else "")
    return LiveSteward(console, ring, sr, candidates, mode=mode, diary=Diary(diary_path) if mode == "act" else None,
                       seed=int(filled("steward", cfg)["seed"]), sounding=sounding, parts=parts, rewires=rewires)
