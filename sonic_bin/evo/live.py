"""The breeder's live side (main process): it starts and stops the breeder process and picks
which living organism comes next. The four nodes use it (sonic_bin/nodes/evolution.py), each
from one population (evo/view.py reads it); on the Mac the Pi breeds it and this side only reads its copy.

Who comes next: the newest offspring not yet heard half the time, else fitter and liked
organisms likelier (their pre-listen, any live scores and your votes).
"""
from __future__ import annotations

import logging
import multiprocessing as mp
from pathlib import Path

import numpy as np

from .population import EVO
from .view import PopulationView

log = logging.getLogger("sonic-bin")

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
        self.root = Path(root or EVO)
        ctx = mp.get_context("spawn")
        self.inq, self.outq = ctx.Queue(), ctx.Queue()
        # not a daemon: the breeder starts helper processes of its own (daemons may not have
        # children). stop() ends it explicitly, and it exits by itself if sonic-bin disappears.
        self.proc = ctx.Process(target=_breeder_entry, args=(self.inq, self.outq, self.cfg, str(self.root)),
                                name="sonic-bin-breeder", daemon=False)
        self.rng = np.random.default_rng()
        self.ready = False
        self.pop = PopulationView(self.root)     # the population, read (the breeder writes it)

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
        living = [g for g in self.pop.living(exclude=(exclude,)) if among is None or g in among]
        if not living:
            return None
        fresh = [g for g in living if g not in played]
        if fresh and self.rng.random() < 0.5:
            lin = self.pop.lineage()
            return max(fresh, key=lambda g: lin.get(g, {}).get("born", 0))      # newest offspring gets a turn
        return living[int(self.rng.choice(len(living), p=self.pop.likelier(living)))]
