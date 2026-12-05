"""Render a style at a few seeds, safely, and time it (first used overnight 5 Dec, phase 2).

    python -m sonic_bin.tools.render_styles ambient 1 2 3 [--seconds 120] [--tag iter1] [--lufs -16.5]   -> renders/styles/

Each render: the four nodes with config.toml's [nodes] donors (the same organisms for every style and
seed, so only the style differs), no newcomers (nothing is bred or written: the Pi is the only writer),
the room and echo as live, then sonic_bin/tools/safe_render (25 Hz high-pass, DC out, a loudness target,
true-peak limiter at -1 dBTP) and its check; a render that fails the check is not saved. Prints the safety
numbers, the limiter's work (most and mean gain reduction, share of the time it works) and
how long the engine took per 512-sample block, as a share of the block's own duration.
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "renders" / "styles"
OUT.mkdir(parents=True, exist_ok=True)


def render(style: str, seed: int, seconds: float):
    from sonic_bin.config import load
    from sonic_bin.engine.piece import PieceInstance
    from sonic_bin.nodes.group import ROLES, build_group
    from sonic_bin.tools.offline import render as offline
    cfg = load()
    c = cfg.get("nodes", {})
    m = build_group(dict(c["donors"]), style=style, seed=seed, gains_db=c.get("gains_db"), styles=c.get("styles"),
                    candidates={r: [] for r in ROLES}, rate=0.0)
    inst = PieceInstance(m, seed, cfg["audio"]["samplerate"], cfg["safety"])
    t = time.perf_counter()
    r = offline(inst, seconds, seed=seed, sr=cfg["audio"]["samplerate"], capture_pre=False, cfg=cfg, depth=True)
    took = time.perf_counter() - t
    return np.asarray(r.audio, np.float64), cfg["audio"]["samplerate"], took / seconds


def target_lufs(style: str) -> float | None:
    """The world's loudness target: its references' median over the profile's windows
    (profiles/<world>.json "loudness"; ambient: -18.8 LUFS, Ben's pick, goal loop iter16), or None
    (safe_render's -15) for a world with no measured references."""
    import json
    from sonic_bin.tools.style_profile import PROFILES
    try:
        return float(json.loads((PROFILES / f"{style}.json").read_text())["loudness"]["median"])
    except (OSError, KeyError, ValueError, TypeError):
        return None


def main():
    from sonic_bin.tools.safe_render import write
    ap = argparse.ArgumentParser()
    ap.add_argument("style")
    ap.add_argument("seeds", nargs="+", type=int)
    ap.add_argument("--seconds", type=float, default=120.0)
    ap.add_argument("--tag", default="")
    ap.add_argument("--lufs", type=float, default=None,
                    help="loudness target (default: the world's references, else safe_render's -15)")
    a = ap.parse_args()
    if a.lufs is None:
        a.lufs = target_lufs(a.style)
    for s in a.seeds:
        x, sr, load = render(a.style, s, a.seconds)
        name = f"{a.style}_{a.tag}_seed{s}.wav" if a.tag else f"{a.style}_seed{s}.wav"
        c = write(OUT / name, x, sr, **({"lufs": a.lufs} if a.lufs is not None else {}))
        lim = c["limiter"]
        print(f"{name}: {c['lufs']} LUFS, peak {c['peak_db']} dBFS, true peak {c['true_peak_db']} dBTP, dc {c['dc']:.1e}, "
              f"<25 Hz {c['sub_share']:.2%}, >10 kHz {c['air_share']:.2%}; limiter max {lim['gr_max_db']} dB, "
              f"mean {lim['gr_mean_db']} dB, working {lim['engaged']:.1%} of the time; engine {load:.0%} of real time",
              flush=True)


if __name__ == "__main__":
    main()
