"""The group's console (6 Dec): the main thread's one hand on the four-node group.

The group (nodes/group.py) plays on the audio thread. Everything else (the session's keys and page,
the evolution's newcomers, the meters) reaches it only through here; this finds the group playing
(there may be none) and asks it through its main-thread methods (Group.offer, queue, ...):

  reading   view(), meters(layer meter), playing(), due(), here(), world()
  writing   offer(role, id, genome, info)   a newcomer, built here (never on the audio thread);
                                            a drone also moves the key here
            queue_combo(newest, info)       the next saved combination (L), built here, from the next bar line
            save()                          the four as a saved combination (S)
            set_rate(), set_breeder(), fill_info()

The group takes what is offered or queued at its next bar line.
"""
from __future__ import annotations

import logging
import math

from . import combos
from .group import ROLES, SLOTS, Pending, load_genome

log = logging.getLogger("sonic-bin")


def meter(energy: float) -> float:
    """A layer meter's energy as 0-1 for meters and TouchDesigner: -60 dBFS -> 0, 0 dBFS -> 1."""
    v = (10.0 * math.log10(energy) + 60.0) / 60.0 if energy > 0 else 0.0
    return min(1.0, max(0.0, v))


class Console:
    """piece: a function giving the piece playing now (the engine's), which may not be the group."""

    def __init__(self, piece):
        self._piece = piece
        self._combo_i: dict = {}                    # L: which saved combination each world is on

    def group(self):
        p = self._piece()
        return getattr(getattr(getattr(p, "ctx", None), "state", None), "group", None)

    # --- reading ----------------------------------------------------------------------
    def view(self) -> dict | None:
        """The group's state for the page (rebuilt once a bar); None when no group plays."""
        g = self.group()
        return getattr(g, "view", None) or None

    def meters(self, layer_meter) -> dict | None:
        """Each voice's level right now, 0-1, for the page's meters; None when no group plays."""
        g = self.group()
        if g is None or layer_meter is None:
            return None
        return {r: round(meter(sum(float(layer_meter.level[g.slot_index[n]]) for n in SLOTS[r] if n in g.slot_index)), 2)
                for r in ROLES}

    def playing(self) -> dict | None:
        """Who plays each part now (part -> id)."""
        g = self.group()
        return None if g is None else g.playing()

    def due(self) -> list:
        """The parts due a newcomer that have none on offer yet."""
        g = self.group()
        return [] if g is None else g.due()

    def here(self) -> set:
        """Everyone playing or on offer: one organism, one place."""
        g = self.group()
        return set() if g is None else g.here()

    def world(self) -> str | None:
        """The world playing, or the one asked for next."""
        g = self.group()
        return None if g is None else g.world()

    # --- writing (the main thread) ----------------------------------------------------
    def offer(self, r: str, gid: str, genome: dict, info: dict | None = None) -> bool:
        """A newcomer for part r (Group.offer). False if it can't be built (or no group plays)."""
        g = self.group()
        if g is None:
            return False
        try:
            g.offer(r, gid, genome, info)
        except Exception:
            log.exception("evolution: %s could not be built as %s", gid, r)
            return False
        return True

    def silent(self, r: str, gid: str) -> str | None:
        """What plays in part r's place if gid plays it now and makes no sound here (Group.silent);
        None if it is heard, or has left (then it can't be told: the verdict stands)."""
        g = self.group()
        if g is None or g.playing().get(r) != gid:
            return None
        return g.silent(r)

    def kick(self, r: str, gid: str) -> bool:
        """Ben kicked part r's organism (gid) out on the page: due a newcomer now (Group.kick)."""
        g = self.group()
        return False if g is None else g.kick(r, gid)

    def queue_combo(self, newest: bool = False, info=None) -> str | None:
        """L: the newest saved combination in the world playing (or asked for), then each older one,
        round and round. Its nodes are built here; the group plays them from the next bar line.
        info(id): where an organism comes from, for the page. Returns its name, or None."""
        g = self.group()
        if g is None:
            return None
        style = g.world()
        paths = combos.saved(style)
        if not paths:
            log.info("nodes: no saved combination in %s yet (S saves one)", style)
            return None
        i = 0 if newest else (self._combo_i.get(style, -1) + 1) % len(paths)
        self._combo_i[style] = i
        try:
            c = combos.load(paths[i])
        except (OSError, ValueError) as ex:
            log.warning("nodes: %s", ex)
            return None
        built, about = {}, {}
        playing = g.playing()
        for r in ROLES:
            gid = c["nodes"][r]
            if gid == playing[r]:
                continue
            try:
                built[r] = (gid, g.build(r, gid, load_genome(gid)))
            except Exception as ex:                     # archived away, or no longer plays the part
                log.warning("nodes: %s can't play %s (%s); the %s plays on", gid, r, ex, r)
                continue
            if info is not None:
                about[r] = info(gid)
        name = f"{style}/{paths[i].stem}"
        g.queue(Pending(style=c["style"], chord=c["chord"], nodes=built, info=about, name=name))
        log.info("nodes: %s from the next 4-bar line (%d of %d in %s)", paths[i].name, i + 1, len(paths), style)
        return name

    def queue_new(self, picks: dict) -> str | None:
        """The "new sound" button: picks (part -> (id, genome, info)) all come in together from the
        next bar line, the way a saved combination does (a new drone brings the key; the rest follow).
        Returns the name the page shows, or None."""
        g = self.group()
        if g is None:
            return None
        built, about = {}, {}
        for r, (gid, genome, info) in picks.items():
            try:
                built[r] = (gid, g.build(r, gid, genome))
            except Exception as ex:
                log.warning("nodes: %s can't play %s (%s); the %s plays on", gid, r, ex, r)
                continue
            about[r] = info
        if not built:
            return None
        name = "new sound"
        g.queue(Pending(style=g.world(), nodes=built, info=about, name=name, why="new sound"))
        log.info("nodes: a new sound from the next bar line: %s",
                 ", ".join(f"{r} {gid}" for r, (gid, _) in built.items()))
        return name

    def save(self):
        """S: the four as a saved combination. Returns (file, part -> id, world), or None when no group plays."""
        g = self.group()
        if g is None:
            return None
        snap = g.snapshot()
        path = combos.save(snap)
        g.saved_as(f"{snap.style}/{path.stem}")
        return path, snap.nodes, snap.style

    def set_rate(self, rate: float) -> None:
        g = self.group()
        if g is not None:
            g.set_rate(rate)

    def set_breeder(self, alive: bool, note: str = "", warn: bool = False) -> None:
        """What the page says about the breeder."""
        g = self.group()
        if g is not None:
            g.set_breeder(alive, note, warn)

    def fill_info(self, info) -> None:
        """Where each organism playing comes from (info(id): parents, generation), for those not told yet."""
        g = self.group()
        if g is not None:
            g.fill_info(info)
