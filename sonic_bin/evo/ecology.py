"""The nursery's ecology, measured (7 Dec, docs/ecology.md): how varied the births are, how much new
ground they find, what the living have forgotten, how often a birth repeats an earlier one, and what
it all costs. It only reads a population (its record in play and its fossils); it changes nothing.

    python -m sonic_bin.evo.ecology report [--root evo/styles/ambient] [--json out.json]
    python -m sonic_bin.evo.ecology atlas  [--root ...]        the map, cell by cell
    python -m sonic_bin.evo.ecology shadow [--root ...]        what the shadow regulator would do (it does nothing)

The atlas is the map (quality-diversity, after MAP-Elites): Population's four niches (dark/bright at
400 Hz x still/moving at 5 LU) cut finer, on the same pre-listen measures, into 96 cells. Each cell
remembers the best organism ever heard there (by Ears' pre-listen score alone: no votes and no
predicted taste, so the map does not shrink to what the taste model already likes) and how many
births landed in it. Only pre-listens under today's rules in today's world are placed: an older
listen heard the organism in another world, so it says nothing about where it sits now.

An organism Ben kicked out, or whose first vote from Ben was a dislike, is never a cell's best: a
verdict on quality stands. A later dislike after a like is familiarity ("heard it enough"), not
quality, and does not count against it here (evo/taste.py reads votes the same way). Visitors' votes
are not read at all.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

from ..config import ROOT, load
from .population import Population, history

# The map's axes: (name, the pre-listen measure, the edges between its bins, the bins in words).
# The first two refine Population.niche (its edges, 400 Hz and 5 LU, are edges here too); the edges
# between them sit near the quartiles of the 1,214 births heard in the ambient world on 6-7 Dec.
AXES = (
    ("bright", "brightness_hz", (150.0, 250.0, 400.0), ("deep", "dark", "dim", "bright")),
    ("swell", "lra_lu", (3.5, 5.0, 8.0), ("still", "breathing", "swelling", "heaving")),
    ("wide", "width", (0.3, 0.5), ("narrow", "open", "wide")),
    ("change", "spectral_change", (0.07,), ("steady", "shifting")),
)
CELLS = int(np.prod([len(a[3]) for a in AXES]))
K_NEAR = 5                  # a birth's novelty: its mean distance to this many nearest earlier births ...
REF = 400                   # ... among the REF births before it (all earlier births would make novelty fall
                            # simply because the record grows)
SAME = 0.001                # closer than this to an earlier birth: the same sound (an inaudible change)
COPY = 0.03                 # closer than this to an earlier birth (Population.descriptor's axes): a repeat
GOOD = 0.75                 # a cell's best at or above this pre-listen score counts as "worth keeping"
WINDOW = 200                # births per window in the trends


def place(desc: dict | None) -> tuple | None:
    """The cell a pre-listen's descriptors fall in, or None when a measure is missing."""
    if not desc:
        return None
    cell = []
    for _, key, edges, _ in AXES:
        v = desc.get(key)
        if v is None and key == "brightness_hz":
            v = desc.get("centroid")
        if v is None:
            return None
        cell.append(int(np.searchsorted(edges, float(v), side="right")))
    return tuple(cell)


def cell_name(cell) -> str:
    return " · ".join(a[3][i] for a, i in zip(AXES, cell))


def niche_of(cell) -> str:
    """The Population niche a cell lies in (the map only cuts those four finer)."""
    return f"{'dark' if cell[0] < 3 else 'bright'} {'moving' if cell[1] >= 2 else 'still'}"


def vetoed(L: dict) -> bool:
    """Ben judged its quality: a kick-out, or a first vote of his that was a dislike."""
    if L.get("kicked"):
        return True
    for f in L.get("fitness", []):
        if f.get("kind") == "vote" and f.get("by", "user") in ("user", None):
            return float(f.get("value", 0)) < 0
    return False


def _vector(desc: dict) -> list:
    """Population.descriptor's six axes, from a pre-listen's descriptors (the one definition)."""
    p = Population.__new__(Population)
    p.lineage = {"x": {"fitness": [{"kind": "prelisten", "descriptors": desc}]}}
    return p.descriptor("x")


def birth(gid: str, L: dict, version: str | None = None, world: str | None = None) -> dict | None:
    """One organism's place on the map, from its latest pre-listen under these rules in this world
    (default: today's); None when it has none."""
    from .audition import JUDGE_WORLD
    from .fitness import SCORING_VERSION
    version, world = version or SCORING_VERSION, world or JUDGE_WORLD
    pre = [f for f in L.get("fitness", []) if f.get("kind") == "prelisten"
           and f.get("version") == version and (f.get("world") or JUDGE_WORLD) == world]
    if not pre or not pre[-1].get("descriptors"):
        return None
    f = pre[-1]
    cell = place(f["descriptors"])
    if cell is None:
        return None
    return {"id": gid, "born": float(L.get("born", 0)), "heard": float(f.get("t", L.get("born", 0))),
            "fitness": float(f.get("value", 0.0)), "desc": f["descriptors"], "cell": cell,
            "vector": _vector(f["descriptors"]), "status": L.get("status"),
            "roots": list(L.get("roots", [])), "vetoed": vetoed(L),
            "rejected": L.get("status") == "rejected"}


def births(root: Path, version: str | None = None, world: str | None = None) -> list[dict]:
    """Every organism ever pre-listened under these rules in this world (default: today's), oldest
    first: id, when, score, descriptors, cell, status, founder lines, whether Ben vetoed it."""
    out = [b for b in (birth(gid, L, version, world) for gid, L in history(Path(root)).items()) if b]
    out.sort(key=lambda b: b["heard"])
    return out


class Atlas:
    """cell -> its best organism so far, its score, and how many births landed there."""

    def __init__(self, can=None):
        self.cells: dict = {}
        self.can = can              # id -> bool: may it be a cell's best (the breeder: its genome is on disk)

    def add(self, b: dict) -> bool:
        """Place one birth. True when it opened a cell no birth had reached."""
        c = self.cells.get(b["cell"])
        new = c is None
        if new:
            c = self.cells[b["cell"]] = {"visits": 0, "best": None, "fitness": 0.0, "last": 0.0}
        c["visits"] += 1
        c["last"] = max(c["last"], b["heard"])
        if not b["vetoed"] and not b["rejected"] and b["fitness"] > c["fitness"] and (self.can is None or self.can(b["id"])):
            c["best"], c["fitness"] = b["id"], b["fitness"]
        return new

    @classmethod
    def of(cls, bs: list[dict], can=None) -> "Atlas":
        a = cls(can)
        for b in bs:
            a.add(b)
        return a

    def good(self, at_least: float = GOOD) -> dict:
        return {c: v for c, v in self.cells.items() if v["best"] and v["fitness"] >= at_least}

    def rows(self) -> list[dict]:
        return [{"cell": list(c), "name": cell_name(c), "niche": niche_of(c), **v}
                for c, v in sorted(self.cells.items())]


def _novelty(V: np.ndarray, k: int = K_NEAR, ref: int = REF) -> tuple[np.ndarray, np.ndarray]:
    """For each birth (rows in birth order): the mean distance to its k nearest among the `ref` births
    before it (nan until `ref` births have come), and the distance to the nearest of ALL earlier births."""
    n = len(V)
    nov, near = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(1, n):
        d = np.sqrt(((V[:i] - V[i]) ** 2).sum(axis=1))
        near[i] = d.min()
        if i >= ref:
            nov[i] = np.sort(d[-ref:])[:k].mean()
    return nov, near


def _entropy(counts) -> float:
    """How evenly the births spread over the cells they reached: 1 = evenly, 0 = all in one."""
    p = np.array([c for c in counts if c > 0], float)
    if len(p) < 2:
        return 0.0
    p /= p.sum()
    return float(-(p * np.log(p)).sum() / math.log(len(p)))


def measure(root: Path, window: int = WINDOW) -> dict:
    """The baseline: every measure in one dict (docs/ecology.md says what each one means)."""
    root = Path(root)
    pop = Population(root)
    bs = births(root)
    if not bs:
        return {"births": 0}
    V = np.array([b["vector"] for b in bs], float)
    nov, near = _novelty(V)
    atlas, opened = Atlas(), []
    for b in bs:
        opened.append(atlas.add(b))
    living = [b for b in bs if b["id"] in set(pop.state["living"])]
    live_cells = {b["cell"] for b in living}
    good = atlas.good()
    lost = {c: v for c, v in good.items() if c not in live_cells}
    hours = max(1e-9, (bs[-1]["heard"] - bs[0]["heard"]) / 3600)
    gaps = np.diff([b["heard"] for b in bs])
    trend = []
    for s in range(0, len(bs), window):
        e = min(len(bs), s + window)
        if e - s < window // 2:
            break
        w = bs[s:e]
        trend.append({
            "births": [s, e], "from": time.strftime("%d %b %H:%M", time.localtime(w[0]["heard"])),
            "novelty": round(float(np.nanmean(nov[s:e])), 4) if not np.isnan(nov[s:e]).all() else None,
            "repeats": round(float(np.mean(near[s:e][~np.isnan(near[s:e])] < COPY)), 3),
            "same": round(float(np.mean(near[s:e][~np.isnan(near[s:e])] < SAME)), 3),
            "new_cells": int(sum(opened[s:e])),
            "cells_visited": len({b["cell"] for b in w}),
            "evenness": round(_entropy(list(_count(b["cell"] for b in w).values())), 3),
            "fitness": round(float(np.median([b["fitness"] for b in w])), 3),
            "kept": round(float(np.mean([b["status"] == "living" for b in w])), 3),
            "lines": len({r for b in w for r in b["roots"]}),
        })
    from .overnight import diversity
    d = diversity(pop)
    dist_l = [float(np.linalg.norm(np.array(a["vector"]) - np.array(b["vector"])))
              for i, a in enumerate(living) for b in living[i + 1:]]
    taste = pop.state.get("taste") or {}
    pred = [p for p in (taste.get("pred") or {}).values()]
    spread = V.std(axis=0)
    last_new = max((i for i, o in enumerate(opened) if o), default=0)
    return {
        "root": str(root), "births": len(bs), "hours": round(hours, 1),
        "first": time.strftime("%Y-%m-%d %H:%M", time.localtime(bs[0]["heard"])),
        "last": time.strftime("%Y-%m-%d %H:%M", time.localtime(bs[-1]["heard"])),
        "diversity": {
            "living": len(living), "living_distance": round(float(np.mean(dist_l)), 3) if dist_l else 0.0,
            "living_niches": d["niches"], "living_cells": len(live_cells), "keys": d["keys"],
            "births_distance": round(float(_mean_pair(V)), 3),
            "axis_spread": {n: round(float(s), 4) for n, s in
                            zip(("bright", "wide", "swelling", "noisy", "changing", "loud"), spread)},
        },
        "coverage": {
            "cells": CELLS, "reached": len(atlas.cells), "good": len(good),
            "good_not_living": len(lost), "evenness": round(_entropy([v["visits"] for v in atlas.cells.values()]), 3),
            "top_cell_share": round(max(v["visits"] for v in atlas.cells.values()) / len(bs), 3),
            "births_since_new_cell": len(bs) - 1 - last_new,
        },
        "novelty": {"mean": round(float(np.nanmean(nov)), 4) if len(bs) > REF else None,
                    "first_window": next((w["novelty"] for w in trend if w["novelty"] is not None), None),
                    "last_window": trend[-1]["novelty"] if trend else None},
        "repetition": {"repeats": round(float(np.mean(near[1:] < COPY)), 3), "copy_distance": COPY,
                       "same": round(float(np.mean(near[1:] < SAME)), 3),
                       "nearest_median": round(float(np.nanmedian(near)), 4)},
        "lineage": {"living_lines": d["families"], "biggest_family": d["biggest_family"],
                    "living_from_dreams": sum(1 for b in living if any(r.startswith("dream") for r in b["roots"])),
                    "lines_ever": len({r for b in bs for r in b["roots"]})},
        "taste": {"weight": taste.get("weight", 0.0), "accuracy": taste.get("loo_accuracy"),
                  "living_pred_mean": round(float(np.mean(pred)), 3) if pred else None,
                  "living_pred_min": round(float(np.min(pred)), 3) if pred else None},
        "cost": {"births_per_hour": round(len(bs) / hours, 1),
                 "seconds_between_births": round(float(np.median(gaps)), 1) if len(gaps) else None,
                 "rejected": round(float(np.mean([b["rejected"] for b in bs])), 3),
                 "kept_share": round(float(np.mean([b["status"] == "living" for b in bs])), 4),
                 "record_mb": round(sum(p.stat().st_size for p in [root / "lineage.json",
                                                                   *(root / "fossils").glob("*.jsonl")] if p.exists()) / 1e6, 2)},
        "trend": trend,
        "lost": [{"name": cell_name(c), "niche": niche_of(c), "best": v["best"], "fitness": round(v["fitness"], 3),
                  "visits": v["visits"]} for c, v in sorted(lost.items(), key=lambda kv: -kv[1]["fitness"])],
    }


def _count(it) -> dict:
    out = {}
    for x in it:
        out[x] = out.get(x, 0) + 1
    return out


def _mean_pair(V: np.ndarray, cap: int = 600) -> float:
    """Mean pairwise distance (of an even sample when there are many)."""
    if len(V) > cap:
        V = V[np.linspace(0, len(V) - 1, cap).astype(int)]
    d = np.sqrt(((V[:, None, :] - V[None, :, :]) ** 2).sum(axis=2))
    n = len(V)
    return float(d.sum() / (n * (n - 1))) if n > 1 else 0.0


def words(m: dict) -> str:
    """The baseline in plain words."""
    if not m.get("births"):
        return "No births under today's rules in this population yet."
    d, c, n, r, L, t, k = (m[x] for x in ("diversity", "coverage", "novelty", "repetition", "lineage", "taste", "cost"))
    lines = [
        f"{m['births']} births heard under today's rules, {m['first']} to {m['last']} ({m['hours']} h).",
        f"Diversity: the {d['living']} living sit {d['living_distance']} apart on average (all births: "
        f"{d['births_distance']}), in {len(d['living_niches'])} of 4 niches and {d['living_cells']} of {c['cells']} map cells, "
        f"{d['keys']} keys.",
        f"Coverage: births have reached {c['reached']} of {c['cells']} cells; {c['good']} hold something scoring "
        f"{GOOD}+; {c['good_not_living']} of those have no living organism. The busiest cell took "
        f"{c['top_cell_share']:.0%} of all births. Last new cell: {c['births_since_new_cell']} births ago.",
        f"Novelty (distance to the {K_NEAR} nearest of the {REF} births before): {n['first_window']} in the first "
        f"window it can be measured, {n['last_window']} in the latest.",
        f"Repetition: {r['repeats']:.0%} of births land within {r['copy_distance']} of an earlier one; "
        f"{r['same']:.0%} are the same sound as an earlier birth (an inaudible change).",
        f"Lineage: biggest family {L['biggest_family']} of {d['living']}; {L['living_from_dreams']} living descend from "
        f"dreams; {L['lines_ever']} founder lines have had births.",
        f"Taste: weight {t['weight']}, the living are predicted liked at {t['living_pred_mean']} on average.",
        f"Cost: {k['births_per_hour']} births an hour, one every {k['seconds_between_births']} s; "
        f"{k['kept_share']:.1%} are still living; the record is {k['record_mb']} MB.",
        "", "births        novelty repeats same  new cells  cells  evenness  median score",
    ]
    for w in m["trend"]:
        lines.append(f"{w['births'][0]:>5}-{w['births'][1]:<6} {str(w['novelty'] or '-'):<7} {w['repeats']:<7.0%} {w['same']:<5.0%} {w['new_cells']:<10} "
                     f"{w['cells_visited']:<6} {w['evenness']:<9} {w['fitness']}")
    return "\n".join(lines)


# --- the shadow regulator (a bounded meta-homeostat that only watches) ------------------------------
# What it would turn, how far, and when. It never turns anything: `shadow` only says what it would do
# and why, and appends that to logs/ecology-shadow.jsonl. Every band below comes from the 6-7 Dec
# baseline (docs/ecology.md); none is a taste call, and none touches votes, visitors or the radio.
CONTROLS = {
    "curious_every": {"what": "[evolution] curious_every: every Nth offspring comes from a rarely visited cell's best",
                      "off": 0, "most": 10, "least": 50, "step": "one notch (50 -> 25 -> 10) a day at most"},
}
BANDS = {
    "novelty_floor": 0.060,        # the latest window's novelty under this (baseline windows: 0.069-0.075)
    "repeats_ceiling": 0.55,       # more than this share of births repeating an earlier one (baseline: 0.40-0.48)
    "stale_births": 400,           # this many births without a new cell (baseline: 92 at most between the later ones)
    "living_distance_floor": 0.30, # the stop rule is 0.25 (evo/overnight.MIN_DISTANCE): act before it does
    "healthy_novelty": 0.080,      # at or above this with nothing else pressing: do less
}


def shadow(m: dict, current: int = 0) -> dict:
    """What the regulator would do with [evolution] curious_every, given the measures. One control,
    one notch at a time, from the latest full window only; in doubt it holds."""
    if not m.get("trend"):
        return {"action": "hold", "why": ["too few births to judge"], "curious_every": current}
    w, c, d = m["trend"][-1], m["coverage"], m["diversity"]
    notches = [0, 50, 25, 10]                       # off, then more often
    i = notches.index(current) if current in notches else 0
    why, press = [], 0
    if w["novelty"] is None:
        return {"action": "hold", "why": [f"fewer than {REF} births to measure novelty against"], "curious_every": current}
    if w["novelty"] < BANDS["novelty_floor"]:
        why.append(f"novelty {w['novelty']} is under {BANDS['novelty_floor']}")
        press += 1
    if w["repeats"] > BANDS["repeats_ceiling"]:
        why.append(f"{w['repeats']:.0%} of the latest births repeat an earlier one (over {BANDS['repeats_ceiling']:.0%})")
        press += 1
    if c["births_since_new_cell"] > BANDS["stale_births"]:
        why.append(f"no new cell in {c['births_since_new_cell']} births")
        press += 1
    if d["living_distance"] < BANDS["living_distance_floor"]:
        why.append(f"the living sit {d['living_distance']} apart (the stop rule is 0.25)")
        press += 1
    if press >= 2 and i < len(notches) - 1:        # one noisy measure alone moves nothing
        return {"action": "more curiosity", "why": why, "curious_every": notches[i + 1], "was": current}
    if press == 0 and w["novelty"] >= BANDS["healthy_novelty"] and i > 0:
        return {"action": "less curiosity", "why": [f"healthy: novelty {w['novelty']}, repeats {w['repeats']:.0%}"],
                "curious_every": notches[i - 1], "was": current}
    return {"action": "hold", "why": why or ["inside every band"], "curious_every": current}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("report", "atlas", "shadow"))
    ap.add_argument("--root", default=None)
    ap.add_argument("--json", default=None, help="also write the measures to this file")
    a = ap.parse_args(argv)
    conf = load()
    root = Path(a.root) if a.root else ROOT / conf.get("nursery", {}).get("root", "evo/styles/ambient")
    if a.what == "atlas":
        at = Atlas.of(births(root))
        print(f"{len(at.cells)} of {CELLS} cells reached\n")
        for r in sorted(at.rows(), key=lambda r: -r["visits"]):
            print(f"{r['visits']:>5} births  best {r['best'] or '-':<8} {r['fitness']:.2f}  {r['name']}  ({r['niche']})")
        return 0
    m = measure(root)
    if a.json:
        Path(a.json).write_text(json.dumps(m, indent=1))
    if a.what == "report":
        print(words(m))
        return 0
    now = int(conf.get("evolution", {}).get("curious_every", 0) or 0)
    s = shadow(m, now)
    print(f"shadow: {s['action']} (curious_every {now} -> {s['curious_every']}); " + "; ".join(s["why"]))
    print("Nothing was changed: the shadow regulator only watches.")
    log = ROOT / "logs" / "ecology-shadow.jsonl"
    log.parent.mkdir(exist_ok=True)
    with open(log, "a") as f:
        f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "root": str(root), **s,
                            "window": m["trend"][-1] if m.get("trend") else None}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
