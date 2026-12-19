"""The breeder: its own low-priority process. Mutates and crosses living genomes,
pre-listens to every offspring offline with Ears, keeps the population bounded.

It is the only writer of evo/. The live session talks to it through queues:
  in:  ("playing", id) ("vote", id, +1|-1) ("bookmark", id) ("live", id, metrics) ("unhealthy", id, why) ("quit",)
       ("retire", id, why): Ben kicked it out on the habitat page; it leaves the living now (archived, kept)
       ("muted", id, muted_s, heard_s): Ben muted it on the habitat page for part of its stay (a soft dislike)
       ("pause", True|False): no new offspring while paused (those being pre-listened finish)
  out: ("born", id, fitness, parents, mutations, status) ("log", text) ("ready",)

Every pre-listen is in the one world, ambient (6 Dec evening: the four worlds became one; the
world turns between them went with them, git tag before-merge-worlds).
"""
from __future__ import annotations

import os
import queue
import time

import numpy as np

from . import genome as G
from .fitness import evaluate
from .operators import crossover, mutate
from .population import Population
from .mailbox import take_inbox
from ..config import filled, section

DEFAULTS = filled("evolution")      # [evolution]: Settings holds every default (sonic_bin/config.py)
FOSSIL_EVERY = 50   # births between moves of what's out of play to the fossil record (block 5b)
VOTE_WORD = {1: "like", -1: "dislike"}
FAST = {"workers": 3, "duty": 0.7, "interval_s": 1.0, "prelisten_s": 70.0, "quick_s": 10.0}


def heard_in(pop: Population, gid: str) -> str:
    """The world its latest pre-listen was in (before 6 Dec's world turns: ambient)."""
    from .audition import JUDGE_WORLD
    return pop.latest_prelisten(gid).get("world") or JUDGE_WORLD


def seed_population(pop: Population, founders_dir, out=None, seconds: float = 70.0, world: str | None = None):
    """First run: every founder is validated and pre-listened, then joins the population. A founder
    already living without a pre-listen (seeded by nodes/evolution.style_root) gets its listen now."""
    for f in sorted(founders_dir.glob("*.toml")):
        try:
            g, rep = G.validate(G.load(f))
        except G.GenomeError:
            continue
        if g["id"] in pop.lineage:
            if g["id"] in pop.state["living"] and not pop.latest_prelisten(g["id"]):
                F = evaluate(g, seconds, world=world)
                pop.add_fitness(g["id"], "prelisten", F.get("total", 0.0), components=F.get("components", {}),
                                descriptors=F.get("descriptors", {}), notes=F.get("notes", []), version=F.get("version"),
                                world=F.get("world"))
                if out:
                    out(("log", f"founder {g['id']} listened to: fitness {F.get('total', 0.0):.2f}"))
            continue
        g["generation"] = 0
        F = evaluate(g, seconds, world=world)
        pop.record(g, [], ["founder"] + rep, F, "living")
        pop.add_living(g)
        if out:
            out(("born", g["id"], F.get("total", 0.0), [], ["founder"], "living"))
    pop.save()


def relisten_stale(pop: Population, out=None, seconds: float = 70.0, world: str | None = None,
                   pool=None, duty: float = 1.0) -> list:
    """Every living organism whose last pre-listen was judged under older rules (its version isn't
    SCORING_VERSION) or in another world (the four before 6 Dec) is listened to again, so newborns and
    the living compete on the same terms. Once per change; the old entries stay in the lineage.
    pool: the breeder's helpers share the listening (at their duty), else it is done here."""
    from .audition import JUDGE_WORLD
    from .fitness import SCORING_VERSION
    world = world or JUDGE_WORLD
    stale = [g for g in pop.state["living"]
             if pop.latest_prelisten(g).get("version") != SCORING_VERSION or heard_in(pop, g) != world]
    found = []
    for gid in stale:
        try:
            found.append((gid, pop.genome(gid)))
        except KeyError:
            continue
    if pool is not None and found:
        results = pool.map(_relisten, [g for _, g in found], [seconds] * len(found), [world] * len(found),
                           [duty] * len(found))
    else:
        results = (evaluate(g, seconds, world=world) for _, g in found)
    for (gid, _), F in zip(found, results):
        pop.add_fitness(gid, "prelisten", F.get("total", 0.0), components=F.get("components", {}),
                        descriptors=F.get("descriptors", {}), notes=F.get("notes", []) + ["rescored"],
                        version=F.get("version"), world=F.get("world"))
        pop.save()
        if out:
            out(("log", f"{gid} listened to again ({SCORING_VERSION}, {world}): fitness {F.get('total', 0.0):.2f}"))
    return stale


def _relisten(genome: dict, seconds: float, world: str, duty: float = 1.0) -> dict:
    """One living organism heard again in a helper, at the helpers' duty."""
    t0 = time.time()
    F = evaluate(genome, seconds, world=world)
    if 0 < duty < 1:
        time.sleep((time.time() - t0) * (1 / duty - 1))
    return F


def reseed_niches(pop: Population, founders_dir, out=None, seconds: float = 40.0, world: str | None = None) -> list:
    """Bring back extinct founders whose niche has room (fewer than its share of the population).
    A founder is extinct when no living organism descends from it. The returning copy gets a new
    id and the founder as its parent, and is protected from the cull that makes room for it."""
    share = pop.pop_max / len(pop.NICHES)
    alive_roots = set()
    for g in pop.state["living"]:
        alive_roots |= pop.founder_roots(g)
    back = []
    for f in sorted(founders_dir.glob("*.toml")):
        try:
            g, _ = G.validate(G.load(f))
        except G.GenomeError:
            continue
        fid = g["id"]
        if fid in alive_roots:
            continue
        F = evaluate(g, seconds, world=world)
        if F.get("gate", 0) == 0:
            continue
        g["id"] = pop.next_id()
        g["generation"], g["parents"] = 1, [fid]
        pop.record(g, [fid], ["reseeded: its founder line was extinct"], F, "living")
        if pop.niche_counts().get(pop.niche(g["id"], g), 0) >= share:
            pop.lineage.pop(g["id"])                    # its niche is full: it stays extinct
            continue
        pop.add_living(g)
        pop.cull(_protected(pop) | {g["id"]})
        back.append(g["id"])
        if out:
            out(("born", g["id"], F.get("total", 0.0), [fid], ["reseeded"], "living"))
    pop.save()
    return back


def pick_parent(pop: Population, rng, k: int, exclude=()):
    alive = [g for g in pop.healthy_living() if g not in exclude]
    if not alive:
        return None
    cand = [alive[int(i)] for i in rng.choice(len(alive), min(k, len(alive)), replace=False)]
    return max(cand, key=pop.selection)


# Adaptive mutation (from PyGAD, 4 December 2026): how many changes a mutated child gets, by where its
# parent stands in the pool. The best third takes smaller steps (refine what scores and is liked), the
# weakest third bolder ones (explore): mean 1.5 / 2.25 / 3.25 changes. Balanced (Ben, 4 December) so that,
# with the tournament of 3 from 16 picking top-third parents ~71% of the time and bottom-third ~2%,
# a mutated child still gets 1.75 changes on average, as before adaptive mutation.
STEPS = {"top": [1, 1, 2, 2], "middle": [1, 2, 3, 3], "bottom": [2, 3, 4, 4]}


def standing(pop: Population, gid: str) -> str:
    """"top", "middle" or "bottom" third of the healthy living, by what selection uses."""
    alive = sorted(pop.healthy_living(), key=pop.selection)
    if gid not in alive or len(alive) < 3:
        return "middle"
    r = alive.index(gid) / (len(alive) - 1)             # 0 = weakest, 1 = best
    return "top" if r > 2 / 3 else "bottom" if r < 1 / 3 else "middle"


def make_child(pop: Population, rng, cfg: dict):
    """Selection and variation only (cheap). Returns (child, parents, notes) or None."""
    a = pick_parent(pop, rng, cfg["tournament"])
    if a is None:
        return None
    ga = pop.genome(a)
    if rng.random() < cfg["crossover"] and len(pop.healthy_living()) > 1:
        b = pick_parent(pop, rng, cfg["tournament"], exclude={a})
        child, notes = crossover(ga, pop.genome(b), rng)
        parents = [a, b]
        child, more = mutate(child, rng, 1) if rng.random() < 0.5 else (child, [])
        notes += more
    elif cfg["adaptive_mutation"]:
        where = standing(pop, a)
        child, notes = mutate(ga, rng, int(rng.choice(STEPS[where])))
        notes = [f"{'small' if where == 'top' else 'bold' if where == 'bottom' else 'usual'} steps: "
                 f"a parent in the {where} third of the pool"] + notes
        parents = [a]
    else:
        child, notes = mutate(ga, rng)
        parents = [a]
    child["id"] = pop.next_id()
    child["generation"] = 1 + max(pop.lineage.get(p, {}).get("generation", 0) for p in parents)
    child["parents"] = parents
    child, _ = G.validate(child)
    return child, parents, notes


def make_fresh(pop: Population, rng, founders_dir):
    """Fresh blood: a mutated copy of the founder with the fewest living descendants. It is
    pre-listened, accepted or rejected and culled like any offspring, so it joins only if it can
    hold its own; the point is to keep new raw material arriving. Returns (child, parents, notes)."""
    fam = pop.family_counts()
    founders = []
    for f in sorted(founders_dir.glob("*.toml")):
        try:
            g, _ = G.validate(G.load(f))
        except G.GenomeError:
            continue
        founders.append((fam.get(g["id"], 0), g["id"], g))
    if not founders:
        return None
    fewest = min(n for n, _, _ in founders)
    pick = [x for x in founders if x[0] == fewest]
    _, fid, g = pick[int(rng.integers(len(pick)))]
    child, notes = mutate(g, rng)
    sound = least_heard_field(pop, rng)
    if sound:                                       # every recording gets its turn (Ben, 6 Dec)
        child["texture"]["field"] = sound
        child["texture"]["field_level"] = max(0.15, child["texture"]["field_level"])
        notes = notes + [f"texture.field -> {sound} (the least heard recording)"]
    child["id"] = pop.next_id()
    child["generation"], child["parents"] = 1, [fid]
    child, _ = G.validate(child)
    return child, [fid], [f"fresh blood from {fid}"] + notes


def atlas_of(pop: Population):
    """The map of everything this population has heard under today's rules (evo/ecology.py), built
    once from its record and fossils; a cell's best is always an organism whose genome is on disk."""
    from . import ecology
    from .population import genome_path
    return ecology.Atlas.of(ecology.births(pop.root), can=lambda gid: genome_path(pop.root, gid) is not None)


def make_curious(pop: Population, rng, atlas):
    """Curiosity (7 Dec, docs/ecology.md): a mutated copy of the best organism ever heard in a corner
    of the map where nothing lives now, the rarely visited corners likelier (1 / births there). Only
    corners whose best scored ecology.GOOD or more at its pre-listen, by Ears alone: no votes, no
    predicted taste, and never an organism Ben kicked out or disliked at first hearing. The child is
    pre-listened, accepted or rejected and culled like any offspring. Returns (child, parents, notes),
    or None when the map has no such corner (the caller breeds as usual)."""
    from . import ecology
    lived = {ecology.place(pop.latest_prelisten(g).get("descriptors")) for g in pop.state["living"]}
    cands = sorted((c, v) for c, v in atlas.good().items() if c not in lived)
    if not cands:
        return None
    w = np.array([1.0 / v["visits"] for _, v in cands])
    cell, v = cands[int(rng.choice(len(cands), p=w / w.sum()))]
    pid = v["best"]
    try:
        g = pop.genome(pid)
    except KeyError:
        return None
    if pid not in pop.lineage:
        pop.revive(pid)                             # its entry back in play, so its line and generation are known
    child, notes = mutate(g, rng, int(rng.choice(STEPS["middle"])))
    child["id"] = pop.next_id()
    child["generation"] = 1 + pop.lineage.get(pid, {}).get("generation", 0)
    child["parents"] = [pid]
    child, _ = G.validate(child)
    return child, [pid], [f"curious: from {pid}, the best of a corner nothing lives in now "
                          f"({ecology.cell_name(cell)}; {v['visits']} births there so far)"] + notes


def make_next(pop: Population, rng, c: dict, atlas=None):
    """The next offspring to pre-listen: fresh blood every fresh_blood_every, a curious one every
    curious_every (0 = never, the default: breeding is then exactly as before), else a child of the
    living. Returns (child, parents, notes) or None."""
    n = pop.state["counter"] + 1
    every = int(c.get("fresh_blood_every") or 0)
    if every > 0 and n % every == 0:
        return make_fresh(pop, rng, pop.root / "founders")
    curious = int(c.get("curious_every") or 0)
    if curious > 0 and atlas is not None and n % curious == 0:
        made = make_curious(pop, rng, atlas)
        if made:
            return made
    return make_child(pop, rng, c)


def least_heard_field(pop: Population, rng) -> str | None:
    """The field recording (dsp/field.py: every one on this machine) the fewest living organisms
    play, one of the tied at random; None when there are none. Fresh blood carries it, so all of
    them are tried in the ambient world, each kept only if it holds its own."""
    from ..dsp.field import available
    names = available()
    if not names:
        return None
    used = {n: 0 for n in names}
    for gid in pop.state["living"]:
        try:
            t = pop.genome(gid)["texture"]
        except KeyError:
            continue
        if t.get("field") in used and t.get("field_level", 0) > 0:
            used[t["field"]] += 1
    fewest = min(used.values())
    pick = sorted(n for n, k in used.items() if k == fewest)
    return pick[int(rng.integers(len(pick)))]


def evaluate_staged(child: dict, quick_s: float, full_s: float, min_fitness: float, duty: float = 1.0,
                    world: str | None = None) -> dict:
    """Pre-listen in two stages: a quick listen rejects only the unhealthy (non-finite,
    safety mute, inaudible, all silence); every healthy offspring gets the full listen, so a
    quiet opening or a slowly developing form is judged on enough music. Runs in a helper process.
    world: the world it is heard in (default: ambient)."""
    t0 = time.time()
    F = evaluate(child, quick_s, world=world)
    if F.get("gate", 0) == 0:
        F["notes"] = F.get("notes", []) + [f"rejected at the {quick_s:g} s quick listen"]
        F["stage"] = "quick"
    else:
        F = evaluate(child, full_s, world=world)
        F["stage"] = "full"
    took = time.time() - t0
    if 0 < duty < 1:
        time.sleep(took * (1 / duty - 1))        # duty cycle: busy at most `duty` of the time
    return F


def accept_child(pop: Population, child, parents, notes, F, cfg, protect: set):
    if F.get("memory") is not None:                   # what it learned during its pre-listen is inherited
        child.setdefault("cyber", {})["memory"] = F["memory"]
    if F.get("gate", 0) == 0 or F.get("total", 0) < cfg["min_fitness"]:
        pop.record(child, parents, notes, F, "rejected")
        pop.store_rejected(child)
        status = "rejected"
    else:
        pop.record(child, parents, notes, F, "living")
        pop.add_living(child)
        pop.cull(protect | {child["id"]})
        status = "living" if child["id"] in pop.state["living"] else "archived"
    pop.state["births"] = pop.state.get("births", 0) + 1
    if (pop.state.get("taste") or {}).get("votes"):
        from .taste import refresh
        refresh(pop)                                  # predict the newcomer too
    pop.save()
    return child["id"], F.get("total", 0.0), parents, notes, status


def breed_one(pop: Population, rng, cfg: dict, protect: set) -> tuple:
    """One offspring, start to finish, in this process (used by tests and experiments)."""
    made = make_child(pop, rng, cfg)
    if made is None:
        return None
    child, parents, notes = made
    F = evaluate_staged(child, cfg["quick_s"], cfg["prelisten_s"], cfg["min_fitness"])
    return accept_child(pop, child, parents, notes, F, cfg, protect)


def _helper_init(parent: int | None = None):
    """Low priority, and never outlive the breeder: a helper leaves as soon as it is gone
    (an orphan would stop sonic-bin from exiting)."""
    import threading
    try:
        os.nice(15)
    except (AttributeError, OSError):
        pass
    parent = parent or os.getppid()

    def watch():
        while os.getppid() == parent:
            time.sleep(0.5)
        os._exit(0)
    threading.Thread(target=watch, daemon=True).start()


def _protected(pop: Population) -> set:
    """Who the cull may not retire: the one playing and the elite. Bookmarks are NOT protected
    (3 December): their permanent copies in evo/bookmarks/ still play with 0, and holding a living
    place left evolution only 8 of 16 places overnight."""
    protect = {pop.state.get("playing")}
    if pop.state["living"]:
        protect.add(max(pop.state["living"], key=pop.fitness))      # the elite stays
    return {p for p in protect if p}


def _handle(pop: Population, m):
    op = m[0]
    if op == "playing":
        pop.state["playing"] = m[1]
    elif op == "vote":
        pop.state["votes"][m[1]] = pop.state["votes"].get(m[1], 0) + int(m[2])
        if not pop.add_fitness(m[1], "vote", float(m[2]), **({"by": m[3], "why": m[4]} if len(m) > 4 else {})):
            print(f"vote for unknown organism {m[1]} counted but not scored", flush=True)
        from .taste import refresh
        refresh(pop)
    elif op == "bookmark":
        pop.bookmark(m[1])
    elif op == "live":
        metrics = {k: v for k, v in m[2].items() if k != "memory"}
        pop.add_fitness(m[1], "live", float(m[2].get("score", 0.0)), healthy=bool(m[2].get("healthy", True)),
                        metrics=metrics)
        if healthy_memory := (m[2].get("memory") if m[2].get("healthy", True) else None):
            pop.remember(m[1], healthy_memory)          # live experience is inherited too
    elif op == "muted":                             # muted on the habitat page: a soft dislike (population.score)
        from ..nodes.mutetime import share
        pop.add_fitness(m[1], "muted", share(m[2], m[3]), muted_s=m[2], heard_s=m[3])
    elif op == "retire":                            # kicked out on the habitat page (its vote comes on its own)
        if m[1] in pop.state["living"]:
            pop.archive(m[1])
        if m[1] in pop.lineage:
            pop.lineage[m[1]]["kicked"] = {"t": time.time(), "why": m[2] if len(m) > 2 else ""}
    elif op == "unhealthy":
        if m[1] not in pop.state["unhealthy"]:
            pop.state["unhealthy"].append(m[1])
        pop.add_fitness(m[1], "live", 0.0, healthy=False, why=m[2])
    pop.save()


def main(inq, outq, cfg: dict, root=None):
    """Coordinator: the only writer of the population. Helpers only pre-listen."""
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor
    from pathlib import Path
    _helper_init()
    c = filled("evolution", cfg)
    from .population import EVO
    pop = Population(Path(root) if root else EVO, c["population"])
    put = lambda m: outq.put(m)
    from .audition import JUDGE_WORLD
    world = JUDGE_WORLD
    seed_population(pop, pop.root / "founders", put, c["prelisten_s"], world)
    put(("ready",))
    rng = np.random.default_rng([int(c["seed"]), pop.state["counter"]])
    workers = max(1, int(c["workers"]))
    pool = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"), initializer=_helper_init,
                               initargs=(os.getpid(),))
    relisten_stale(pop, put, c["prelisten_s"], world, pool, c["duty"])
    reseed_niches(pop, pop.root / "founders", put, c["prelisten_s"], world)
    from . import nutrients as N                    # votes as weather: only with [nutrients] mode = "on"
    nut = section("nutrients")
    rules, weather_t = N.Rules.from_config(nut), (0.0 if nut["mode"] == "on" else float("inf"))
    if nut["mode"] != "on":
        for g in N.clear(pop, _protected(pop)):
            put(("log", f"votes as weather is off: {g} woke"))
    pop.fossilise()                                 # block 5b: what's out of play leaves the record
    atlas = atlas_of(pop) if int(c.get("curious_every") or 0) > 0 else None   # curiosity's map (off: none)
    pending = {}
    next_t = time.time()
    paused_disk = False
    paused = False                                  # ("pause", True): the nursery's temperature
    try:
        while True:
            try:
                while True:
                    m = inq.get_nowait()
                    if m[0] == "quit":
                        pop.save()
                        os._exit(0)                  # at once: the helpers see us go and leave too
                    if m[0] == "pause":
                        paused = bool(m[1])
                        continue
                    _handle(pop, m)
            except queue.Empty:
                pass
            for m in take_inbox(pop.root, pop.state.setdefault("counted", [])):   # from elsewhere (evo/review.py), once each
                _handle(pop, m)
                if m[0] == "vote":                   # the nursery's log shows each one (its Nursery page)
                    put(("log", f"vote counted: {m[1]} {VOTE_WORD.get(int(m[2]), m[2])}"
                                + (f" ({m[4]})" if len(m) > 4 and m[4] else "")))
                elif m[0] == "retire":
                    put(("log", f"kicked out on the habitat page: {m[1]} retired (kept in the archive)"))
            for fut in [f for f in pending if f.done()]:      # collect finished pre-listens
                child, parents, notes = pending.pop(fut)
                try:
                    F = fut.result()
                    res = accept_child(pop, child, parents, notes, F, c, _protected(pop))
                    put(("born",) + res)
                    if atlas is not None:
                        from .ecology import birth
                        b = birth(res[0], pop.lineage.get(res[0], {}))
                        if b:
                            atlas.add(b)
                    if pop.state["births"] % FOSSIL_EVERY == 0:
                        pop.fossilise()
                except Exception as ex:                       # never let one child stop breeding
                    put(("log", f"breeding error: {type(ex).__name__}: {ex}"))
            now = time.time()
            if now >= weather_t:
                weather_t = now + N.WEATHER_S
                try:
                    slept, woke = N.weather(pop, rules, _protected(pop), now)
                    for g in slept:
                        put(("log", f"votes as weather: {g} ran out of food and went dormant (kept, it can wake)"))
                    for g in woke:
                        put(("log", f"votes as weather: {g} woke, its family was fed"))
                except Exception as ex:                       # the weather never stops breeding
                    put(("log", f"votes as weather error: {type(ex).__name__}: {ex}"))
            if not paused and len(pending) < workers and now >= next_t:
                if pop.state["counter"] % 5 == 0 and disk_over(pop, c):
                    if not paused_disk:
                        put(("log", f"breeding paused: evo/ is over {c['max_disk_mb']:g} MB (nothing is deleted)"))
                    paused_disk = True
                    next_t = now + 60
                else:
                    paused_disk = False
                    made = make_next(pop, rng, c, atlas)
                    if made:
                        fut = pool.submit(evaluate_staged, made[0], c["quick_s"], c["prelisten_s"],
                                          c["min_fitness"], c["duty"], world)
                        pending[fut] = made
                        pop.save_state()                     # the id counter moved on
                    next_t = now + c["interval_s"]
            if os.name != "nt" and os.getppid() == 1:
                return
            time.sleep(0.1)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def disk_over(pop: Population, c) -> bool:
    from .population import disk_mb
    return disk_mb(pop.root) > c["max_disk_mb"]


def rescore_living(pop: Population, seconds: float = 70.0, workers: int = 3) -> dict:
    """Pre-listen every living organism again under the current fitness rules (after the
    critic changes). Adds a new pre-listen entry; the old ones stay in the lineage."""
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing as mp
    ids = list(pop.state["living"])
    gs = [pop.genome(g) for g in ids]
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as ex:
        res = list(ex.map(evaluate, gs, [seconds] * len(gs)))
    out = {}
    for gid, F in zip(ids, res):
        pop.add_fitness(gid, "prelisten", F["total"], components=F["components"],
                        descriptors=F.get("descriptors", {}), notes=F.get("notes", []) + ["rescored"],
                        version=F.get("version"))
        out[gid] = F["total"]
    pop.save()
    return out
