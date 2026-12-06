"""Unattended breeding: no sound, no window, many helpers, with checkpoints and a stop rule.

    python -m sonic_bin.evo.overnight --hours 8 --workers 6
    python -m sonic_bin.evo.overnight --forever --notify      the Pi's nursery (config.toml [nursery])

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

--forever is the nursery (docs/plan-pi-nursery.md): no end, a checkpoint every checkpoint_h,
and root, helpers, duty and the free-disk minimum from [nursery]. A stop rule ends it with
exit code 0, so its service does not restart into a bad population: Ben or Claude looks first.
A crash exits 1, and the service restarts it. On Linux the temperature pauses new offspring
above pause_c and resumes them below resume_c. --notify sends an ntfy message on start, on a
stop rule and on a crash ([nursery] ntfy_topic; nothing is sent while it is empty).
Log: logs/overnight.log (each birth with its fitness, each vote counted, the checks, pauses and
stops; the Pi's Nursery page shows it); summary: evo/reviews/overnight-<date>.json.
"""
from __future__ import annotations

import argparse
import itertools
import json
import multiprocessing as mp
import queue
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from ..config import ROOT, load
from .population import EVO, Population

CHECK_S = 600.0
CHECKPOINT_S = 3600.0
MIN_NICHES = 2            # of the four ambient niches (dark/bright x still/moving; the founders fill 3)
MAX_FAMILY = 12
MIN_DISTANCE = 0.25       # mean pairwise distance on the s4 descriptor axes (the founders: 0.43)
MIN_FREE_GB = 2.0          # the Mac itself needs room: never breed into a nearly full disk
TEMP_S = 30.0              # how often the temperature is read (the nursery's pause)
POLL_S = 5.0               # the longest wait for the breeder's news
THERMAL = Path("/sys/class/thermal/thermal_zone0/temp")   # Linux, in thousandths of a degree; none on the Mac
NTFY = "https://ntfy.sh/"
LOG = ROOT / "logs" / "overnight.log"


def diversity(pop: Population) -> dict:
    liv = pop.state["living"]
    D = [np.array(d) for d in (pop.descriptor(g) for g in liv) if d is not None]
    dist = [float(np.linalg.norm(a - b)) for a, b in itertools.combinations(D, 2)]
    keys = set()                              # how many different keys (mode on root) the living play in
    for g in liv:
        try:
            t = pop.genome(g).get("tuning", {})
            keys.add((t.get("mode"), round(float(t.get("root_hz", 0)), 1)))
        except KeyError:
            pass
    fam = pop.family_counts()
    return {"living": len(liv), "niches": pop.niche_counts(), "families": fam,
            "biggest_family": max(fam.values()) if fam else 0, "keys": len(keys),
            "distance": round(float(np.mean(dist)), 3) if dist else 0.0, "free_gb": round(free_gb(pop.root), 1)}


def free_gb(path) -> float:
    return shutil.disk_usage(path).free / 1e9


def second_writer(root, conf: dict) -> str | None:
    """Block 6: while the Pi breeds the nursery's population ([nodes] breeder = "pi"), no other
    machine may breed it, or two breeders would write two different populations."""
    N = conf.get("nursery", {})
    if conf.get("nodes", {}).get("breeder", "local") != "pi":
        return None
    if Path(root).expanduser().resolve() != (ROOT / N.get("root", "evo/styles/ambient")).resolve():
        return None
    pi = str(N.get("host", "")).split("@")[-1].split(".")[0]
    if socket.gethostname().split(".")[0] == pi:
        return None                                   # the Pi itself: the nursery
    return (f"the Pi breeds {N.get('root')} (config.toml [nodes] breeder = \"pi\"): a second breeder here "
            f"would write a second population. Breed it on the Pi, or set breeder = \"local\".")


def stop_reason(d: dict, min_free_gb: float = MIN_FREE_GB) -> str | None:
    if d.get("free_gb", 99) < min_free_gb:
        return f"the disk is nearly full ({d['free_gb']:.1f} GB free, minimum {min_free_gb:g})"
    filled = sum(1 for n in d["niches"].values() if n > 0)
    if filled < MIN_NICHES:
        return f"only {filled} niches filled (minimum {MIN_NICHES})"
    if d["biggest_family"] > MAX_FAMILY:
        return f"one founder line holds {d['biggest_family']} living (maximum {MAX_FAMILY})"
    if d["distance"] < MIN_DISTANCE:
        return f"the living sound too alike (distance {d['distance']} < {MIN_DISTANCE})"
    return None


class Thermostat:
    """Pause above pause_c, resume below resume_c (the gap keeps it from flickering)."""

    def __init__(self, pause_c: float = 80.0, resume_c: float = 70.0, path=None):
        self.pause_c, self.resume_c, self.path = pause_c, resume_c, Path(path or THERMAL)
        self.paused, self.last, self.peak = False, None, None

    def read(self) -> float | None:
        try:
            return int(self.path.read_text().strip()) / 1000.0
        except (OSError, ValueError):
            return None

    def step(self) -> str | None:
        """Read once: "pause", "resume" or None (no change, or no sensor)."""
        c = self.last = self.read()
        if c is None:
            return None
        self.peak = c if self.peak is None else max(self.peak, c)
        if not self.paused and c >= self.pause_c:
            self.paused = True
            return "pause"
        if self.paused and c <= self.resume_c:
            self.paused = False
            return "resume"
        return None


def notify(topic: str, text: str) -> bool:
    """One ntfy message. Best effort: a failed send is logged, never raised."""
    if not topic:
        return False
    import urllib.request
    try:
        req = urllib.request.Request(NTFY + topic, data=text.encode(), headers={"Title": "sonic-bin nursery"})
        urllib.request.urlopen(req, timeout=10).close()
        return True
    except Exception as ex:
        say(f"notify failed: {type(ex).__name__}: {ex}")
        return False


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
    ap.add_argument("--forever", action="store_true", help="the nursery: no end; settings from config.toml [nursery]")
    ap.add_argument("--notify", action="store_true", help="ntfy on start, stop rule and crash ([nursery] ntfy_topic)")
    ap.add_argument("--workers", type=int, default=None, help="helpers (default 6, or [nursery] with --forever)")
    ap.add_argument("--duty", type=float, default=None, help="each helper's share of time (default 1, or [nursery])")
    ap.add_argument("--root", default=None, help="population folder (default [nursery] root, evo/styles/ambient); a copy for trials")
    ap.add_argument("--check-min", type=float, default=CHECK_S / 60, help="minutes between diversity checks")
    args = ap.parse_args(argv)
    conf = load()
    N, forever = conf.get("nursery", {}), args.forever
    workers = args.workers if args.workers is not None else int(N.get("workers", 2)) if forever else 6
    duty = args.duty if args.duty is not None else float(N.get("duty", 0.5)) if forever else 1.0
    root = (Path(args.root).expanduser() if args.root else
            ROOT / Path(N.get("root", "evo/styles/ambient")).expanduser())
    min_free = float(N.get("min_free_gb", 4.0)) if forever else MIN_FREE_GB
    cp_s = float(N.get("checkpoint_h", 24.0)) * 3600 if forever else CHECKPOINT_S
    topic = str(N.get("ntfy_topic", "")) if args.notify else ""
    thermo = Thermostat(float(N.get("pause_c", 80.0)), float(N.get("resume_c", 70.0)))
    check_s = args.check_min * 60
    if forever:                                       # systemd's stop: end cleanly, not a crash
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if why := second_writer(root, conf):
        print(why[0].upper() + why[1:])
        return 1
    if sonic_bin_running():
        print("sonic-bin is running: close it first (the breeder must be the population's only writer).")
        return 1
    if free_gb(root) < min_free:
        msg = f"only {free_gb(root):.1f} GB free on this disk: free at least {min_free:g} GB first"
        if forever:                                   # a stop rule: no restart until someone looks
            say(f"STOP: {msg}")
            notify(topic, f"not started: {msg}")
            return 0
        print(msg[0].upper() + msg[1:] + ".")
        return 1
    cfg = {**conf.get("evolution", {}), "workers": workers, "duty": duty, "mode": "normal"}
    if forever:                                       # the nursery's own limit (block 5b) and its world turns
        cfg["max_disk_mb"] = float(N.get("max_disk_mb", 20000.0))
        cfg["worlds"] = list(N.get("worlds") or [])
        cfg["world_turn_h"] = float(N.get("world_turn_h", 6.0))
    pop = Population(root)
    start = diversity(pop)
    say(f"start: {'forever' if forever else f'{args.hours:g} h'}, {workers} helpers at duty {duty:g}, "
        f"fresh blood every {cfg.get('fresh_blood_every')}; {root}; {json.dumps(start)}")
    notify(topic, f"started: {workers} helpers at duty {duty:g}; {start['living']} living, "
                  f"sound distance {start['distance']}")
    checkpoint(root, time.strftime("%Y%m%d-%H%M") + "-start")

    from .live import _breeder_entry
    ctx = mp.get_context("spawn")
    inq, outq = ctx.Queue(), ctx.Queue()
    proc = ctx.Process(target=_breeder_entry, args=(inq, outq, cfg, str(root)), name="sonic-bin-breeder")
    proc.start()
    t0 = time.time()
    next_check, next_cp, next_temp = t0 + check_s, t0 + cp_s, t0
    births = {"living": 0, "archived": 0, "rejected": 0}
    fresh = {"tried": 0, "joined": 0}
    pauses = 0
    reason, crash, last = None, None, start
    try:
        while (forever or time.time() - t0 < args.hours * 3600) and proc.is_alive():
            try:
                m = outq.get(timeout=POLL_S)
            except queue.Empty:
                m = None
            if m and m[0] == "born":
                gid, fit, parents, notes, status = m[1:6]
                births[status] = births.get(status, 0) + 1
                kind = "born"
                if any(str(n).startswith("fresh blood") for n in notes):
                    fresh["tried"] += 1
                    fresh["joined"] += status == "living"
                    kind = "fresh blood"
                say(f"{kind} {gid} from {' × '.join(parents) or 'founder'}: {status} (fitness {fit:.2f})")
            elif m and m[0] == "log":
                say(f"breeder: {m[1]}")
            now = time.time()
            if now >= next_temp:
                next_temp = now + TEMP_S
                act = thermo.step()
                if act:
                    inq.put(("pause", act == "pause"))
                    pauses += act == "pause"
                    say(f"{act}: {thermo.last:.1f} °C (pause at {thermo.pause_c:g}, resume at {thermo.resume_c:g})")
            if now >= next_check:
                next_check = now + check_s
                try:
                    last = diversity(Population(root))
                except Exception as ex:          # a file mid-write: try again next time
                    say(f"check skipped: {ex}")
                    continue
                say(f"check: births {births}, fresh {fresh}; {json.dumps(last)}"
                    + (f"; {thermo.last:.1f} °C" if thermo.last is not None else ""))
                reason = stop_reason(last, min_free)
                if reason:
                    say(f"STOP: {reason}")
                    break
            if now >= next_cp:
                next_cp = now + cp_s
                say(f"checkpoint: {checkpoint(root, time.strftime('%Y%m%d-%H%M'))}")
        if reason is None and not proc.is_alive():
            crash = "the breeder stopped (logs/overnight.log has its last words)"
    except Exception as ex:
        crash = f"{type(ex).__name__}: {ex}"
        raise
    finally:
        inq.put(("quit",))
        proc.join(timeout=30)
        if proc.is_alive():
            proc.terminate()
        end = diversity(Population(root))
        cp = checkpoint(root, time.strftime("%Y%m%d-%H%M") + "-end")
        summary = {"hours": round((time.time() - t0) / 3600, 2), "births": births, "fresh": fresh,
                   "stopped_early": reason, "crashed": crash, "peak_c": thermo.peak, "pauses": pauses,
                   "start": start, "end": end, "final_checkpoint": str(cp)}
        (root / "reviews").mkdir(exist_ok=True)
        (root / "reviews" / f"overnight-{time.strftime('%Y%m%d')}.json").write_text(json.dumps(summary, indent=2))
        say(f"end: {json.dumps(summary)}")
        if reason:
            notify(topic, f"stopped: {reason}. It won't restart until someone looks.")
        if crash:
            notify(topic, f"crashed: {crash}. The service restarts it in a minute.")
    return 1 if crash else 0


if __name__ == "__main__":
    sys.exit(main())
