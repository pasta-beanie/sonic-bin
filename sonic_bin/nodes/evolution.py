"""The four nodes' evolution (5 Dec: ambient; the chip version is at git tag before-retire-chip).

Every world plays from one population, evo/styles/ambient/ (config.toml [nursery] root): ambient
genomes, each with all four components. The first time it is used it is seeded from the hand-made
founders in evo/founders/*.toml (the old chip founders stay in evo/founders/chip/, unused). Breed
it overnight with `python -m sonic_bin.evo.overnight --root evo/styles/ambient`, or let the Pi.

When a node is due to leave (its lifespan is over: Console.due), this picks its newcomer
(Evolution.choose: the newest unheard offspring half the time, else fitter and liked ones likelier),
among the living whose part sounds different from the one playing (view.same_part) and that are not
already playing (or offered) elsewhere in the group, and offers it through the group's console
(nodes/console.py), which builds its node here, never on the audio thread. The group takes it at
the next bar line; with nothing offered, the old organism plays on.

It reads the population through evo/view.py and tells the breeder through evo/mailbox.py.

With [nodes] breeder = "pi" the Raspberry Pi breeds the population and this Mac only plays: no
breeder process starts here; a thread pulls the Pi's copy at start and every pull_min minutes and
pushes this side's votes, which wait in outbox.jsonl.
"""
from __future__ import annotations

import logging
import queue
import re
import shutil
import time
from pathlib import Path

import numpy as np

from ..evo import genome as G
from ..evo.live import Evolution
from ..evo.mailbox import InboxBox, OutboxBox, QueueBox
from ..evo.population import EVO, Population, history
from ..evo.view import PopulationView, find_genome, home, part_key, same_part  # noqa: F401  (part_key: tests)
from .group import NODES

log = logging.getLogger("sonic-bin")

KICK_VOTES = 3             # a kick-out is this many down-votes in its fitness (each - is one)
TRY_EVERY_S = 2.0          # a node that is due but has no one to offer looks again this often
POPULATION = "ambient"     # every world plays from this one population (main/styles/ambient)
FOUNDERS = EVO / "founders"


def nursery_root() -> Path:
    """The population the Pi breeds (config.toml [nursery] root)."""
    return home()


def _ambient(path: Path) -> dict | None:
    try:
        g = G.load(path)
        return g if g.get("kind") == G.KIND else None
    except (OSError, ValueError, G.GenomeError):
        return None


def opening(style: str, donors: dict, main=EVO, rng=None) -> dict:
    """The four nodes' first organisms, from the population (for the Pi's: its pulled copy), chosen
    as the next organism is chosen: fitter and liked ones likelier, a different one for each node
    where there are enough. A node keeps its donor only if the population is empty."""
    view = PopulationView(style_root(style, main))
    rng = rng or np.random.default_rng()
    living = [gid for gid in view.living() if _ambient(view.root / "genomes" / f"{gid}.toml") is not None]
    out, taken = dict(donors), set()
    for r in NODES:
        among = [gid for gid in living if gid not in taken] or living
        if among:
            out[r] = among[int(rng.choice(len(among), p=view.likelier(among)))]
            taken.add(out[r])
    return out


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
    """The breeder (started and stopped here, or on the Pi) on the population, plus the four nodes'
    newcomers. console: the group's (nodes/console.py). root: the main population it is seeded from
    (default evo/)."""

    def __init__(self, console, cfg: dict, root=None, style: str = POPULATION, breeder: str = "local",
                 pull_min: float = 10.0):
        self.main_root = Path(root or EVO)
        super().__init__(None, cfg, style_root(style, self.main_root))
        self.console = console
        self.sync = None                            # the Pi breeds this population (block 6)
        if breeder == "pi" and Path(self.root).resolve() == nursery_root().resolve():
            from ..tools.pi_sync import Syncer
            self.sync = Syncer(float(pull_min) * 60)
        # the breeder's mailbox: its queue, or for the Pi the outbox; a donor from evo/ hears through evo/'s inbox
        self.box = QueueBox(self.inq) if self.sync is None else OutboxBox(self.root, on_vote=self.sync.voted)
        self.donor_box = InboxBox(self.main_root)
        self._main_lin = None                       # evo/'s family tree, for donors from there
        self._donors: dict = {}                     # donors from evo/, read once
        self.heard = {r: set() for r in NODES}      # who has played each part this session
        self.tried = {r: 0.0 for r in NODES}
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

    def _mine(self, gid: str) -> bool:
        """Does this organism belong to this population (not a donor from evo/)? Its record says so,
        or its id: a newborn on the Pi may not have reached this copy yet."""
        prefix = self.pop.state().get("prefix")
        return gid in self.pop.lineage() or bool(prefix and re.fullmatch(re.escape(prefix) + r"\d{5}", gid))

    def genome(self, gid: str) -> dict | None:
        """An ambient organism's genome: from the population, or (a donor) from evo/; None if neither."""
        g = self.pop.genome(gid)
        if g is None:
            if gid not in self._donors:
                try:
                    g = G.validate(find_genome(gid))[0]
                except (FileNotFoundError, G.GenomeError):
                    g = None
                self._donors[gid] = g
            g = self._donors[gid]
        return g if g is not None and g.get("kind") == G.KIND else None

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
        c = self.console
        playing = c.playing()
        if playing is None:
            return
        if self.sync is None:
            c.set_breeder(self.proc.is_alive())
        else:
            c.set_breeder(True, *self.sync.note())
            self.sync.playing(playing)              # the Nursery page marks them
        if self.rate is not None:
            c.set_rate(self.rate)
        for r, gid in playing.items():
            self.heard[r].add(gid)
        c.fill_info(self.lineage_info)              # the donors: where they come from, for the window
        now = time.time()
        for r in c.due():
            if now - self.tried[r] < TRY_EVERY_S:
                continue
            self.tried[r] = now
            pick = self.newcomer(r, playing[r], c.here())
            if pick is not None:
                gid, genome, info = pick
                if c.offer(r, gid, genome, info):
                    log.info("evolution: %s ready for %s (child of %s)", gid, r, " x ".join(info["parents"]) or "a founder")

    def vote_combo(self, playing: dict, weight: int, world: str) -> None:
        """A saved combination: `weight` votes for each of the four (part -> id), as the breeder
        records any vote. A donor from evo/ gets its votes there."""
        for r in NODES:
            self.vote_node(playing[r], int(weight), f"saved in a combination ({world})")

    def vote_node(self, gid: str, weight: int, why: str) -> None:
        """Votes for one organism, in the population it lives in (a donor from evo/: in evo/'s
        inbox, which its breeder takes at its next start)."""
        (self.box if self._mine(gid) else self.donor_box).vote(gid, int(weight), "user", why)

    def kick(self, gid: str, role: str, world: str = "") -> None:
        """Ben kicked it out on the habitat page: kept in evo/notes.py's file here (the habitat stops
        choosing it at once), a strong down-vote (KICK_VOTES, and three votes' worth in the taste
        model: evo/taste.py), and "retire" for its breeder, which archives it (kept, never deleted).
        A donor from evo/ gets the vote there and is only kept out of this habitat."""
        from ..evo import notes
        from ..evo.taste import KICKED_WHY
        notes.kick(self.root, gid, role, world)
        box = self.box if self._mine(gid) else self.donor_box
        box.vote(gid, -KICK_VOTES, "user", f"{KICKED_WHY} on the habitat page ({role})")
        if self._mine(gid):
            box.retire(gid, f"{KICKED_WHY} on the habitat page ({role}, {world})")

    def lineage_info(self, gid: str) -> dict:
        """Parents and generation for the window; organisms from evo/ (the donors, and the
        style's founders) show their family there."""
        if self._main_lin is None:
            self._main_lin = history(self.main_root)          # donors may be fossils there
        lin = self._main_lin.get(gid) or self.pop.lineage().get(gid, {})
        return {"parents": list(lin.get("parents", [])), "generation": lin.get("generation", 0)}

    def newcomer(self, r: str, now_gid: str, here: set):
        """(id, genome, info) for part r, where now_gid plays it, or None if no living organism
        outside `here` can play it differently."""
        now_g = self.genome(now_gid)
        among = {gid for gid in self.pop.living() if gid not in here          # one organism, one place
                 and self.genome(gid) is not None and not same_part(now_g, self.genome(gid), r)}
        heard = {part_key(self.genome(h), r) for h in self.heard[r] if self.genome(h) is not None}
        played = {gid for gid in among if part_key(self.genome(gid), r) in heard}   # its part was heard (maybe from another)
        gid = self.choose(exclude=now_gid, among=among, played=played)
        if gid is None:
            return None
        return gid, self.genome(gid), self.lineage_info(gid)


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
