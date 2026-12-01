"""The reference set: checking the critic against listening.

A fitness rule is a compositional opinion. Before a change to it counts as progress, it
must agree better with listening judgments on a fixed set of clips that span the
aesthetics sonic-bin can legitimately make (sparse clicks, sustained tones, dense noise,
clear pulse, slow transformation), with likes and dislikes in several of them.

  python -m sonic_bin.evo.reference listen     Ears sessions of every clip (judge these first, blind to scores)
  python -m sonic_bin.evo.reference score      critic scores, agreement with the labels, per aesthetic
  python -m sonic_bin.evo.reference wav        45 s WAV of every clip in media/reference/, to judge by ear

Labels live in evo/reference/labels.toml (+1 like, -1 dislike, 0 valid but neither), each with
who judged it and why. A label by the user outranks one by Claude. Reference organisms
are frozen copies in evo/reference/genomes/, so the set never changes under the critic.
Every score report names the scoring version (fitness.SCORING_VERSION).
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

import numpy as np

from ..config import ROOT

REF = ROOT / "evo" / "reference"
SECONDS = 90.0
SR = 48000

# name, kind, id, aesthetic
CLIPS = [
    ("primes", "piece", "primes", "sparse clicks"),
    ("binary_text", "piece", "binary_text", "sparse clicks"),
    ("g00122", "genome", "g00122", "sparse clicks"),
    ("g00216", "genome", "g00216", "sparse clicks"),
    ("beating", "piece", "beating", "sustained tones"),
    ("g00095", "genome", "g00095", "sustained tones"),
    ("g00229", "genome", "g00229", "sustained tones"),
    ("g00209", "genome", "g00209", "sustained tones"),
    ("g00225", "genome", "g00225", "dense noise"),
    ("g00217", "genome", "g00217", "dense noise"),
    ("rule30", "piece", "rule30", "clear pulse"),
    ("g00205", "genome", "g00205", "clear pulse"),
    ("longform", "piece", "longform", "slow transformation"),
    ("homeostat", "piece", "homeostat", "slow transformation"),
]


def instance(kind: str, ident: str):
    from ..config import defaults
    from ..engine.piece import PieceInstance
    from . import genome as G
    from .organism import build_module
    safety = defaults()["safety"]
    if kind == "piece":
        return PieceInstance(ident, None, SR, safety)
    return PieceInstance(build_module(G.validate(G.load(REF / "genomes" / f"{ident}.toml"))[0]), None, SR, safety)


def capture(kind, ident, seconds=SECONDS):
    from ..ears.capture import from_offline
    return from_offline(instance(kind, ident), seconds)


def labels() -> dict:
    p = REF / "labels.toml"
    if not p.exists():
        return {}
    out = {}
    for name, d in tomllib.loads(p.read_text()).items():
        out[name] = d.get("user", d.get("claude"))        # the user's judgment outranks Claude's
    return out


def score(seconds=SECONDS) -> dict:
    """Critic opinion (the sound score) for every clip, plus agreement with the labels."""
    from ..ears.features import analyse
    from .fitness import SCORING_VERSION, sound_score
    rows = []
    for name, kind, ident, aesth in CLIPS:
        cap = capture(kind, ident, seconds)
        s, info = sound_score(analyse(cap.audio, cap.sr, cap.events))
        rows.append({"name": name, "aesthetic": aesth, "sound": round(s, 3), **info})
    lab = labels()
    liked = [r["sound"] for r in rows if lab.get(r["name"], {}).get("label", 0) > 0]
    disliked = [r["sound"] for r in rows if lab.get(r["name"], {}).get("label", 0) < 0]
    pairs = [(a, b) for a in liked for b in disliked]
    agree = (sum(1.0 if a > b else 0.5 if a == b else 0.0 for a, b in pairs) / len(pairs)) if pairs else None
    by_aesth = {}
    for r in rows:
        lb = lab.get(r["name"], {}).get("label", 0)
        if lb >= 0:                                       # how the critic treats acceptable music of each kind
            by_aesth.setdefault(r["aesthetic"], []).append(r["sound"])
    return {"version": SCORING_VERSION, "rows": rows, "agreement": agree, "pairs": len(pairs),
            "acceptable_by_aesthetic": {k: round(float(np.mean(v)), 3) for k, v in by_aesth.items()}}


def report(res: dict) -> str:
    lab = labels()
    lines = [f"# Reference check, scoring version {res['version']}", ""]
    if res["agreement"] is not None:
        lines.append(f"**Agreement**: liked clips score above disliked ones in {res['agreement']:.0%} "
                     f"of {res['pairs']} pairs (50 % = chance).")
    lines.append("**Acceptable music, mean sound score by aesthetic** (a low one = the critic is biased "
                 "against that kind): " + ", ".join(f"{k} {v:.2f}" for k, v in res["acceptable_by_aesthetic"].items()))
    lines += ["", "| clip | aesthetic | label | sound | details |", "|---|---|---|---|---|"]
    for r in sorted(res["rows"], key=lambda r: -r["sound"]):
        lb = lab.get(r["name"], {})
        det = ", ".join(f"{k} {v}" for k, v in r.items() if k not in ("name", "aesthetic", "sound"))
        lines.append(f"| {r['name']} | {r['aesthetic']} | {lb.get('label', '?'):+} | {r['sound']:.2f} | {det} |"
                     if isinstance(lb.get("label"), int) else
                     f"| {r['name']} | {r['aesthetic']} | ? | {r['sound']:.2f} | {det} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "score"
    if cmd == "listen":
        from ..ears import session
        for name, kind, ident, aesth in CLIPS:
            out = session.save(capture(kind, ident), f"ref_{name}")
            print(f"{name:12} {aesth:20} -> {out}")
        return 0
    if cmd == "wav":
        from scipy.io import wavfile
        d = ROOT / "media" / "reference"
        d.mkdir(parents=True, exist_ok=True)
        for name, kind, ident, aesth in CLIPS:
            cap = capture(kind, ident, 45.0)
            wavfile.write(str(d / f"{name}.wav"), cap.sr, (np.clip(cap.audio, -1, 1) * 32767).astype(np.int16))
            print(d / f"{name}.wav")
        return 0
    res = score()
    text = report(res)
    (REF / "reports").mkdir(exist_ok=True)
    (REF / "reports" / f"{res['version']}.md").write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
