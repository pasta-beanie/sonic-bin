"""A breeding trial on a COPY of a population (7 Dec, docs/ecology.md): the same start and the same
seed, bred twice or more with one [evolution] setting changed, measured by evo/ecology.py.

    python -m sonic_bin.tools.breeding_trial --root evo/styles/ambient --out renders/trials/curious \\
        --births 100 --seeds 1 2 --arm base --arm curious:curious_every=5

It never writes to --root: each arm breeds in its own copy under --out (<arm>_s<seed>/), with the
breeder's own steps (make_next, evaluate_staged, accept_child), so what is tried is what would run.
Offspring are made a few at a time (--workers), pre-listened side by side and accepted in the order
they were made, so a run with the same seed gives the same births on any machine. Limits: --births
per arm (at most MAX_BIRTHS), one pre-listen per birth (about half a minute of one core); nothing
is sent anywhere and no votes are cast. Results: <out>/results.json and one births.jsonl per arm.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from ..config import ROOT, load
from ..evo import ecology
from ..evo.breeder import DEFAULTS, _protected, accept_child, atlas_of, evaluate_staged, make_next
from ..evo.overnight import diversity
from ..evo.population import COPY_ALL, Population

MAX_BIRTHS = 400            # per arm: a trial is a bounded experiment, not a second nursery
ALLOWED = ("curious_every", "fresh_blood_every", "crossover", "tournament", "adaptive_mutation")   # what an arm may set


def copy_population(src: Path, dest: Path):
    """The population's files (population.COPY_ALL: archive included, snapshots never) into dest."""
    dest.mkdir(parents=True, exist_ok=True)
    for name in COPY_ALL:
        s = src / name.rstrip("/")
        if s.is_dir():
            shutil.copytree(s, dest / s.name, dirs_exist_ok=True)
        elif s.exists():
            shutil.copy2(s, dest / s.name)


def summarise(root: Path, before: list[dict], new_ids: list[str]) -> dict:
    """What an arm's own births found, against everything heard before the trial."""
    pop = Population(root)
    every = {b["id"]: b for b in ecology.births(root)}
    new = [every[g] for g in new_ids if g in every]
    old_cells = {b["cell"] for b in before}
    start = ecology.Atlas.of(before)
    V0 = np.array([b["vector"] for b in before], float)
    nov, same, copies, opened, seen = [], 0, 0, [], set(old_cells)
    V = V0
    for b in new:
        v = np.array(b["vector"], float)
        d = np.sqrt(((V - v) ** 2).sum(axis=1))
        nov.append(float(np.sort(d[-ecology.REF:])[:ecology.K_NEAR].mean()))
        same += d.min() < ecology.SAME
        copies += d.min() < ecology.COPY
        if b["cell"] not in seen:
            opened.append(b["id"])
            seen.add(b["cell"])
        V = np.vstack([V, v])
    rare = [b for b in new if start.cells.get(b["cell"], {"visits": 0})["visits"] <= 5]
    living = set(pop.state["living"])
    live_cells = {every[g]["cell"] for g in living if g in every}
    after = ecology.Atlas.of(list(every.values()))
    d = diversity(pop)
    return {
        "births": len(new), "rejected": sum(b["rejected"] for b in new),
        "median_score": round(float(np.median([b["fitness"] for b in new])), 3) if new else None,
        "novelty": round(float(np.mean(nov)), 4) if nov else None,
        "same_sound": int(same), "repeats": int(copies),
        "new_cells": opened, "in_rare_cells": len(rare),
        "rare_good": [b["id"] for b in rare if b["fitness"] >= ecology.GOOD and not b["rejected"]],
        "joined_and_stayed": [b["id"] for b in new if b["id"] in living],
        "living": {"distance": d["distance"], "niches": d["niches"], "cells": len(live_cells), "keys": d["keys"],
                   "biggest_family": d["biggest_family"],
                   "median_score": round(float(np.median([pop.fitness(g) for g in living])), 3)},
        "good_cells": len(after.good()), "good_cells_not_living": sum(1 for c in after.good() if c not in live_cells),
    }


def run_arm(src: Path, dest: Path, settings: dict, seed: int, n: int, workers: int, pool, say=print) -> dict:
    copy_population(src, dest)
    before = ecology.births(dest)
    c = {**DEFAULTS, **load().get("evolution", {}), **settings, "seed": seed}
    pop = Population(dest, c["population"])
    rng = np.random.default_rng([seed, pop.state["counter"]])
    atlas = atlas_of(pop) if int(c.get("curious_every") or 0) > 0 else None
    log, new_ids, t0 = open(dest / "births.jsonl", "a"), [], time.time()
    while len(new_ids) < n:
        made = [m for m in (make_next(pop, rng, c, atlas) for _ in range(min(workers, n - len(new_ids)))) if m]
        if not made:
            break
        Fs = pool.map(evaluate_staged, [m[0] for m in made], [c.get("quick_s", 8.0)] * len(made),
                      [c["prelisten_s"]] * len(made), [c["min_fitness"]] * len(made))
        for (child, parents, notes), F in zip(made, Fs):
            gid, fit, _, _, status = accept_child(pop, child, parents, notes, F, c, _protected(pop))
            b = ecology.birth(gid, pop.lineage.get(gid, {}))
            if atlas is not None and b:
                atlas.add(b)
            new_ids.append(gid)
            log.write(json.dumps({"id": gid, "parents": parents, "notes": notes, "status": status, "fitness": fit,
                                  "cell": ecology.cell_name(b["cell"]) if b else None}) + "\n")
            log.flush()
        say(f"  {dest.name}: {len(new_ids)}/{n} births, {time.time() - t0:.0f} s")
    log.close()
    out = summarise(dest, before, new_ids)
    out["seconds"] = round(time.time() - t0)
    out["settings"] = settings
    return out


def parse_arm(text: str) -> tuple[str, dict]:
    """"name" or "name:key=value,key=value" with keys from ALLOWED only."""
    name, _, rest = text.partition(":")
    settings = {}
    for kv in filter(None, rest.split(",")):
        k, _, v = kv.partition("=")
        if k not in ALLOWED:
            raise SystemExit(f"{k}: an arm may only set {', '.join(ALLOWED)}")
        settings[k] = json.loads(v)
    return name, settings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=None, help="the population to copy (never written)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--births", type=int, default=100)
    ap.add_argument("--seeds", type=int, nargs="+", default=[1])
    ap.add_argument("--arm", action="append", required=True)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args(argv)
    src = Path(a.root) if a.root else ROOT / load().get("nursery", {}).get("root", "evo/styles/ambient")
    out = Path(a.out)
    if out.resolve() == src.resolve() or src.resolve() in out.resolve().parents:
        raise SystemExit("--out must be outside the population it copies")
    n = min(int(a.births), MAX_BIRTHS)
    arms = [parse_arm(x) for x in a.arm]
    out.mkdir(parents=True, exist_ok=True)
    res_path = out / "results.json"
    results = json.loads(res_path.read_text()) if res_path.exists() else {}
    with ProcessPoolExecutor(a.workers, mp_context=mp.get_context("spawn")) as pool:
        for seed in a.seeds:
            for name, settings in arms:
                key = f"{name}_s{seed}"
                if key in results:
                    continue                        # a trial cut short carries on where it stopped
                if (out / key).exists():
                    shutil.rmtree(out / key)        # a half-bred arm starts again: its own copy only
                print(f"{key}: {settings or 'as it is'}", flush=True)
                results[key] = run_arm(src, out / key, settings, seed, n, a.workers, pool,
                                       say=lambda t: print(t, flush=True))
                res_path.write_text(json.dumps(results, indent=1))
    print(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
