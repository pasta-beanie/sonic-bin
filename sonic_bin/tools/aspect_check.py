"""Do Ears' aspects agree with listening? Offline only: nothing here changes fitness or the Pi.

    python -m sonic_bin.tools.aspect_check votes ambient      your votes on the ambient population (the default)
    python -m sonic_bin.tools.aspect_check votes chip         your votes on the old chip nursery (kept)
    python -m sonic_bin.tools.aspect_check reference          the 14 reference clips (evo/reference)

`votes` renders every organism you voted on (your first vote on it), alone, for 60 s in its room
(depth, as the s4 pre-listen), and works out its aspects (cached in renders/aspect-check/). Old
chip genomes are no longer playable: their votes are skipped.
It reports, per aspect, how often a liked organism scores above a disliked one (50 % = chance),
and whether adding the beat to the taste model predicts your votes better (leave-one-out).
`reference` gives each aspect's agreement with the reference labels and its mean per aesthetic,
so an aspect that would push a whole kind of music out shows up.
"""
from __future__ import annotations

import json
import os
import sys
import tomllib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from ..config import ROOT

OUT = ROOT / "renders" / "aspect-check"
SECONDS = 60.0
ROOTS = {"ambient": ROOT / "evo" / "styles" / "ambient", "evo": ROOT / "evo", "chip": ROOT / "evo" / "styles" / "chip"}
DIRS = ("genomes", "bookmarks", "archive", "founders", "fossils")


def first_votes(root: Path) -> dict:
    """{gid: +1 / -1}: your first vote on each organism (later ones mean 'heard it enough')."""
    L = json.loads((root / "lineage.json").read_text())
    out = {}
    for gid, l in L.items():
        for f in l.get("fitness", []):
            if f.get("kind") == "vote" and f.get("value") and f.get("by", "user") == "user":
                out.setdefault(gid, 1 if f["value"] > 0 else -1)
    return out


def genome_path(root: Path, gid: str) -> Path | None:
    for d in DIRS:
        p = root / d / f"{gid}.toml"
        if p.exists():
            return p
    return None


def _one(args) -> dict:
    """Aspects of one organism, rendered alone (run in a worker process)."""
    path, seconds = args
    os.nice(10)
    from ..config import defaults
    from ..ears.aspects import aspects, note_starts
    from ..ears.capture import from_offline
    from ..ears.features import analyse
    from ..engine.piece import PieceInstance
    from ..evo import genome as G
    from ..evo.organism import build_module
    try:
        g = G.validate(G.load(Path(path)))[0]
    except G.GenomeError as ex:
        return {"_skipped": str(ex)}
    cap = from_offline(PieceInstance(build_module(g), None, 48000, defaults()["safety"]), seconds, depth=True)
    F = analyse(cap.audio, cap.sr, cap.events)
    A = aspects(F, seconds, cap.events, cap.audio, cap.sr)
    A["_onsets"] = [round(o["t"], 4) for o in F["onsets"]]      # so the beat can be re-judged without a render
    A["_notes"] = [round(t, 4) for t in note_starts(cap.events)]
    return A


def agreement(scores: list, labels: list) -> float | None:
    """Share of (liked, disliked) pairs where the liked one scores higher (ties count half)."""
    li = [s for s, l in zip(scores, labels) if l > 0 and s is not None]
    di = [s for s, l in zip(scores, labels) if l < 0 and s is not None]
    if not li or not di:
        return None
    return float(np.mean([1.0 if a > b else 0.5 if a == b else 0.0 for a in li for b in di]))


def votes(which: str = "ambient", workers: int = 2) -> str:
    from ..ears.aspects import ORDER, WORDS
    root = ROOTS[which]
    cache_p = OUT / f"votes_{which}.json"
    OUT.mkdir(parents=True, exist_ok=True)
    cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
    V = first_votes(root)
    todo = [(g, genome_path(root, g)) for g in V if g not in cache]
    todo = [(g, p) for g, p in todo if p is not None]
    print(f"{which}: {len(V)} voted, {len(cache)} cached, rendering {len(todo)}", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        for (g, _), A in zip(todo, ex.map(_one, [(str(p), SECONDS) for _, p in todo])):
            if "_skipped" in A:
                continue
            cache[g] = A
            cache_p.write_text(json.dumps(cache, indent=1))
            print(f"  {g} {'like' if V[g] > 0 else 'dislike'}  " + "  ".join(
                f"{k} {'-' if A[k]['score'] is None else A[k]['score']:}" for k in ORDER if k in A), flush=True)
    from ..ears.aspects import beat_strength, heard_notes
    for A in cache.values():                       # the beat as it is defined now
        t = heard_notes([{"kind": "onset", "t": x} for x in A["_notes"]], A["_onsets"]) if len(A["_notes"]) >= 8 else A["_onsets"]
        b, per = beat_strength(t, SECONDS)
        A["beat"] = {"score": round(b, 3), "why": f"grid step {per}"}
    ids = [g for g in V if g in cache]
    lab = [V[g] for g in ids]
    lines = [f"# Aspects against your votes ({which}: {sum(l > 0 for l in lab)} likes, "
             f"{sum(l < 0 for l in lab)} dislikes, each organism rendered alone for {SECONDS:g} s)", "",
             "| aspect | liked score above disliked | mean liked | mean disliked |", "|---|---|---|---|"]
    for k in ORDER:
        s = [cache[g].get(k, {}).get("score") for g in ids]
        ag = agreement(s, lab)
        ml = [x for x, l in zip(s, lab) if l > 0 and x is not None]
        md = [x for x, l in zip(s, lab) if l < 0 and x is not None]
        lines.append(f"| {WORDS[k]} | {'n/a' if ag is None else f'{ag:.0%}'} | "
                     f"{np.mean(ml) if ml else float('nan'):.2f} | {np.mean(md) if md else float('nan'):.2f} |")
    lines += ["", taste_with_beat(which, root, cache)]
    text = "\n".join(lines) + "\n"
    (OUT / f"votes_{which}.md").write_text(text)
    return text


def taste_with_beat(which: str, root: Path, cache: dict) -> str:
    """Does the taste model predict your votes better with the beat as one more feature?"""
    from ..evo import taste
    from ..evo.population import Population
    pop = Population(root)
    X, y, sw, ids = taste.votes(pop)
    keep = [i for i, g in enumerate(ids) if sw[i] == 1.0 and g in cache]
    if len(keep) < 12:
        return f"Taste model: too few of your votes have both features ({len(keep)})."
    X0 = [X[i] for i in keep]
    yy = [y[i] for i in keep]
    X1 = [X[i] + [cache[ids[i]]["beat"]["score"]] for i in keep]
    a0, a1 = taste.leave_one_out(X0, yy), taste.leave_one_out(X1, yy)
    return (f"Taste model on these {len(keep)} votes (leave-one-out, 50 % = chance): "
            f"{a0:.0%} predicted correctly as it is, {a1:.0%} with the beat added.")


def reference() -> str:
    """Each aspect against the reference labels (evo/reference, the same clips as the s4 check)."""
    from ..ears.aspects import ORDER, WORDS, aspects
    from ..ears.features import analyse
    from ..evo import reference as R
    lab = R.labels()
    rows = []
    for name, kind, *_ in R.CLIPS:
        x = R.clip(name, SECONDS)
        A = aspects(analyse(x, R.SR, None), len(x) / R.SR)
        rows.append((name, kind, (lab.get(name) or {}).get("label", 0), A))
        print(f"  {name:14s} " + "  ".join(f"{k} {A[k]['score']}" for k in ORDER if k in A), flush=True)
    keys = [k for k in ORDER if any(k in r[3] for r in rows)]
    lines = [f"# Aspects against the reference labels ({SECONDS:g} s each)", "",
             "| aspect | liked above disliked | mean liked | mean disliked |", "|---|---|---|---|"]
    for k in keys:
        s = [r[3].get(k, {}).get("score") for r in rows]
        lb = [r[2] for r in rows]
        ag = agreement(s, lb)
        ml = [x for x, l in zip(s, lb) if l > 0 and x is not None]
        md = [x for x, l in zip(s, lb) if l < 0 and x is not None]
        lines.append(f"| {WORDS[k]} | {'n/a' if ag is None else f'{ag:.0%}'} | "
                     f"{np.mean(ml) if ml else float('nan'):.2f} | {np.mean(md) if md else float('nan'):.2f} |")
    lines += ["", "(beat counts against: a high beat on a disliked clip is the critic agreeing.)", "",
              "| clip | label | " + " | ".join(WORDS[k] for k in keys) + " |", "|---|---|" + "---|" * len(keys)]
    for name, kind, lb, A in rows:
        lines.append(f"| {name} | {lb:+d} | " + " | ".join(
            '-' if A.get(k, {}).get('score') is None else f"{A[k]['score']:.2f}" for k in keys) + " |")
    text = "\n".join(lines) + "\n"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "reference.md").write_text(text)
    return text


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "votes":
        print(votes(argv[1] if len(argv) > 1 else "ambient"))
    elif argv and argv[0] == "reference":
        print(reference())
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
