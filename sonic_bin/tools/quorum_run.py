"""Quorum sensing (nodes/group.py Group._quorum) heard offline: the same four, seed and length with the
world's quorum off and on, and what the arrangement did in each, counted from the sound of each part
on its own (not from what the group says it decided).

    python -m sonic_bin.tools.quorum_run [--seconds 600] [--seed 17] [--only on|off]

Writes renders/quorum/<off|on>.wav (raw), <off|on>_listen.wav (at -20 LUFS) and <off|on>.json (the
arrangement report, each part's loudness second by second, and the group's own in/out log).

The arrangement: a part is "in" while its loudness (K-weighted, a 4 s look; 12 s for the sparse
accents) is within IN_DB of its own usual loud level in that run, with HYST_DB of hysteresis; the
state is the set of parts in; a state shorter than MIN_S is folded into the one before it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "renders" / "quorum"
# Ben's saved four of 5 Dec, with accents that play (a02041, from his last reaction of 7 Dec; the save's own never sound)
FOUR = {"drone": "a00716", "pad": "a00724", "texture": "a00557", "accents": "a02041"}
LOOK_S = {"drone": 4, "pad": 4, "texture": 4, "accents": 12}
IN_DB, HYST_DB, MIN_S, FLOOR_DB = 12.0, 3.0, 8, -65.0


def loudness_by_second(x: np.ndarray, sr: int, look: int) -> np.ndarray:
    """K-weighted level (dB) of the `look` seconds ending at each second."""
    from scipy import signal
    from sonic_bin.dsp.meter import k_weight_ba
    b1, a1, b2, a2 = k_weight_ba(sr)
    y = signal.lfilter(b2, a2, signal.lfilter(b1, a1, np.asarray(x, np.float64)))
    e = (y[:len(y) // sr * sr] ** 2).reshape(-1, sr).mean(axis=1)
    c = np.concatenate([[0.0], np.cumsum(e)])
    i = np.arange(1, len(e) + 1)
    j = np.maximum(0, i - look)
    return -0.691 + 10 * np.log10(np.maximum(1e-12, (c[i] - c[j]) / (i - j)))


def arrangement(parts: dict, sr: int, skip_s: int = 60) -> dict:
    """parts: part -> its mono audio alone. The states the arrangement passed through after the
    opening (skip_s), how many times it changed, and how long each state lasted."""
    loud, on = {}, {}
    for r, x in parts.items():
        L = loudness_by_second(x, sr, LOOK_S[r])
        loud[r] = L
        top = float(np.percentile(L[skip_s:], 90)) if len(L) > skip_s else FLOOR_DB
        state, row = True, []
        for v in L:
            if state and (v < top - IN_DB - HYST_DB or v < FLOOR_DB):
                state = False
            elif not state and v > top - IN_DB and v > FLOOR_DB:
                state = True
            row.append(state)
        on[r] = np.array(row)
    n = min(len(v) for v in on.values())
    names = [tuple(r for r in parts if on[r][i]) for i in range(skip_s, n)]
    runs = []                                       # [state, start s, seconds]
    for i, s in enumerate(names):
        if runs and runs[-1][0] == s:
            runs[-1][2] += 1
        else:
            runs.append([s, skip_s + i, 1])
    folded = []
    for s, t0, d in runs:                           # a blink is not a state
        if folded and (d < MIN_S or folded[-1][0] == s):
            folded[-1][2] += d
        else:
            folded.append([s, t0, d])
    durs = [d for _, _, d in folded]
    return {"changes": max(0, len(folded) - 1),
            "states": [{"in": list(s), "from_s": t0, "seconds": d} for s, t0, d in folded],
            "distinct": len({s for s, _, _ in folded}),
            "seconds": {"shortest": min(durs), "median": float(np.median(durs)), "longest": max(durs)} if durs else {},
            "share_in": {r: round(float(on[r][skip_s:n].mean()), 3) for r in parts},
            "loud_db": {r: [round(float(v), 1) for v in loud[r]] for r in parts}}


def one(on: bool, seconds: float, seed: int, four: dict = FOUR) -> dict:
    from sonic_bin.nodes.homeostat import ROLES
    from sonic_bin.tools.homeostat_run import run
    from sonic_bin.tools.safe_render import write
    box = {"chunks": []}

    def every(t, parts):
        box["chunks"].append(parts[-box["bar"]:].copy())
    from sonic_bin.config import load
    sr = load()["audio"]["samplerate"]
    box["bar"] = 4 * sr
    x, sr, g, eng = run(four, seconds, seed=seed, every=every, world={"quorum": bool(on)})
    alone = np.concatenate(box["chunks"])
    rep = arrangement({r: alone[:, j] for j, r in enumerate(ROLES)}, sr)
    name = "on" if on else "off"
    OUT.mkdir(parents=True, exist_ok=True)
    from scipy.io import wavfile
    wavfile.write(str(OUT / f"{name}.wav"), sr, x)
    write(OUT / f"{name}_listen.wav", x, sr, lufs=-20.0)
    genes = {r: {k: g.seats[r].node.genome[r][k] for k in ("quorum", "quorum_hyst")} for r in ROLES}
    info = {"four": four, "seed": seed, "seconds": seconds, "quorum": bool(on), "genes": genes, "group_log": g.q_log,
            "peak_db": round(float(20 * np.log10(max(1e-9, np.abs(x).max()))), 2), "finite": bool(np.isfinite(x).all()), **rep}
    (OUT / f"{name}.json").write_text(json.dumps(info, indent=1))
    print(f"quorum {name}: the arrangement changed {rep['changes']} times ({rep['distinct']} different states); "
          f"a state lasted {rep['seconds']}", flush=True)
    for s in rep["states"]:
        print(f"   {s['from_s']:4d} s  {s['seconds']:4d} s  {' + '.join(s['in']) or 'nothing'}")
    print(f"   share of the time in: {rep['share_in']}   genes: {genes}")
    print(f"   the group's own log: {g.q_log}")
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=600.0)
    ap.add_argument("--seed", type=int, default=17)
    ap.add_argument("--only", choices=["on", "off"])
    a = ap.parse_args()
    for on in (False, True):
        if a.only and a.only != ("on" if on else "off"):
            continue
        one(on, a.seconds, a.seed)                  # one at a time: a render is a full core


if __name__ == "__main__":
    main()
