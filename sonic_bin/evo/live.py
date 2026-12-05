"""The breeder's live side (main process): it starts and stops the breeder process and picks
which living organism comes next. The four nodes use it (sonic_bin/nodes/evolution.py), each
style on its own population; on the Mac the Pi breeds chip and this side only reads its copy.

Who comes next: the newest offspring not yet heard half the time, else fitter and liked
organisms likelier (their pre-listen, any live scores and your votes).
"""
from __future__ import annotations

import logging
import multiprocessing as mp
import time

import numpy as np

from . import genome as G
from .population import EVO, read_json

log = logging.getLogger("sonic-bin")

def fitness(gid, lin, st) -> float:
    """How fit an organism is when choosing who plays: its last pre-listen, blended with its live
    scores, plus its votes. 0 for one that is unknown or unhealthy."""
    L = lin.get(gid)
    if not L or gid in st.get("unhealthy", []):
        return 0.0
    pre = [f["value"] for f in L["fitness"] if f["kind"] == "prelisten"]
    live = [f["value"] for f in L["fitness"] if f["kind"] == "live"]
    base = pre[-1] if pre else 0.0
    if live:
        base = 0.6 * base + 0.4 * sum(live) / len(live)
    v = st.get("votes", {}).get(gid, 0)
    return max(0.0, base + (0.15 * v if v > 0 else 0.25 * v))


def likelier(living, lin, st) -> np.ndarray:
    """Each organism's chance to be chosen: fitter and liked ones likelier, the taste model's
    guess counting as far as it has earned (its weight). Sums to 1."""
    pred = (st.get("taste") or {}).get("pred", {})
    tw = (st.get("taste") or {}).get("weight", 0.0)
    w = np.array([(fitness(g, lin, st) * (1 + tw * (pred.get(g, 0.5) - 0.5))) ** 2 + 1e-6 for g in living])
    return w / w.sum()


def _breeder_entry(inq, outq, cfg, root):
    import traceback
    from .breeder import main
    try:
        main(inq, outq, cfg, root)
    except BaseException as ex:                   # tell the live session instead of dying silently
        outq.put(("log", f"breeder stopped: {type(ex).__name__}: {ex} | "
                         + traceback.format_exc(limit=3).replace(chr(10), " ")))
        raise


class Evolution:
    def __init__(self, session, cfg: dict, root=None):
        self.sess = session
        self.cfg = dict(cfg or {})
        self.root = root or EVO
        ctx = mp.get_context("spawn")
        self.inq, self.outq = ctx.Queue(), ctx.Queue()
        # not a daemon: the breeder starts helper processes of its own (daemons may not have
        # children). stop() ends it explicitly, and it exits by itself if sonic-bin disappears.
        self.proc = ctx.Process(target=_breeder_entry, args=(self.inq, self.outq, self.cfg, str(self.root)),
                                name="sonic-bin-breeder", daemon=False)
        self.rng = np.random.default_rng()
        self.ready = False

    # --- population (read-only here) --------------------------------------------------
    def _cached(self, name, default):
        """Re-read a population file only when it changed, and at most once a second."""
        import os
        cache = self.__dict__.setdefault("_cache", {})
        path = self.root / name
        now = time.time()
        hit = cache.get(name)
        if hit and now - hit[0] < 1.0:
            return hit[2]
        try:
            m = os.stat(path).st_mtime_ns
        except OSError:
            return default
        if hit and hit[1] == m:
            cache[name] = (now, m, hit[2])
            return hit[2]
        val = read_json(path, default)
        cache[name] = (now, m, val)
        return val

    def _lineage(self):
        return self._cached("lineage.json", {})

    def _state(self):
        return self._cached("state.json", {})

    _fitness = staticmethod(fitness)

    def _load(self, gid) -> dict | None:
        for d in ("genomes", "bookmarks", "archive", "founders"):
            p = self.root / d / f"{gid}.toml"
            if p.exists():
                try:
                    return G.validate(G.load(p))[0]
                except G.GenomeError as ex:
                    log.error("genome %s failed validation: %s", gid, ex)
                    return None
        return None

    # --- lifecycle ----------------------------------------------------------------------------
    def start(self):
        self.proc.start()
        log.info("evolution: breeder started (first run pre-listens the founders, ~40 s)")

    def stop(self):
        try:
            self.inq.put(("quit",))
            self.proc.join(timeout=8)
        except Exception:
            pass
        if self.proc.is_alive():
            self.proc.terminate()
            self.proc.join(timeout=3)

    def choose(self, exclude=None, among=None, played=()) -> str | None:
        """The next organism: the newest unheard offspring half the time, else fitter and liked
        ones likelier. among: only these (those that can play a part); played: who counts as heard."""
        lin, st = self._lineage(), self._state()
        living = [g for g in st.get("living", []) if g not in st.get("unhealthy", []) and g != exclude
                  and (among is None or g in among)]
        if not living:
            return None
        fresh = [g for g in living if g not in played]
        if fresh and self.rng.random() < 0.5:
            return max(fresh, key=lambda g: lin.get(g, {}).get("born", 0))      # newest offspring gets a turn
        return living[int(self.rng.choice(len(living), p=likelier(living, lin, st)))]
