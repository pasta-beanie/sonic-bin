"""Runs the homeostat steward (nodes/homeostat.py) offline on a fixed four: the harmony and the weather
fixed by the seed, the room as live, no breeder, no votes, no TouchDesigner. The population is only
read (the last resort's candidates); nothing is written to evo/ or sent anywhere.

    python -m sonic_bin.tools.homeostat_run ranges                 # the safe ranges from Ben's saved four
    python -m sonic_bin.tools.homeostat_run disturb [--part pad --db 9 --at 120 --seconds 480 --mode act]
    python -m sonic_bin.tools.homeostat_run disturb --mode off     # the same push with no homeostat

disturb pushes one part's level by --db at --at seconds (a 4 s ramp, on the part's own layers: a hand on
a fader the homeostat does not hold) and leaves it there. Writes renders/homeostat/<name>.wav (raw),
<name>_listen.wav (at -20 LUFS) and <name>.json (every decision, every check's numbers per part).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "renders" / "homeostat"
SEED = 17
LIKED = {"drone": "a00716", "pad": "a00724", "texture": "a00557", "accents": "a00715"}   # Ben's save, 5 Dec 23:44
RANGE_SEEDS = (17, 3, 5)
PAD_DB, PAD_OCT = 2.0, 1.0 / 6.0        # the ranges: the 5th-95th percentile, widened by this much


def run(four: dict, seconds: float, homeostat=None, seed: int = SEED, disturb: dict | None = None, every=None,
        world: dict | None = None):
    """Render block by block (as live); every bar (4 s) the homeostat is handed the last of the mix and
    of each part, as the main thread would. every(t, parts): called each bar too (the ranges' own
    listening). Returns (audio, sr, group, engine)."""
    from sonic_bin.config import load
    from sonic_bin.engine.audio import Engine
    from sonic_bin.engine.depth import Depth
    from sonic_bin.evo.audition import four_instance
    from sonic_bin.evo.view import find_genome
    from sonic_bin.nodes.group import SLOTS
    from sonic_bin.nodes.homeostat import RING_S, PartRing
    from sonic_bin.nodes.steward import WINDOW_S
    cfg = load()
    sr = cfg["audio"]["samplerate"]
    gm = {gid: find_genome(gid) for gid in four.values()}
    inst = four_instance(four, "ambient", seed, cfg, settings=world, genomes=gm)   # world: settings laid over the ambient world
    eng = Engine(sr=sr, max_block=4096, safety=cfg["safety"], event_log_max=None)
    eng.set_depth(Depth(sr, eng.max_block, cfg.get("depth", {}), seed=seed, events=eng.events))
    eng.parts_tap = ring = PartRing(sr)
    eng.commands.push("play", inst)
    total = int(seconds * sr)
    out = np.zeros((total, 2), np.float32)
    bar = 4 * sr
    nxt = bar
    i = 0
    win = int(WINDOW_S * sr)
    d = disturb or {}
    d0, d1 = int(d.get("at", 0) * sr), int((d.get("at", 0) + 4.0) * sr)
    while i < total:
        n = min(512, total - i)
        if d and i >= d0:                           # the push: its layers' own gain, ramped over 4 s
            g = 10.0 ** (d["db"] * min(1.0, (i - d0) / max(1, d1 - d0)) / 20.0)
            for name in SLOTS[d["part"]]:
                inst.layer(name).gain = g
        out[i:i + n] = eng.render(n)
        eng.events.drain()
        i += n
        if i >= nxt:
            nxt += bar
            parts = ring.last(min(RING_S, i / sr), sr)
            if homeostat is not None:
                homeostat.check(i / sr, out[max(0, i - win):i], sr, inst.ctx.state.group, parts)
            if every is not None:
                every(i / sr, parts)
    return out, sr, inst.ctx.state.group, eng


def ranges(seconds: float = 300.0) -> dict:
    """Each part's loudness and brightness on Ben's saved four, window by window, and the ranges from them."""
    from sonic_bin.nodes.homeostat import ROLES, WINDOW_S, part_measures
    rows = {r: [] for r in ROLES}
    for seed in RANGE_SEEDS:
        sr_box = {}

        def every(t, parts, sr_box=sr_box):
            if t < 60.0 or parts is None:           # after the opening build
                return
            for j, r in enumerate(ROLES):
                n = int(WINDOW_S[r] * sr_box["sr"])
                if len(parts) >= n and t >= 40.0 + WINDOW_S[r]:
                    rows[r].append(part_measures(parts[-n:, j], sr_box["sr"]))
        from sonic_bin.config import load
        sr_box["sr"] = load()["audio"]["samplerate"]
        run(LIKED, seconds, seed=seed, every=every)
        print(f"  seed {seed}: {len(rows['drone'])} windows so far", flush=True)
    res = {"four": LIKED, "seeds": list(RANGE_SEEDS), "seconds": seconds, "parts": {}, "ranges": {}}
    for r in ROLES:
        ld = np.array([m["loud_db"] for m in rows[r] if m["loud_db"] is not None])
        br = np.array([m["bright_hz"] for m in rows[r] if m["bright_hz"] is not None])
        pc = lambda a: {p: round(float(np.percentile(a, p)), 1) for p in (0, 5, 50, 95, 100)} if len(a) else {}  # noqa: E731
        res["parts"][r] = {"windows": len(rows[r]), "silent": len(rows[r]) - len(ld), "loud_db": pc(ld), "bright_hz": pc(br)}
        if len(ld):
            res["ranges"][r] = {
                "loud_db": (round(float(np.percentile(ld, 5)) - PAD_DB, 1), round(float(np.percentile(ld, 95)) + PAD_DB, 1)),
                "bright_hz": (round(float(np.percentile(br, 5)) * 2 ** -PAD_OCT), round(float(np.percentile(br, 95)) * 2 ** PAD_OCT))}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ranges.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    return res


def main():
    from sonic_bin.nodes.homeostat import Homeostat
    from sonic_bin.tools.safe_render import write
    from sonic_bin.tools.steward_run import pool
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["ranges", "disturb"])
    ap.add_argument("--seconds", type=float, default=480.0)
    ap.add_argument("--mode", default="act", choices=["off", "shadow", "act"])
    ap.add_argument("--part", default="pad")
    ap.add_argument("--db", type=float, default=9.0)
    ap.add_argument("--at", type=float, default=120.0)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--hseed", type=int, default=None, help="the homeostat's own draws (the music stays the seed's)")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    from sonic_bin.tools.disk import room
    room("homeostat_run")
    if a.what == "ranges":
        ranges(min(a.seconds, 300.0))
        return
    h = Homeostat(pool(), mode=a.mode if a.mode != "off" else "shadow", seed=a.seed if a.hseed is None else a.hseed)
    x, sr, g, eng = run(LIKED, a.seconds, h, seed=a.seed, disturb={"part": a.part, "db": a.db, "at": a.at})
    OUT.mkdir(parents=True, exist_ok=True)
    name = f"disturb_{a.part}{a.db:+.0f}_{a.mode}{('_' + a.tag) if a.tag else ''}"
    from scipy.io import wavfile
    wavfile.write(str(OUT / f"{name}.wav"), sr, x)
    write(OUT / f"{name}_listen.wav", x, sr, lufs=-20.0)
    info = {"four": LIKED, "seed": a.seed, "hseed": a.hseed, "seconds": a.seconds, "mode": a.mode,
            "disturb": {"part": a.part, "db": a.db, "at": a.at}, "ranges": h.ranges,
            "decisions": h.log, "checks": h.history, "wires": g.wires,
            "swaps": [(round(w.at / sr, 1), w.role, w.old, w.new, w.why) for w in g.swaps],
            "finite": bool(np.isfinite(x).all()),
            "peak_db": round(float(20 * np.log10(max(1e-9, np.abs(x).max()))), 2)}
    (OUT / f"{name}.json").write_text(json.dumps(info, indent=1, default=str))
    for d in h.log:
        print(f"  {d['t']:7.1f} s  {d['what']:11s} {d['role'] or '':8s} {d['why']}", flush=True)
    print(f"  wires at the end: {g.wires}   swaps: {info['swaps']}")
    print(f"  wrote {OUT / name}.*")


if __name__ == "__main__":
    main()
