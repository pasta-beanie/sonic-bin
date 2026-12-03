"""Unattended breeding: no sound, no window, many helpers, with checkpoints and a stop rule.

    python -m sonic_bin.evo.overnight --hours 8 --workers 6

The breeder runs exactly as it does under `run.py` (same selection, taste, niches, family cap
and fresh blood), only faster: more helpers at full duty. sonic-bin must be closed: the breeder
is the population's only writer.

Every CHECK_S it measures diversity; every CHECKPOINT_S it copies the population to
evo/snapshots/overnight-<time>/ (nothing is ever deleted). Breeding stops early if
  fewer than MIN_NICHES niches are filled,
  one founder line holds more than MAX_FAMILY living organisms, or
  the living sound too alike (mean pairwise sound distance below MIN_DISTANCE),
  or the disk has less than MIN_FREE_GB free,
so the worst case is a paused run with good checkpoints, not a night of decay.
Log: logs/overnight.log; summary: evo/reviews/overnight-<date>.json.
"""
from __future__ import annotations

import argparse
import itertools
import json
import multiprocessing as mp
import queue
import shutil
import subprocess
import sys
import time

import numpy as np

from ..config import ROOT, load
from .population import EVO, Population

CHECK_S = 600.0
CHECKPOINT_S = 3600.0
MIN_NICHES = 4
MAX_FAMILY = 12
MIN_DISTANCE = 0.5
MIN_FREE_GB = 2.0          # the Mac itself needs room: never breed into a nearly full disk
LOG = ROOT / "logs" / "overnight.log"


def diversity(pop: Population) -> dict:
    liv = pop.state["living"]
    D = [np.array(d) for d in (pop.descriptor(g) for g in liv) if d is not None]
    dist = [float(np.linalg.norm(a - b)) for a, b in itertools.combinations(D, 2)]
    voices = set()
    for g in liv:
        try:
            voices.add(tuple(sorted({L.get("voice") for L in pop.genome(g).get("layer", [])})))
        except KeyError:
            pass
    fam = pop.family_counts()
    return {"living": len(liv), "niches": pop.niche_counts(), "families": fam,
            "biggest_family": max(fam.values()) if fam else 0, "voice_mixes": len(voices),
            "distance": round(float(np.mean(dist)), 3) if dist else 0.0, "free_gb": round(free_gb(pop.root), 1)}


def free_gb(path) -> float:
    return shutil.disk_usage(path).free / 1e9


def stop_reason(d: dict) -> str | None:
    if d.get("free_gb", 99) < MIN_FREE_GB:
        return f"the disk is nearly full ({d['free_gb']:.1f} GB free, minimum {MIN_FREE_GB:g})"
    filled = sum(1 for n in d["niches"].values() if n > 0)
    if filled < MIN_NICHES:
        return f"only {filled} niches filled (minimum {MIN_NICHES})"
    if d["biggest_family"] > MAX_FAMILY:
        return f"one founder line holds {d['biggest_family']} living (maximum {MAX_FAMILY})"
    if d["distance"] < MIN_DISTANCE:
        return f"the living sound too alike (distance {d['distance']} < {MIN_DISTANCE})"
    return None


def checkpoint(root, tag: str):
    dest = root / "snapshots" / f"overnight-{tag}"
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("state.json", "lineage.json"):
        if (root / name).exists():
            shutil.copy2(root / name, dest / name)
    if (root / "genomes").exists():
        shutil.copytree(root / "genomes", dest / "genomes", dirs_exist_ok=True)
    return dest


def say(text: str):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}"
    print(line, flush=True)
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def sonic_bin_running() -> bool:
    r = subprocess.run(["pgrep", "-f", "run.py"], capture_output=True, text=True)
    return bool(r.stdout.strip())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=8.0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--duty", type=float, default=1.0)
    ap.add_argument("--root", default=None, help="population folder (default evo/); a copy for trials")
    ap.add_argument("--check-min", type=float, default=CHECK_S / 60, help="minutes between diversity checks")
    args = ap.parse_args(argv)
    from pathlib import Path
    check_s = args.check_min * 60
    if sonic_bin_running():
        print("sonic-bin is running: close it first (the breeder must be the population's only writer).")
        return 1
    root = Path(args.root) if args.root else EVO
    if free_gb(root) < MIN_FREE_GB:
        print(f"Only {free_gb(root):.1f} GB free on this disk: free at least {MIN_FREE_GB:g} GB first.")
        return 1
    cfg = {**load().get("evolution", {}), "workers": args.workers, "duty": args.duty, "mode": "normal"}
    pop = Population(root)
    start = diversity(pop)
    say(f"start: {args.hours:g} h, {args.workers} helpers at duty {args.duty:g}, fresh blood every "
        f"{cfg.get('fresh_blood_every')}; {json.dumps(start)}")
    checkpoint(root, time.strftime("%Y%m%d-%H%M") + "-start")

    from .live import _breeder_entry
    ctx = mp.get_context("spawn")
    inq, outq = ctx.Queue(), ctx.Queue()
    proc = ctx.Process(target=_breeder_entry, args=(inq, outq, cfg, str(root)), name="sonic-bin-breeder")
    proc.start()
    t0 = time.time()
    next_check, next_cp = t0 + check_s, t0 + CHECKPOINT_S
    births = {"living": 0, "archived": 0, "rejected": 0}
    fresh = {"tried": 0, "joined": 0}
    reason, last = None, start
    try:
        while time.time() - t0 < args.hours * 3600 and proc.is_alive():
            try:
                m = outq.get(timeout=5.0)
            except queue.Empty:
                m = None
            if m and m[0] == "born":
                gid, fit, parents, notes, status = m[1:6]
                births[status] = births.get(status, 0) + 1
                if any(str(n).startswith("fresh blood") for n in notes):
                    fresh["tried"] += 1
                    fresh["joined"] += status == "living"
                    say(f"fresh blood {gid} from {parents[0]}: {status} (fitness {fit:.2f})")
            elif m and m[0] == "log":
                say(f"breeder: {m[1]}")
            now = time.time()
            if now >= next_check:
                next_check = now + check_s
                try:
                    last = diversity(Population(root))
                except Exception as ex:          # a file mid-write: try again next time
                    say(f"check skipped: {ex}")
                    continue
                say(f"check: births {births}, fresh {fresh}; {json.dumps(last)}")
                reason = stop_reason(last)
                if reason:
                    say(f"STOP: {reason}")
                    break
            if now >= next_cp:
                next_cp = now + CHECKPOINT_S
                say(f"checkpoint: {checkpoint(root, time.strftime('%Y%m%d-%H%M'))}")
    finally:
        inq.put(("quit",))
        proc.join(timeout=30)
        if proc.is_alive():
            proc.terminate()
        end = diversity(Population(root))
        cp = checkpoint(root, time.strftime("%Y%m%d-%H%M") + "-end")
        summary = {"hours": round((time.time() - t0) / 3600, 2), "births": births, "fresh": fresh,
                   "stopped_early": reason, "start": start, "end": end, "final_checkpoint": str(cp)}
        (root / "reviews").mkdir(exist_ok=True)
        (root / "reviews" / f"overnight-{time.strftime('%Y%m%d')}.json").write_text(json.dumps(summary, indent=2))
        say(f"end: {json.dumps(summary)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
