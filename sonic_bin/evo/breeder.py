"""The breeder: its own low-priority process. Mutates and crosses living genomes,
pre-listens to every offspring offline with Ears, keeps the population bounded.

It is the only writer of evo/. The live session talks to it through queues:
  in:  ("playing", id) ("vote", id, +1|-1) ("bookmark", id) ("live", id, metrics) ("unhealthy", id, why) ("quit",)
  out: ("born", id, fitness, parents, mutations, status) ("log", text) ("ready",)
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

DEFAULTS = {"population": 16, "min_fitness": 0.3, "interval_s": 8.0, "duty": 0.25, "max_disk_mb": 300.0,
            "crossover": 0.35, "tournament": 3, "seed": 1, "prelisten_s": 40.0}


def seed_population(pop: Population, founders_dir, out=None, seconds: float = 40.0):
    """First run: every founder is validated and pre-listened, then joins the population."""
    for f in sorted(founders_dir.glob("*.toml")):
        g, rep = G.validate(G.load(f))
        if g["id"] in pop.lineage:
            continue
        g["generation"] = 0
        F = evaluate(g, seconds)
        pop.record(g, [], ["founder"] + rep, F, "living")
        pop.add_living(g)
        if out:
            out(("born", g["id"], F.get("total", 0.0), [], ["founder"], "living"))
    pop.save()


def pick_parent(pop: Population, rng, k: int, exclude=()):
    alive = [g for g in pop.healthy_living() if g not in exclude]
    if not alive:
        return None
    cand = [alive[int(i)] for i in rng.choice(len(alive), min(k, len(alive)), replace=False)]
    return max(cand, key=pop.shared_fitness)


def breed_one(pop: Population, rng, cfg: dict, protect: set) -> tuple:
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
    else:
        child, notes = mutate(ga, rng)
        parents = [a]
    child["id"] = pop.next_id()
    child["generation"] = 1 + max(pop.lineage.get(p, {}).get("generation", 0) for p in parents)
    child["parents"] = parents
    child, _ = G.validate(child)
    F = evaluate(child, cfg["prelisten_s"])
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
    pop.save()
    return child["id"], F.get("total", 0.0), parents, notes, status


def main(inq, outq, cfg: dict, root=None):
    from pathlib import Path
    try:
        os.nice(15)                       # stay out of the way of everything else
    except (AttributeError, OSError):
        pass
    c = {**DEFAULTS, **(cfg or {})}
    from .population import EVO
    pop = Population(Path(root) if root else EVO, c["population"])
    put = lambda m: outq.put(m)
    seed_population(pop, pop.root / "founders", put, c["prelisten_s"])
    put(("ready",))
    rng = np.random.default_rng([int(c["seed"]), pop.state["counter"]])
    next_t = time.time()
    paused_disk = False
    while True:
        try:
            while True:
                m = inq.get_nowait()
                op = m[0]
                if op == "quit":
                    pop.save()
                    return
                if op == "playing":
                    pop.state["playing"] = m[1]
                elif op == "vote":
                    pop.state["votes"][m[1]] = pop.state["votes"].get(m[1], 0) + int(m[2])
                    pop.add_fitness(m[1], "vote", float(m[2]))
                elif op == "bookmark":
                    pop.bookmark(m[1])
                elif op == "live":
                    pop.add_fitness(m[1], "live", float(m[2].get("score", 0.0)), healthy=bool(m[2].get("healthy", True)),
                                    metrics=m[2])
                elif op == "unhealthy":
                    if m[1] not in pop.state["unhealthy"]:
                        pop.state["unhealthy"].append(m[1])
                    pop.add_fitness(m[1], "live", 0.0, healthy=False, why=m[2])
                pop.save()
        except queue.Empty:
            pass
        now = time.time()
        if now >= next_t:
            if pop.state["counter"] % 5 == 0 and disk_over(pop, c):
                if not paused_disk:
                    put(("log", f"breeding paused: evo/ is over {c['max_disk_mb']:g} MB (nothing is deleted)"))
                paused_disk = True
                next_t = now + 60
                continue
            paused_disk = False
            protect = {pop.state.get("playing")} | set(pop.state["bookmarks"])
            if pop.state["living"]:
                protect.add(max(pop.state["living"], key=pop.fitness))      # the elite stays
            t0 = time.time()
            try:
                res = breed_one(pop, rng, c, {p for p in protect if p})
            except Exception as ex:                                          # never let one child kill the breeder
                put(("log", f"breeding error: {type(ex).__name__}: {ex}"))
                res = None
            took = time.time() - t0
            if res:
                put(("born",) + res)
            # duty cycle: busy at most `duty` of the time
            next_t = time.time() + max(c["interval_s"], took * (1 / c["duty"] - 1))
        if os.name != "nt" and os.getppid() == 1:
            return
        time.sleep(0.2)


def disk_over(pop: Population, c) -> bool:
    from .population import disk_mb
    return disk_mb(pop.root) > c["max_disk_mb"]
