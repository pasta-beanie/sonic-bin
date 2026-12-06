"""The four nodes' evolution (5 Dec: ambient; the chip version is at git tag before-retire-chip).

Every world plays from one population, evo/styles/ambient/ (config.toml [nursery] root): ambient
genomes, each with all four components. The first time it is used it is seeded from the hand-made
founders in evo/founders/*.toml (the old chip founders stay in evo/founders/chip/, unused). Breed
it overnight with `python -m sonic_bin.evo.overnight --root evo/styles/ambient`, or let the Pi.

When a node is due to leave (its lifespan is over: Group.want), this picks its newcomer the way
evolve mode picks its next organism (Evolution.choose: the newest unheard offspring half the time,
else fitter and liked ones likelier), among the living whose component sounds different from the
one playing and that are not already playing (or offered) elsewhere in the group, builds its node
here (never on the audio thread) and offers it to the group (Group.offers). The group takes it at
the next bar line; with nothing offered, the old organism plays on.

With [nodes] breeder = "pi" the Raspberry Pi breeds the population and this Mac only plays: no
breeder process starts here; a thread pulls the Pi's copy at start and every pull_min minutes and
pushes this side's votes, which wait in outbox.jsonl.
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
from .group import NODES, load_genome

log = logging.getLogger("sonic-bin")

NEAR = 0.05                # a part this close to the one playing (mean gene difference) is no change: skip it
TRY_EVERY_S = 2.0          # a node that is due but has no one to offer looks again this often
POPULATION = "ambient"     # every world plays from this one population
FOUNDERS = EVO / "founders"


def nursery_root() -> Path:
    """The population the Pi breeds (config.toml [nursery] root)."""
    from ..config import ROOT, load
    return ROOT / load()["nursery"]["root"]


def _ambient(path: Path) -> dict | None:
    try:
        g = G.load(path)
        return g if g.get("kind") == G.KIND else None
    except (OSError, ValueError, G.GenomeError):
        return None


def opening(style: str, donors: dict, main=EVO, rng=None) -> dict:
    """The four nodes' first organisms, from the population (for the Pi's: its pulled copy), chosen
    as evolve mode chooses its next organism: fitter and liked ones likelier, a different one for
    each node where there are enough. A node keeps its donor only if the population is empty."""
    root = style_root(style, main)
    st, lin = read_json(root / "state.json", {}), read_json(root / "lineage.json", {})
    rng = rng or np.random.default_rng()
    living = [gid for gid in st.get("living", []) if gid not in st.get("unhealthy", [])
              and _ambient(root / "genomes" / f"{gid}.toml") is not None]
    out, taken = dict(donors), set()
    for r in NODES:
        among = [gid for gid in living if gid not in taken] or living
        if among:
            out[r] = among[int(rng.choice(len(among), p=likelier(among, lin, st)))]
            taken.add(out[r])
    return out


def part_key(g: dict, role: str) -> str:
    """What a node of this role would play, as text: two organisms with the same key sound the same
    in that role (the drone's also carries the tuning)."""
    part = {role: g.get(role, {})}
    if role == "drone":
        part["tuning"] = g.get("tuning", {})
    return json.dumps(part, sort_keys=True, default=str)


def style_root(style: str = POPULATION, main=EVO) -> Path:
    """The population folder, main/styles/ambient/ (whatever world plays), seeded from the founders
    (main/founders/*.toml, ambient genomes only) the first time. Returns the folder."""
    main = Path(main)
    root = main / "styles" / POPULATION
    if (root / "state.json").exists():
        return root
    pop = Population(root)
    (root / "founders").mkdir(exist_ok=True)
    for path in sorted((main / "founders").glob("*.toml")):
        g = _ambient(path)
        if g is None:
            continue
        gid = path.stem
        for d in ("founders", "genomes"):
            shutil.copy2(path, root / d / path.name)
        pop.lineage[gid] = {"generation": 0, "born": time.time(), "describe": G.describe(g), "fitness": [],
                            "parents": [], "status": "living", "mutations": ["a hand-made founder"],
                            "family": g.get("family", "")}
        pop.state["living"].append(gid)
    pop.state.update(prefix="a", style=POPULATION)
    pop.save()
    log.info("evolution: the ambient population starts with %d founders (%s)", len(pop.state["living"]), root)
    return root


class NodesEvolution(Evolution):
    """The breeder (started and stopped as in evolve mode) on the style's own population, plus
    the four nodes' newcomers. root: the main population it is seeded from (default evo/)."""

    def __init__(self, session, cfg: dict, root=None, style: str = POPULATION, breeder: str = "local",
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
            self._parts[gid] = {r: part_key(g, r) for r in NODES} if g is not None and g.get("kind") == G.KIND else {}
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
                if r == "drone" and offer[1] is not None:
                    g.key_move(offer[1])            # its related key and washes, here (not on the audio thread)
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

    def _near(self, now_g, gid: str, r: str) -> bool:
        cache = self.__dict__.setdefault("_genomes", {})
        if gid not in cache:
            cache[gid] = self._load(gid)            # its genes never change after birth
        cand = cache[gid]
        if now_g is None or cand is None:
            return False
        d = G.part_distance(now_g, cand, r)
        if r == "drone":                            # the drone also carries the key
            d = max(d, G.part_distance(now_g, cand, "tuning"))
        return d < NEAR

    def newcomer(self, g, r: str):
        """(id, node, info) for this part, or None if no living organism can play it differently."""
        st = self._state()
        playing = self.parts(g.nodes[r].gid).get(r)
        here = {n.gid for n in g.nodes.values()} | {o[0] for o in g.offers.values() if o is not None}
        now_g = self._load(g.nodes[r].gid)
        among = {gid for gid in st.get("living", []) if gid not in here      # one organism, one place
                 and r in self.parts(gid) and self.parts(gid)[r] != playing
                 and not self._near(now_g, gid, r)}
        heard = {self.parts(h).get(r) for h in self.heard[r]}
        played = {gid for gid in among if self.parts(gid)[r] in heard}      # its part was heard (maybe from another)
        gid = self.choose(exclude=g.nodes[r].gid, among=among, played=played)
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


def seed(main=EVO, seconds: float | None = None, out=print) -> Path:
    """Seed the population (evo/styles/ambient) from the founders and pre-listen each one:
    `python -m sonic_bin.nodes.evolution seed`. Run once where the population is bred (the Pi), with
    no breeder running; already seeded and listened: nothing to do."""
    from ..config import load
    from ..evo.breeder import seed_population
    root = style_root(POPULATION, main)
    cfg = load().get("evolution", {})
    pop = Population(root, int(cfg.get("population", 16)))
    seed_population(pop, root / "founders", lambda m: out(" ".join(str(x) for x in m)),
                    float(seconds or cfg.get("prelisten_s", 70.0)))
    pop.save()
    out(f"{root}: {len(pop.state['living'])} living, each listened to")
    return root


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["seed"]:
        seed()
    else:
        print("python -m sonic_bin.nodes.evolution seed     seed evo/styles/ambient from the founders and pre-listen them")
