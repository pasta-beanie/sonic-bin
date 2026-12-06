"""The fixed render behind the world regression test (tests/test_style_regression.py).

The ambient world plays four founders for 24 s, seed 3, with the room and echo around it, through
the same engine. `python -m tests.style_regression write` records them to tests/data/ (first 5 Dec,
when the ambient instrument replaced chip; chip's fingerprints are at git tag before-retire-chip);
the test renders again and compares.

Only every STRIDE-th sample is stored (a small fingerprint instead of a 9 MB file): a change anywhere
in the sound shows in it. The events (what TouchDesigner is sent) are stored whole."""
import json
import sys
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent / "data"
STYLES = ("ambient",)              # one world since 6 Dec evening (the others: git tag before-merge-worlds)
SECONDS, SEED, SR, STRIDE = 24.0, 3, 48000, 50
FOUNDERS = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}


def render_style(style: str):
    """(audio fingerprint (n, 2) float32, events as JSON text)."""
    from sonic_bin.config import defaults
    from sonic_bin.engine.piece import PieceInstance
    from sonic_bin.nodes.group import ROLES, build_group
    from sonic_bin.tools.offline import render
    cfg = defaults()
    m = build_group(FOUNDERS, style=style, seed=SEED, candidates={r: [] for r in ROLES},
                    styles={style: {"chord_s": [8.0, 8.0]}})
    inst = PieceInstance(m, SEED, SR, cfg["safety"])
    r = render(inst, SECONDS, seed=SEED, sr=SR, capture_pre=False, cfg=cfg, depth=True)
    ev = json.dumps([[x if isinstance(x, (int, float)) else str(x) for x in e] for e in r.events])
    return np.asarray(r.audio[::STRIDE], np.float32), ev


def main(argv):
    if argv[:1] != ["write"]:
        print(__doc__)
        return 1
    DATA.mkdir(exist_ok=True)
    for s in STYLES:
        a, ev = render_style(s)
        np.savez_compressed(DATA / f"style_{s}.npz", audio=a, events=np.array(ev))
        print(s, a.shape, f"peak {np.abs(a).max():.3f}", len(json.loads(ev)), "events")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
