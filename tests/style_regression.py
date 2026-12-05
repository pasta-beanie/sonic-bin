"""The fixed render behind the style regression test (tests/test_style_regression.py).

Each style plays the tracked founders for 24 s, seed 3, chords allowed to move every 8 s, with
the room and echo around it (the live session's depth, at its defaults), through the same engine.
`python -m tests.style_regression write` records them to tests/data/ (first from the code before the
style refactor, 5 Dec; again when evolve mode retired, 5 Dec: the old bed no longer leaks into the
reverb in the first 0.1 s, a tail of at most -50 dBFS gone after 4 s, and identical from 12 s on);
the test renders again and compares.

Only every STRIDE-th sample is stored (a ~200 KB fingerprint instead of a 9 MB file): a change
anywhere in the sound shows in it. The events (what TouchDesigner is sent) are stored whole."""
import json
import sys
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent / "data"
STYLES = ("chip", "idm", "ambient_v0")       # ambient_v0: the old ambient block, before phase 2
SECONDS, SEED, SR, STRIDE = 24.0, 3, 48000, 50
FOUNDERS = {"pulse": "chip", "bass": "chip", "harmony": "breath", "melody": "automaton", "texture": "lattice"}


def render_style(style: str):
    """(audio fingerprint (n, 2) float32, events as JSON text). ambient_v0 is recorded under the
    name it had then ("ambient"), so its events read the same."""
    from sonic_bin.config import defaults
    from sonic_bin.engine.piece import PieceInstance
    from sonic_bin.nodes.group import ROLES, build_group
    from sonic_bin.tools.offline import render
    cfg = defaults()
    m = build_group(FOUNDERS, style=style, chord_s=8.0, seed=SEED, candidates={r: [] for r in ROLES})
    inst = PieceInstance(m, SEED, SR, cfg["safety"])
    r = render(inst, SECONDS, seed=SEED, sr=SR, capture_pre=False, cfg=cfg, depth=True)
    old = {"ambient_v0": "ambient"}.get(style, style)
    ev = json.dumps([[old if str(x) == style else str(x) for x in e] for e in r.events])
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
