"""The group's console (6 Dec): the main thread's one hand on the four-node group.

The group (nodes/group.py) plays on the audio thread. Everything else (the session's keys and page,
the evolution's newcomers, the meters) reaches it only through here, never through its attributes:

  reading   view(), meters(layer meter), playing(), due(), here(), world()
  writing   offer(role, id, genome, info)   a newcomer, built here (never on the audio thread);
                                            a drone also moves the key here
            queue_combo(newest, info)       the next saved combination (L), built here, from the next bar line
            save()                          the four as a saved combination (S)
            next_world()                    the next world (Y), from the next bar line
            set_rate(), set_breeder(), fill_info()

The group takes what is offered or queued at its next bar line.
"""
from __future__ import annotations

import copy
import logging
import math

from . import combos
from .group import ROLES, SLOTS, load_genome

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
        return None if g is None else {r: g.nodes[r].gid for r in ROLES}

    def due(self) -> list:
        """The parts whose organism has lived its span and that have no newcomer on offer yet."""
        g = self.group()
        return [] if g is None else [r for r in ROLES if g.want[r] and g.offers[r] is None]

    def here(self) -> set:
        """Everyone playing or on offer: one organism, one place."""
        g = self.group()
        if g is None:
            return set()
        return {n.gid for n in g.nodes.values()} | {o[0] for o in g.offers.values() if o is not None}

    def world(self) -> str | None:
        """The world playing, or the one asked for next."""
        g = self.group()
        return None if g is None else (g.next_style or g.style_name)

    # --- writing (the main thread) ----------------------------------------------------
    def offer(self, r: str, gid: str, genome: dict, info: dict | None = None) -> bool:
        """A newcomer for part r, built now; the group takes it once the old one is due, at a bar line.
        False if it can't be built (or no group plays)."""
        g = self.group()
        if g is None:
            return False
        try:
            node = g.spec.new_node(r, gid, copy.deepcopy(genome))
        except Exception:
            log.exception("evolution: %s could not be built as %s", gid, r)
            return False
        if r == "drone":
            g.key_move(node)                        # its related key and washes, here (not on the audio thread)
        g.offers[r] = (gid, node, dict(info or {}))
        return True

    def queue_combo(self, newest: bool = False, info=None) -> str | None:
        """L: the newest saved combination in the world playing (or asked for), then each older one,
        round and round. Its nodes are built here; the group plays them from the next bar line.
        info(id): where an organism comes from, for the page. Returns its name, or None."""
        g = self.group()
        if g is None:
            return None
        style = g.next_style or g.style_name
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
        for r in ROLES:
            gid = c["nodes"][r]
            if gid == g.nodes[r].gid:
                continue
            try:
                built[r] = (gid, g.spec.new_node(r, gid, load_genome(gid)))
            except Exception as ex:                     # archived away, or no longer plays the part
                log.warning("nodes: %s can't play %s (%s); the %s plays on", gid, r, ex, r)
                continue
            if info is not None:
                about[r] = info(gid)
        name = f"{style}/{paths[i].stem}"
        g.pending = {"style": c["style"], "chord": c["chord"], "nodes": built, "info": about, "name": name}
        log.info("nodes: %s from the next 4-bar line (%d of %d in %s)", paths[i].name, i + 1, len(paths), style)
        return name

    def save(self):
        """S: the four as a saved combination. Returns (file, part -> id, world), or None when no group plays."""
        g = self.group()
        if g is None:
            return None
        path = combos.save(g)
        g.combo = f"{g.style_name}/{path.stem}"
        return path, self.playing(), g.style_name

    def next_world(self) -> str | None:
        g = self.group()
        return None if g is None else g.cycle_style()

    def set_rate(self, rate: float) -> None:
        g = self.group()
        if g is not None:
            g.rate = float(rate)

    def set_breeder(self, alive: bool, note: str = "", warn: bool = False) -> None:
        """What the page says about the breeder."""
        g = self.group()
        if g is not None:
            g.breeder, g.breeder_note, g.breeder_warn = bool(alive), note, bool(warn)

    def fill_info(self, info) -> None:
        """Where each organism playing comes from (info(id): parents, generation), for those not told yet
        (the opening four)."""
        g = self.group()
        if g is None:
            return
        for r in ROLES:
            if not g.info[r]:
                g.info[r] = info(g.nodes[r].gid)
