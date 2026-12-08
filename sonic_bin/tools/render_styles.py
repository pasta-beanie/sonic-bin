"""Render a style at a few seeds, safely, and time it (first used overnight 5 Dec, phase 2).

    python -m sonic_bin.tools.render_styles ambient 1 2 3 [--seconds 120] [--tag iter1] [--lufs -16.5]   -> renders/styles/

Each render: the four nodes with config.toml's [nodes] donors (the same organisms for every style and
seed, so only the style differs), auditioned in the world (evo/audition.hear_four: no newcomers, nothing
bred or written, the room and echo as live), then sonic_bin/tools/safe_render (25 Hz high-pass, DC out, a loudness target,
true-peak limiter at -1 dBTP) and its check; a render that fails the check is not saved. Prints the safety
numbers, the limiter's work (most and mean gain reduction, share of the time it works) and
how long the engine took per 512-sample block, as a share of the block's own duration.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "renders" / "styles"
OUT.mkdir(parents=True, exist_ok=True)


def render(style: str, seed: int, seconds: float):
    """(audio, sr, the engine's time as a share of real time): config.toml's donors, auditioned in the world."""
    from sonic_bin.config import load
    from sonic_bin.evo.audition import hear_four
    cfg = load()
    t = time.perf_counter()
    h = hear_four(dict(cfg["nodes"]["donors"]), seconds, style, seed, cfg)
    return h.audio, h.sr, (time.perf_counter() - t) / seconds


def main():
    from sonic_bin.tools.safe_render import write
    ap = argparse.ArgumentParser()
    ap.add_argument("style")
    ap.add_argument("seeds", nargs="+", type=int)
    ap.add_argument("--seconds", type=float, default=120.0)
    ap.add_argument("--tag", default="")
    ap.add_argument("--lufs", type=float, default=None,
                    help="loudness target (default: the world's own, styles/<world>.py loudness)")
    a = ap.parse_args()
    from sonic_bin.tools.disk import room
    room("render_styles")
    if a.lufs is None:
        from sonic_bin.evo.audition import loudness
        a.lufs = loudness(a.style)
    for s in a.seeds:
        x, sr, load = render(a.style, s, a.seconds)
        name = f"{a.style}_{a.tag}_seed{s}.wav" if a.tag else f"{a.style}_seed{s}.wav"
        c = write(OUT / name, x, sr, lufs=a.lufs)
        lim = c["limiter"]
        print(f"{name}: {c['lufs']} LUFS, peak {c['peak_db']} dBFS, true peak {c['true_peak_db']} dBTP, dc {c['dc']:.1e}, "
              f"<25 Hz {c['sub_share']:.2%}, >10 kHz {c['air_share']:.2%}; limiter max {lim['gr_max_db']} dB, "
              f"mean {lim['gr_mean_db']} dB, working {lim['engaged']:.1%} of the time; engine {load:.0%} of real time",
              flush=True)


if __name__ == "__main__":
    main()
