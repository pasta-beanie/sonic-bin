"""The four-node mode's evolution (4 December): evolve mode's breeder and population, feeding the
group's newcomers.

The same breeder process as `python3 run.py evolve` (sonic_bin/evo/live.py) keeps breeding into
the one population (evo/genomes, votes, family tree). When a node is due to leave (its lifespan
is over or it is depleted: Group.want), this picks its newcomer the way evolve mode picks its next
organism (Evolution.choose: the newest unheard offspring half the time, else fitter and liked ones
likelier), among the living that have a part for that node, play it differently from the one
playing, fit the group's style (sonic_bin/nodes/styles.py) and are not already playing (or
offered) elsewhere in the group, builds its node here (never on the audio thread) and offers it to the group
(Group.offers). The group takes it at the next bar line it may leave on; with nothing offered,
the old organism plays on.
"""
from __future__ import annotations

import copy
import json
import logging
import queue
import time

from ..evo.live import Evolution
from .group import NODES, node_genome, role_layers
from .styles import fits, tags as style_tags

log = logging.getLogger("sonic-bin")

TRY_EVERY_S = 2.0          # a node that is due but has no one to offer looks again this often


def part_key(g: dict, role: str) -> str:
    """What a node of this role would play, as text: two organisms with the same key sound the same
    in that role (whatever else differs between them)."""
    n = node_genome(g, role, 0.0, 0, 0.0)
    n.pop("id", None)
    return json.dumps(n, sort_keys=True, default=str)


class NodesEvolution(Evolution):
    """The breeder (started and stopped as in evolve mode) plus the four nodes' newcomers."""

    def __init__(self, session, cfg: dict, root=None):
        super().__init__(session, cfg, root)
        self.heard = {r: set() for r in NODES}      # who has played each part this session
        self.tried = {r: 0.0 for r in NODES}
        self._parts: dict = {}                      # gid -> {role: part key} (a genome never changes under an id)
        self.rate = None                            # set by the window's slider; None: the config's

    def group(self):
        p = self.sess.engine.piece
        return getattr(getattr(getattr(p, "ctx", None), "state", None), "group", None)

    def parts(self, gid: str) -> dict:
        if gid not in self._parts:
            g = self._load(gid)
            self._parts[gid] = {r: part_key(g, r) for r in NODES if g is not None and role_layers(g, r)}
        return self._parts[gid]

    def poll(self):
        while True:                                 # the breeder's news, for the log
            try:
                m = self.outq.get_nowait()
            except queue.Empty:
                break
            if m[0] == "ready":
                self.ready = True
            elif m[0] == "born":
                gid, fit, parents, notes, status = m[1:]
                log.info("evolution: %s born (%s, fitness %.2f) from %s", gid, status, fit, " x ".join(parents) or "founder")
            elif m[0] == "log":
                log.info("evolution: %s", m[1])
        g = self.group()
        if g is None:
            return
        g.breeder = self.proc.is_alive()
        if self.rate is not None:
            g.rate = self.rate
        now = time.time()
        for r in NODES:
            self.heard[r].add(g.nodes[r].gid)
            if not g.info[r]:                       # the donors: where they come from, for the window
                lin = self._lineage().get(g.nodes[r].gid, {})
                g.info[r] = {"parents": list(lin.get("parents", [])), "generation": lin.get("generation", 0)}
            if not g.want[r] or g.offers[r] is not None or now - self.tried[r] < TRY_EVERY_S:
                continue
            self.tried[r] = now
            offer = self.newcomer(g, r)
            if offer is not None:
                g.offers[r] = offer

    def vote_combo(self, g, weight: int) -> None:
        """A saved combination: `weight` votes for each of the four (the breeder records them,
        as it records evolve mode's + and -)."""
        for r in NODES:
            self.inq.put(("vote", g.nodes[r].gid, int(weight), "user", f"saved in a combination ({g.style_name})"))

    def lineage_info(self, gid: str) -> dict:
        lin = self._lineage().get(gid, {})
        return {"parents": list(lin.get("parents", [])), "generation": lin.get("generation", 0)}

    def newcomer(self, g, r: str):
        """(id, node, info) for this part, or None if no living organism can play it differently."""
        st = self._state()
        playing = self.parts(g.nodes[r].gid).get(r)
        here = {n.gid for n in g.nodes.values()} | {o[0] for o in g.offers.values() if o is not None}
        tagged = style_tags(self.root / "style_tags.toml")
        among = {gid for gid in st.get("living", []) if gid not in here      # one organism, one place
                 and r in self.parts(gid) and self.parts(gid)[r] != playing
                 and fits(gid, self._load(gid), r, g.style_name, tagged)}     # ... that fits the style
        gid = self.choose(exclude=g.nodes[r].gid, among=among, played=self.heard[r])
        if gid is None:
            return None
        genome = self._load(gid)
        try:
            node = g.spec.new_node(r, gid, copy.deepcopy(genome))
        except Exception:
            log.exception("evolution: %s could not be built as %s", gid, r)
            return None
        lin = self._lineage().get(gid, {})
        info = {"parents": list(lin.get("parents", [])), "generation": lin.get("generation", 0)}
        log.info("evolution: %s ready for %s (child of %s)", gid, r, " x ".join(info["parents"]) or "a founder")
        return gid, node, info
