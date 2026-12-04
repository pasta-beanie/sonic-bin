"""The four-node mode's evolution (4 December): evolve mode's breeder, on the style's own
population, feeding the group's newcomers.

Each style has its own population, evo/styles/<style>/ (your choice, 4 December; chip only for
now). The first time a style plays, its population is seeded from evo/ (evolve mode's, which
stays as it is): every living organism with a part that fits the style, copied with its fitness
history and votes as one of the style's founders. From then on the same breeder process as
`python3 run.py evolve` (sonic_bin/evo/live.py) breeds into it, keeping only offspring with a
part that fits the style; their ids carry the style's letter (c00001 for chip). Breed one
overnight with `python -m sonic_bin.evo.overnight --root evo/styles/chip`. When a node is due to leave (its lifespan
is over or it is depleted: Group.want), this picks its newcomer the way evolve mode picks its next
organism (Evolution.choose: the newest unheard offspring half the time, else fitter and liked ones
likelier), among the living that have a part for that node, play it differently from the one
playing, fit the group's style (sonic_bin/nodes/styles.py) and are not already playing (or
offered) elsewhere in the group, builds its node here (never on the audio thread) and offers it to the group
(Group.offers). The group takes it at the next bar line it may leave on; with nothing offered,
the old organism plays on.

With [nodes] breeder = "pi" (docs/plan-pi-nursery.md, block 6) the Raspberry Pi breeds the
nursery's population ([nursery] root, chip) and this Mac only plays: no breeder process starts
here; a thread pulls the Pi's copy at start and every pull_min minutes (newcomers come from it:
the files are re-read when they change) and pushes this side's votes, which wait in
outbox.jsonl. Other styles keep their own local breeder.
"""
from __future__ import annotations

import copy
import json
import logging
import queue
import re
import shutil
import time
from pathlib import Path

import numpy as np

from ..evo import genome as G
from ..evo.live import Evolution, likelier
from ..evo.population import EVO, Population, history, read_json
from ..evo.review import INBOX
from .group import NODES, load_genome, node_genome, role_layers
from .styles import fits, fits_style, tags as style_tags

log = logging.getLogger("sonic-bin")

TRY_EVERY_S = 2.0          # a node that is due but has no one to offer looks again this often


def nursery_root() -> Path:
    """The population the Pi breeds (config.toml [nursery] root)."""
    from ..config import ROOT, load
    return ROOT / load()["nursery"]["root"]


def opening(style: str, donors: dict, main=EVO, rng=None) -> dict:
    """The four nodes' first organisms, from the style's own population (for chip, the Pi's copy).
    Then every vote and save in the session teaches that population (Ben, 4 December). Before,
    the session opened with [nodes] donors from evo/, and votes for them waited in evo/'s inbox.
    They are chosen as evolve mode chooses its next organism: fitter and liked ones are likelier.
    Each node gets its own organism, one with a part for that node that fits the style; the
    scarcest node chooses first. The pulse keeps its donor. So does a node that no living
    organism can play, and every node of a style that has no population yet."""
    root = Path(main) / "styles" / style
    st, lin = read_json(root / "state.json", {}), read_json(root / "lineage.json", {})
    rng = rng or np.random.default_rng()
    tagged = style_tags(Path(main) / "style_tags.toml")
    can = {r: [] for r in NODES}
    for gid in st.get("living", []):
        if gid in st.get("unhealthy", []):
            continue
        try:
            g = G.load(root / "genomes" / f"{gid}.toml")
        except (OSError, ValueError, G.GenomeError):
            continue
        for r in NODES:
            if role_layers(g, r) and fits(gid, g, r, style, tagged):
                can[r].append(gid)
    out, taken = dict(donors), set()
    for r in sorted(NODES, key=lambda r: len(can[r])):
        among = [gid for gid in can[r] if gid not in taken]
        if among:
            out[r] = among[int(rng.choice(len(among), p=likelier(among, lin, st)))]
            taken.add(out[r])
    return out


def part_key(g: dict, role: str) -> str:
    """What a node of this role would play, as text: two organisms with the same key sound the same
    in that role (whatever else differs between them)."""
    n = node_genome(g, role, 0.0, 0, 0.0)
    n.pop("id", None)
    return json.dumps(n, sort_keys=True, default=str)


def style_root(style: str, main=EVO) -> Path:
    """The style's own population folder, main/styles/<style>/, seeded from main's living the
    first time (see above). Returns the folder."""
    main = Path(main)
    root = main / "styles" / style
    if (root / "state.json").exists():
        return root
    st, lin = read_json(main / "state.json", {}), read_json(main / "lineage.json", {})
    tagged = style_tags(main / "style_tags.toml")
    pop = Population(root)
    (root / "founders").mkdir(exist_ok=True)
    for gid in st.get("living", []):
        path = main / "genomes" / f"{gid}.toml"
        try:
            g = G.load(path)
        except (OSError, ValueError, G.GenomeError):
            continue
        if not fits_style(g, style, tagged):
            continue
        for d in ("founders", "genomes"):
            shutil.copy2(path, root / d / path.name)
        L = {"generation": int(g.get("generation", 0)), "born": time.time(), "describe": "", "fitness": [],
             **copy.deepcopy(lin.get(gid, {}))}
        L.update(parents=[], status="living", mutations=[f"from evo/: a founder of the {style} population"])
        pop.lineage[gid] = L
        pop.state["living"].append(gid)
        if st.get("votes", {}).get(gid):
            pop.state["votes"][gid] = st["votes"][gid]
    pop.state.update(prefix=style[0], style=style)
    pop.save()
    log.info("evolution: the %s population starts with %d of evo/'s living (%s)", style,
             len(pop.state["living"]), root)
    return root


class NodesEvolution(Evolution):
    """The breeder (started and stopped as in evolve mode) on the style's own population, plus
    the four nodes' newcomers. root: the main population it is seeded from (default evo/)."""

    def __init__(self, session, cfg: dict, root=None, style: str = "chip", breeder: str = "local",
                 pull_min: float = 10.0):
        self.main_root = Path(root or EVO)
        super().__init__(session, cfg, style_root(style, self.main_root))
        self.sync = None                            # the Pi breeds this population (block 6)
        if breeder == "pi" and Path(self.root).resolve() == nursery_root().resolve():
            from ..tools.pi_sync import Syncer
            self.sync = Syncer(float(pull_min) * 60)
        self._main_lin = None                       # evo/'s family tree, for donors from there
        self.heard = {r: set() for r in NODES}      # who has played each part this session
        self.tried = {r: 0.0 for r in NODES}
        self._parts: dict = {}                      # gid -> {role: part key} (a genome never changes under an id)
        self.rate = None                            # set by the window's slider; None: the config's

    def start(self):
        if self.sync is None:
            return super().start()
        self.sync.start()
        log.info("evolution: the Pi breeds %s; this Mac plays its copy (pulled now and every %g min)",
                 self.root, self.sync.every_s / 60)

    def stop(self):
        if self.sync is None:
            return super().stop()
        self.sync.finish()

    def _send(self, m: tuple) -> None:
        """A message for this population's breeder: on its queue, or for the Pi in the outbox."""
        if self.sync is None:
            self.inq.put(m)
        else:
            from ..tools.pi_sync import to_outbox
            mid = to_outbox(self.root, m)
            if m[0] == "vote":
                self.sync.voted(mid)

    def _mine(self, gid: str) -> bool:
        """Does this organism belong to this population (not a donor from evo/)? Its record says so,
        or its id: a newborn on the Pi may not have reached this copy yet."""
        prefix = self._state().get("prefix")
        return gid in self._lineage() or bool(prefix and re.fullmatch(re.escape(prefix) + r"\d{5}", gid))

    def group(self):
        p = self.sess.engine.piece
        return getattr(getattr(getattr(p, "ctx", None), "state", None), "group", None)

    def parts(self, gid: str) -> dict:
        if gid not in self._parts:
            g = self._load(gid)
            if g is None:                           # a donor from evo/, outside this population
                try:
                    g = load_genome(gid)
                except FileNotFoundError:
                    g = None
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
        if self.sync is None:
            g.breeder = self.proc.is_alive()
        else:
            g.breeder = True
            g.breeder_note, g.breeder_warn = self.sync.note()
            self.sync.playing({r: g.nodes[r].gid for r in NODES})     # the Nursery page marks them
        if self.rate is not None:
            g.rate = self.rate
        now = time.time()
        for r in NODES:
            self.heard[r].add(g.nodes[r].gid)
            if not g.info[r]:                       # the donors: where they come from, for the window
                g.info[r] = self.lineage_info(g.nodes[r].gid)
            if not g.want[r] or g.offers[r] is not None or now - self.tried[r] < TRY_EVERY_S:
                continue
            self.tried[r] = now
            offer = self.newcomer(g, r)
            if offer is not None:
                g.offers[r] = offer

    def vote_combo(self, g, weight: int) -> None:
        """A saved combination: `weight` votes for each of the four (the breeder records them,
        as it records evolve mode's + and -). A donor from evo/ gets its votes there."""
        for r in NODES:
            self.vote_node(g.nodes[r].gid, int(weight), f"saved in a combination ({g.style_name})")

    def vote_node(self, gid: str, weight: int, why: str) -> None:
        """Votes for one organism, in the population it lives in (a donor from evo/: in evo/'s
        inbox, which its breeder takes at its next start)."""
        if self._mine(gid):
            self._send(("vote", gid, int(weight), "user", why))
        else:
            with open(self.main_root / INBOX, "a") as f:
                f.write(json.dumps({"op": "vote", "id": gid, "value": int(weight), "by": "user",
                                    "why": why, "t": time.time()}) + "\n")

    def lineage_info(self, gid: str) -> dict:
        """Parents and generation for the window; organisms from evo/ (the donors, and the
        style's founders) show their family there."""
        if self._main_lin is None:
            self._main_lin = history(self.main_root)          # donors may be fossils there
        lin = self._main_lin.get(gid) or self._lineage().get(gid, {})
        return {"parents": list(lin.get("parents", [])), "generation": lin.get("generation", 0)}

    def newcomer(self, g, r: str):
        """(id, node, info) for this part, or None if no living organism can play it differently."""
        st = self._state()
        playing = self.parts(g.nodes[r].gid).get(r)
        here = {n.gid for n in g.nodes.values()} | {o[0] for o in g.offers.values() if o is not None}
        tagged = style_tags(self.main_root / "style_tags.toml")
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
        info = self.lineage_info(gid)
        log.info("evolution: %s ready for %s (child of %s)", gid, r, " x ".join(info["parents"]) or "a founder")
        return gid, node, info
