"""Runs the steward (nodes/steward.py) offline on an isolated lineup: the four, the harmony and the
weather fixed by the seed, the room as live, no breeder, no votes, no TouchDesigner. The population is
only read (its organisms are the steward's candidates); nothing is written to evo/ or sent anywhere.

    python -m sonic_bin.tools.steward_run calibrate              # the healthy range from the original world
    python -m sonic_bin.tools.steward_run shadow [--seconds 600] # decide and log, act on nothing
    python -m sonic_bin.tools.steward_run act    [--seconds 600] # the same start, the steward acting

Writes renders/day-2026-12-07/steward/<mode>.wav (raw), <mode>_listen.wav (at -20 LUFS) and
<mode>.json (every decision with its time, and every check's numbers).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "renders" / "day-2026-12-07" / "steward"
SEED = 17
LINEUPS = {
    "A": {"drone": "a00716", "pad": "a00724", "texture": "a00557", "accents": "a00715"},   # Ben's save, 5 Dec
    "B": {"drone": "a02020", "pad": "a02043", "texture": "a01089", "accents": "a02041"},   # his last reaction, 7 Dec
    "C": {"drone": "nebula", "pad": "lumen", "texture": "moss", "accents": "frost"},       # config.toml's donors
    # D: Ben's save with a high drone (a02817: its pedal at 117 Hz, the fifth at 175): low-mid build-up on purpose
    "D": {"drone": "a02817", "pad": "a00724", "texture": "a00557", "accents": "a00715"},
    # E: Ben's save with a louder, denser texture and no recording under it (a01450: clouds around 290 Hz)
    "E": {"drone": "a00716", "pad": "a00724", "texture": "a01450", "accents": "a00715"},
}


def pool(per_role: int = 40, seed: int = 3) -> dict:
    """part -> {id: genome}: organisms from the local copy of the population (read only), a fixed sample."""
    from sonic_bin.evo.genome import GenomeError, load, validate
    d = ROOT / "evo" / "styles" / "ambient" / "genomes"
    gs = {}
    for p in sorted(d.glob("*.toml")):
        try:
            g = validate(load(p))[0]
        except (GenomeError, OSError, ValueError):
            continue
        gs[g["id"]] = g
    ids = sorted(gs)
    rng = np.random.default_rng(seed)
    out = {}
    for r in ("drone", "pad", "texture", "accents"):
        pick = rng.choice(len(ids), size=min(per_role, len(ids)), replace=False)
        out[r] = {ids[i]: gs[ids[i]] for i in sorted(pick)}
    return out


def run(four: dict, seconds: float, steward=None, seed: int = SEED, world: dict | None = None):
    """Render block by block (as live), handing the steward the last WINDOW_S every bar (4 s) between
    blocks, as the main thread would. Returns (audio, sr, group, engine)."""
    from sonic_bin.config import load
    from sonic_bin.engine.audio import Engine
    from sonic_bin.engine.depth import Depth
    from sonic_bin.engine.piece import PieceInstance
    from sonic_bin.evo.audition import live_settings
    from sonic_bin.evo.view import find_genome
    from sonic_bin.nodes.group import ROLES, build_group
    from sonic_bin.nodes.steward import WINDOW_S
    cfg = load()
    sr = cfg["audio"]["samplerate"]
    live = live_settings(cfg)
    styles = {k: dict(v) for k, v in (live["styles"] or {}).items()}
    styles["ambient"] = {**styles.get("ambient", {}), **(world or {})}
    gm = {}
    for gid in four.values():
        gm[gid] = find_genome(gid)
    m = build_group(dict(four), style="ambient", seed=seed, gains_db=live["gains_db"], styles=styles,
                    candidates={r: [] for r in ROLES}, rate=0.0, genomes=gm)
    eng = Engine(sr=sr, max_block=4096, safety=cfg["safety"], event_log_max=None)
    eng.set_depth(Depth(sr, eng.max_block, cfg.get("depth", {}), seed=seed, events=eng.events))
    inst = PieceInstance(m, seed, sr, cfg["safety"])
    eng.commands.push("play", inst)
    total = int(seconds * sr)
    out = np.zeros((total, 2), np.float32)
    bar = 4 * sr
    nxt = bar
    i = 0
    win = int(WINDOW_S * sr)
    while i < total:
        n = min(512, total - i)
        out[i:i + n] = eng.render(n)
        eng.events.drain()
        i += n
        if steward is not None and i >= nxt:
            nxt += bar
            g = inst.ctx.state.group
            steward.check(i / sr, out[max(0, i - win):i], sr, g)
    return out, sr, inst.ctx.state.group, eng


def calibrate(seconds: float = 300.0) -> dict:
    from sonic_bin.nodes.steward import WINDOW_S, measures
    rows = []
    for name, four in LINEUPS.items():
        x, sr, g, _ = run(four, seconds)
        w = int(WINDOW_S * sr)
        for e in range(int(40 * sr), len(x) + 1, 4 * sr):        # after the opening build
            M = measures(x[e - w:e], sr)
            if M["lowmid_db"] is not None and M["level_db"] > -50:
                rows.append((name, e / sr, M))
        print(f"  {name}: {sum(1 for r in rows if r[0] == name)} windows", flush=True)
    lm = np.array([r[2]["lowmid_db"] for r in rows])
    mv = np.array([r[2]["movement"] for r in rows])
    res = {"windows": len(rows), "lowmid_db": {p: round(float(np.percentile(lm, p)), 2) for p in (5, 50, 95)},
           "movement": {p: round(float(np.percentile(mv, p)), 3) for p in (5, 50, 95)},
           "per_lineup": {n: {"lowmid_median": round(float(np.median([r[2]["lowmid_db"] for r in rows if r[0] == n])), 2),
                              "movement_median": round(float(np.median([r[2]["movement"] for r in rows if r[0] == n])), 3)}
                          for n in LINEUPS}}
    res["healthy"] = {"lowmid_max_db": round(res["lowmid_db"][95] + 1.0, 1), "movement_min": round(res["movement"][5] * 0.8, 3)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "calibration.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    return res


def main():
    from sonic_bin.nodes.steward import Steward
    from sonic_bin.tools.safe_render import write
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["calibrate", "shadow", "act"])
    ap.add_argument("--seconds", type=float, default=600.0)
    ap.add_argument("--lineup", default="B")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    if a.mode == "calibrate":
        calibrate(min(a.seconds, 300.0))
        return
    st = Steward(pool(), mode=a.mode, seed=SEED)
    x, sr, g, eng = run(LINEUPS[a.lineup], a.seconds, st)
    OUT.mkdir(parents=True, exist_ok=True)
    name = f"{a.mode}_{a.lineup}{('_' + a.tag) if a.tag else ''}"
    from scipy.io import wavfile
    wavfile.write(str(OUT / f"{name}.wav"), sr, x)
    write(OUT / f"{name}_listen.wav", x, sr, lufs=-20.0)
    swaps = [(round(w.at / sr, 1), w.role, w.old, w.new, w.why) for w in g.swaps]
    info = {"lineup": LINEUPS[a.lineup], "seed": SEED, "seconds": a.seconds, "mode": a.mode,
            "votes": 0, "touchdesigner": eng.picture, "decisions": st.log, "swaps": swaps,
            "checks": st.history, "finite": bool(np.isfinite(x).all()),
            "peak_db": round(float(20 * np.log10(max(1e-9, np.abs(x).max()))), 2)}
    (OUT / f"{name}.json").write_text(json.dumps(info, indent=1, default=str))
    for d in st.log:
        print(f"  {d['t']:7.1f} s  {d['what']:8s} {d['role'] or '':8s} {d['why']}", flush=True)
    print(f"  swaps heard: {swaps}")
    print(f"  wrote {OUT / name}.*")


if __name__ == "__main__":
    main()
