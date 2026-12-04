"""Live evolution (main process): which organism plays, your taste, and safety.

  python3 run.py evolve
Each organism plays for a lifetime (1-2 passes of its form, 16-48 bars; 32 without a form), then the next one is chosen
from the living population (fitter = likelier; offspring that have not played yet get
a turn) and swapped in on a bar line. The breeder keeps producing pre-listened
offspring in its own low-priority process.

  +  like it (selection pressure; it also stays longer)
  -  dislike it (stronger pressure; it leaves within a few bars)
  B  bookmark it permanently
  0  back to the last bookmark (or the best proven-stable genome) on the next bar
If the live system degrades (dropouts, NaN / runaway safety mute, a crash), the
organism is marked unhealthy and the last bookmark / best stable genome takes over.
"""
from __future__ import annotations

import logging
import multiprocessing as mp
import queue
import time

import numpy as np

from . import genome as G
from .organism import build_module
from .population import EVO, LINEAGE, STATE, read_json

log = logging.getLogger("sonic-bin")

LIVE_DEFAULTS = {"lifetime_bars": 32, "xrun_limit": 3}
LIFETIME_RANGE = (16, 48)        # bars; an organism with a form plays 1-2 whole passes of it within this
TENSION_EVERY_S = 0.5            # how often the live score samples tension over a turn
TRAINING_BARS = 8                # training mode (T): a short audition per organism


def lifetime_bars(g: dict, default: int) -> int:
    """How long an organism plays: whole passes of its form (two if they fit, else one),
    within LIFETIME_RANGE; the default for organisms without a form."""
    secs = (g.get("form") or {}).get("sections") or []
    if len(secs) < 2:
        return int(default)
    one = sum(int(s["bars"]) for s in secs)
    lo, hi = LIFETIME_RANGE
    passes = 2 if 2 * one <= hi else 1
    return max(lo, min(hi, one * passes))


def live_score(tensions: list) -> float:
    """The live report over a whole turn: mean closeness to a little tension (0.15), not a
    single instant at swap-out."""
    if not tensions:
        return 0.5
    return float(np.mean([max(0.0, 1.0 - abs(t - 0.15) * 2) for t in tensions]))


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
        cfg = dict(cfg or {})
        if cfg.get("mode") == "fast":
            from .breeder import FAST
            cfg.update(FAST)
        self.cfg = {**LIVE_DEFAULTS, **cfg}
        self.root = root or EVO
        ctx = mp.get_context("spawn")
        self.inq, self.outq = ctx.Queue(), ctx.Queue()
        # not a daemon: the breeder starts helper processes of its own (daemons may not have
        # children). stop() ends it explicitly, and it exits by itself if sonic-bin disappears.
        self.proc = ctx.Process(target=_breeder_entry, args=(self.inq, self.outq, self.cfg, str(self.root)),
                                name="sonic-bin-breeder", daemon=False)
        self.rng = np.random.default_rng()
        self.current = None              # genome id playing (or pending)
        self.started_bar = 0
        self.lifetime = self.cfg["lifetime_bars"]
        self.xruns0 = 0
        self.played = set()
        self.tensions, self._t_sample = [], 0.0     # tension over the current turn (the live score)
        self.last_event = ""
        self.event = None                # (time, plain text): the latest thing worth telling the window
        self._view = (None, None)        # (key, nodes) cache of the window's ancestry slice
        self.ready = False
        self._pending_id = None
        self.training = False            # T: rate quickly; unheard organisms first, short turns
        self.tree = None                 # TreeEmitter: the lineage as OSC for the TouchDesigner tree

    def _tree(self):
        """The lineage emitter, once OSC is up (osc.tree in config.toml)."""
        if self.tree is None:
            pump = getattr(self.sess, "pump", None)
            oc = self.sess.cfg.get("osc", {})
            if pump is not None and pump.osc is not None and pump.osc.verbose and oc.get("tree", True):
                from .tree import TreeEmitter
                self.tree = TreeEmitter(pump.osc.send, oc.get("tree_resend_s", 30.0))
        return self.tree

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

    def choose(self, exclude=None, among=None, played=None) -> str | None:
        """The next organism: the newest unheard offspring half the time, else fitter and liked
        ones likelier. among: only these (the four-node mode: those that can play a part);
        played: who counts as heard (default: everyone heard this session)."""
        lin, st = self._lineage(), self._state()
        living = [g for g in st.get("living", []) if g not in st.get("unhealthy", []) and g != exclude
                  and (among is None or g in among)]
        if not living:
            return None
        fresh = [g for g in living if g not in (self.played if played is None else played)]
        if fresh and (self.training or self.rng.random() < 0.5):
            return max(fresh, key=lambda g: lin.get(g, {}).get("born", 0))      # newest offspring gets a turn
        return living[int(self.rng.choice(len(living), p=likelier(living, lin, st)))]

    def fallback(self) -> str | None:
        """Last bookmark, else the fittest genome that has played live without trouble."""
        lin, st = self._lineage(), self._state()
        bad = set(st.get("unhealthy", []))
        for gid in reversed(st.get("bookmarks", [])):
            if gid not in bad:
                return gid
        stable = [g for g, L in lin.items() if g not in bad and L.get("status") != "rejected"
                  and any(f["kind"] == "live" and f.get("healthy", True) for f in L["fitness"])]
        if stable:
            return max(stable, key=lambda g: self._fitness(g, lin, st))
        living = [g for g in st.get("living", []) if g not in bad]
        return max(living, key=lambda g: self._fitness(g, lin, st)) if living else None

    def play(self, gid: str, why: str):
        g = self._load(gid)
        if g is None:
            return False
        from ..engine.piece import PieceInstance
        inst = PieceInstance(build_module(g), None, self.sess.sr, self.sess.cfg["safety"])
        import gc
        gc.freeze()
        e = self.sess.engine
        self._report_current()
        e.commands.push("swap" if e.playing else "play", inst)
        self.current = gid
        self.played.add(gid)
        self.started_bar = None
        self.lifetime = TRAINING_BARS if self.training else lifetime_bars(g, self.cfg["lifetime_bars"])
        self.tensions, self._t_sample = [], 0.0
        self.xruns0 = self.sess.stream.xruns
        self.inq.put(("playing", gid))
        lin = self._lineage()
        pump = getattr(self.sess, "pump", None)
        if pump is not None:                        # TouchDesigner hears who is playing, with the sound
            pump.announce_organism(gid, lin.get(gid, {}).get("generation", 0), self._fitness(gid, lin, self._state()))
        if self._tree() is not None:
            self.tree.set_playing(gid)
        said = {"first": "first organism", "next": "new organism", "revert": "reverted to a safe organism",
                "back to": "returned to"}.get(why, why)
        self.event = (time.time(), f"{said}: {gid}")
        log.info("evolution: %s -> %s (%s) %s", why, gid, G.describe(g), self.ancestry(gid, lin))
        return True

    def ancestry(self, gid, lin, depth=3) -> str:
        parts, frontier = [], [gid]
        for _ in range(depth):
            nxt = []
            for g in frontier:
                nxt += lin.get(g, {}).get("parents", [])
            if not nxt:
                break
            parts.append(" x ".join(dict.fromkeys(nxt)))
            frontier = list(dict.fromkeys(nxt))[:4]
        return ("<- " + "  <- ".join(parts)) if parts else "(founder)"

    def _report_current(self):
        """When an organism stops playing: tell the breeder how it did live."""
        if self.current is None:
            return
        e = self.sess.engine
        c = e.cyber
        healthy = (self.sess.stream.xruns - self.xruns0) < self.cfg["xrun_limit"] and not e.bus.muted
        score = 0.5
        memory = None
        if c is not None:
            st = c.state()
            score = live_score(self.tensions or [st.get("tension", 0.5)])
            memory = st.get("memory")                   # what its controller learned live
        self.inq.put(("live", self.current, {"score": round(score, 4), "healthy": healthy,
                                             "xruns": self.sess.stream.xruns - self.xruns0, "memory": memory,
                                             "samples": len(self.tensions)}))

    # --- called from the main loop ----------------------------------------------------------------
    def poll(self):
        while True:
            try:
                m = self.outq.get_nowait()
            except queue.Empty:
                break
            if m[0] == "ready":
                self.ready = True
            elif m[0] == "born":
                gid, fit, parents, notes, status = m[1:]
                self.last_event = f"{gid} born ({status}, fitness {fit:.2f}) from {' x '.join(parents) or 'founder'}"
                log.info("evolution: %s; %s", self.last_event, "; ".join(notes)[:200])
                if status != "rejected":
                    self.event = (time.time(), f"born: {gid} from {' × '.join(parents) or 'founder'}")
            elif m[0] == "log":
                log.info("evolution: %s", m[1])
                self.last_event = m[1]
                self.event = (time.time(), m[1])
        if self._tree() is not None:
            self.tree.update(self._lineage(), self._state())
            self.tree.pump()
        e = self.sess.engine
        if not self.ready:
            return
        if self.current is None:
            gid = self.fallback() or self.choose()
            if gid:
                self.play(gid, "first")
            return
        # safety: degradation -> unhealthy + revert
        bad = None
        if e.bus.muted:
            bad = f"safety mute: {e.bus.mute_reason}"
        elif self.sess.stream.xruns - self.xruns0 >= self.cfg["xrun_limit"]:
            bad = f"{self.sess.stream.xruns - self.xruns0} dropouts"
        elif e.piece_error and e.piece is not None and e.piece.name == self.current:
            bad = "crashed"
        if bad:
            log.error("evolution: %s unhealthy (%s); reverting", self.current, bad)
            self.inq.put(("unhealthy", self.current, bad))
            e.piece_error = None
            if e.bus.muted:
                e.commands.push("reset_safety")
            fb = self.fallback()
            self.current = None
            if fb:
                self.play(fb, "revert")
            return
        if e.piece is not None and e.piece.name == self.current and self.started_bar is None:
            self.started_bar = e.cur_bar
        now = time.time()
        if self.started_bar is not None and e.cyber is not None and now - self._t_sample >= TENSION_EVERY_S:
            self._t_sample = now
            self.tensions.append(float(e.cyber.state().get("tension", 0.5)))
        if self.started_bar is not None and e.cur_bar - self.started_bar >= self.lifetime:
            nxt = self.choose(exclude=self.current)
            if nxt:
                self.play(nxt, "next")
            else:
                self.started_bar = e.cur_bar

    # --- keys ----------------------------------------------------------------------------------------
    def vote(self, d: int):
        if self.current is None:
            return
        self.inq.put(("vote", self.current, int(d)))
        if self.tree is not None:
            self.tree.vote(self.current, d)
        if d > 0:
            if not self.training:                  # in training a like is a rating, not "play more"
                self.lifetime += 16
            self.event = (time.time(), f"liked {self.current}: it stays longer")
        else:
            if self.started_bar is not None:
                self.lifetime = min(self.lifetime, self.sess.engine.cur_bar - self.started_bar + 2)
            self.event = (time.time(), f"disliked {self.current}: it leaves soon")
        log.info("evolution: vote %+d for %s", d, self.current)

    def toggle_training(self):
        """T: training mode on/off. On: every turn is a short audition of an organism not heard
        yet this session (newest first), and + rates without extending the turn."""
        self.training = not self.training
        if self.training and self.started_bar is not None:
            done = self.sess.engine.cur_bar - self.started_bar
            self.lifetime = min(self.lifetime, max(done + 1, TRAINING_BARS))
        self.event = (time.time(), "training mode " + ("on: short turns, unheard organisms first"
                                                       if self.training else "off"))
        log.info("evolution: training mode %s", "on" if self.training else "off")

    def skip(self):
        """N (next): move on at the next bar line, without a vote. Liking something and wanting
        to hear more of it are different things."""
        if self.current is None or self.started_bar is None:
            return
        self.lifetime = min(self.lifetime, self.sess.engine.cur_bar - self.started_bar + 1)
        self.event = (time.time(), f"next: moving on from {self.current}")
        log.info("evolution: next (skip %s, no vote)", self.current)

    def bookmark(self):
        if self.current:
            self.inq.put(("bookmark", self.current))
            self.event = (time.time(), f"bookmarked {self.current}")
            log.info("evolution: bookmarked %s", self.current)

    def back(self):
        fb = self.fallback()
        if fb:
            self.play(fb, "back to")

    def turn(self) -> tuple | None:
        """(bars played, bars in this turn) for the organism sounding now, by the same count
        poll() ends the turn with (form-dependent lifetime, votes included). None while it
        has not started yet."""
        if self.current is None or self.started_bar is None:
            return None
        e = self.sess.engine
        spb = e.piece.steps_per_bar if e.piece is not None else 16
        done = e.cur_bar - self.started_bar + e.cur_step / max(1, spb)
        return (round(max(0.0, min(float(self.lifetime), done)), 2), int(self.lifetime))

    def tree_view(self, limit: int = 40) -> list:
        """The window's bounded slice of the lineage (tree.recent), recomputed only when the
        lineage, the population state or the playing organism changes."""
        lin, st = self._lineage(), self._state()
        key = (id(lin), id(st), self.current, limit)
        if self._view[0] != key:
            from .tree import recent, rows
            self._view = (key, recent(rows(lin, st), self.current, limit))
        return self._view[1]
