"""Stage 1 of the four-node plan (docs/plan-four-nodes.md): a central pulse, the clock, and four
nodes around it (bass, harmony, melody, texture). Each is filled from one of today's organisms,
and all of them play on one tempo and one chord.

A node takes the layers of its role from its donor organism (the loudest first, at most
MAX_LAYERS) and plays them as they were bred: same voices, patterns, grooves, lengths. What
changes:
  - one clock: every node plays on the pulse donor's tempo (inside the style's range) and bar
  - one chord: pitched layers are retuned to the shared chord, in the register their donor had.
    Harmony plays chord tones; bass, melody and the pulse's kick play the chord's scale. The
    chord comes from engine/harmony.py's cycle (stage 2 makes the melody earn each change). It
    moves on at a 4-bar line, where the harmony's drones re-voice, so every node moves together.
  - no thermostats and no sections: in this mode the balance will live between the nodes (stage 3).

    python -m sonic_bin.nodes.group pools      the best candidates for each role
"""
from __future__ import annotations

import copy
import json
import math
import sys
import tomllib
from pathlib import Path

import numpy as np

from ..engine.harmony import CYCLE, QUALITIES, Harmony
from ..evo.organism import build_module

ROOT = Path(__file__).resolve().parents[2]
EVO = ROOT / "evo"

ROLES = ("pulse", "bass", "harmony", "melody", "texture")
ROLE_OF_VOICE = {"kick": "pulse", "bass": "bass", "drone": "harmony", "blip": "melody", "arp": "melody",
                 "click": "texture", "noise": "texture", "train": "texture"}
SHORT = {"pulse": "pulse", "bass": "bass", "harmony": "harm", "melody": "mel", "texture": "tex"}
MAX_LAYERS = {"pulse": 1, "bass": 1, "harmony": 2, "melody": 2, "texture": 2}   # 8 in all (a piece's limit)
STYLES = {"idm": {"bpm": (120.0, 170.0)}}

# the scale each chord quality implies (just intonation), for bass and melody
SCALES = {
    "major": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 15 / 8),
    "minor": (1.0, 9 / 8, 6 / 5, 4 / 3, 3 / 2, 8 / 5, 9 / 5),
    "sus4": (1.0, 9 / 8, 4 / 3, 3 / 2, 5 / 3, 16 / 9),
    "seventh": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 7 / 4),
    "minor7": (1.0, 9 / 8, 6 / 5, 4 / 3, 3 / 2, 5 / 3, 9 / 5),
    "add9": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 15 / 8),
}
# the chord's own tones within one octave, for harmony
CHORD_TONES = {q: tuple(sorted({r for r in rs if r < 2.0})) for q, rs in QUALITIES.items()}
# each role's register: where its lowest note (degree 0) sits, in Hz. A donor keeps the octave
# closest to where it was bred, inside this window, so the nodes never crowd one another.
ROLE_RANGE = {"pulse": (45.0, 90.0), "bass": (50.0, 110.0), "harmony": (110.0, 220.0), "melody": (330.0, 1320.0)}


def load_genome(gid: str) -> dict:
    """A living, bookmarked or archived organism by id."""
    for folder in ("genomes", "bookmarks", "archive", "founders"):
        p = EVO / folder / f"{gid}.toml"
        if p.exists():
            with open(p, "rb") as f:
                return tomllib.load(f)
    raise FileNotFoundError(f"no organism {gid!r} in evo/")


def role_layers(g: dict, role: str) -> list[dict]:
    """The donor's layers of this role, loudest first, at most MAX_LAYERS."""
    mine = [L for L in g.get("layer", []) if ROLE_OF_VOICE.get(L.get("voice")) == role]
    return sorted(mine, key=lambda L: -float(L.get("level", 0.2)))[:MAX_LAYERS[role]]


def chord_hz(harmony: Harmony, i: int, role: str, base_hz: float, degree: int) -> float:
    """The pitch of `degree` on chord i, for a layer of `role` whose donor sat at base_hz."""
    centre, q = harmony.chords[i % CYCLE]
    rs = CHORD_TONES[q] if role == "harmony" else SCALES[q]
    k = round(math.log2(base_hz / centre))              # the donor's register, on this chord ...
    lo, hi = ROLE_RANGE.get(role, (20.0, 20000.0))
    while centre * 2.0 ** k < lo:                       # ... inside its role's window
        k += 1
    while centre * 2.0 ** k >= hi and centre * 2.0 ** (k - 1) >= lo:
        k -= 1
    return centre * 2.0 ** k * rs[degree % len(rs)] * 2.0 ** (degree // len(rs))


def build_group(donors: dict, style: str = "idm", gains_db: dict | None = None, chord_s: float = 300.0,
                seed: int = 1):
    """donors: role -> organism id, for all five roles. Returns a playable piece module."""
    gains_db = gains_db or {}
    missing = [r for r in ROLES if not donors.get(r)]
    if missing:
        raise ValueError(f"no organism chosen for {', '.join(missing)}")
    genomes = {r: load_genome(donors[r]) for r in ROLES}
    lo, hi = STYLES[style]["bpm"]
    clock = genomes["pulse"]
    layers, role_of, base = [], {}, {}
    for role in ROLES:
        g = genomes[role]
        mine = role_layers(g, role)
        if not mine:
            raise ValueError(f"{donors[role]} has no {role} layer")
        for k, L in enumerate(mine):
            L = copy.deepcopy(L)
            L["name"] = SHORT[role] + ("" if k == 0 else str(k + 1))
            L["level"] = min(0.6, float(L.get("level", 0.2)) * 10.0 ** (float(gains_db.get(role, 0.0)) / 20.0))
            if role == "harmony":                       # voice v sounds chord tone v (root, third, fifth ...)
                L["degrees"] = list(range(len(L.get("degrees") or [0])))
            role_of[L["name"]] = role
            base[L["name"]] = float(g["tuning"]["root_hz"]) * 2.0 ** int(L.get("octave", 0))
            layers.append(L)
    genome = {
        "id": "nodes", "seed": int(seed), "bpm": min(hi, max(lo, float(clock["bpm"]))),
        "steps": int(clock.get("steps", 16)),
        "tuning": {"system": "just", "root_hz": 110.0, "ratios": [1.0]},
        "structure": {"cut_per_bar": 0.0, "cut_steps": [1, 2], "drift_cents": 0.0,
                      "breath_bars": int(genomes["harmony"].get("structure", {}).get("breath_bars", 0))},
        "cyber": {}, "form": {}, "layer": layers,
    }
    harmony = Harmony(np.random.default_rng(int(seed)), float(chord_s), float(chord_s))

    def tune(p, L, degree):
        i = p.state.chord_i or 0
        return chord_hz(harmony, i, role_of.get(L["name"], "melody"), base[L["name"]], degree)

    m = build_module(genome, tune=tune)
    inner_setup, inner_step = m.setup, m.step

    def setup(p):
        inner_setup(p)
        p.state.chord_i = None

    def step(p):
        if p.step_in_bar == 0 and p.bar % 4 == 0:      # the chord moves on at a 4-bar line, for every node
            i, _ = harmony.at(p.now / p.sr)
            if i != p.state.chord_i:
                p.state.chord_i = i
                p._engine.events.emit((p.now, "chord", i, harmony.name(i)))
        inner_step(p)

    m.setup, m.step = setup, step
    m.DEPTH = "space"                                   # the nodes replace phase 8's bed, pulse and texture
    m.STYLE = style
    m.NODES = dict(donors)
    m.NODE_OF_LAYER = role_of
    m.HARMONY = harmony
    return m


# --- the role pools --------------------------------------------------------------------
def _votes() -> dict:
    try:
        st = json.loads((EVO / "state.json").read_text())
    except (OSError, ValueError):
        return {}
    v = st.get("votes") or {}
    return v if isinstance(v, dict) else {}


def pools(top: int = 8) -> dict:
    """For each role: the organisms that have it, those you liked first, then by their last
    pre-listen fitness. [(id, liked, fitness, what it plays in that role)]"""
    try:
        lin = json.loads((EVO / "lineage.json").read_text())
    except (OSError, ValueError):
        lin = {}
    votes = _votes()
    seen, out = set(), {r: [] for r in ROLES}
    for folder in ("genomes", "bookmarks", "archive"):
        for p in sorted((EVO / folder).glob("g*.toml")):
            if p.stem in seen:
                continue
            seen.add(p.stem)
            try:
                with open(p, "rb") as f:
                    g = tomllib.load(f)
            except (OSError, ValueError):
                continue
            fits = [e["value"] for e in lin.get(p.stem, {}).get("fitness", []) if e.get("kind") == "prelisten"]
            fit = fits[-1] if fits else 0.0
            liked = float(votes.get(p.stem, 0)) > 0
            for role in ROLES:
                mine = role_layers(g, role)
                if mine:
                    what = ", ".join(f"{L['voice']}/{(L.get('pattern') or {}).get('kind', '-')}" for L in mine)
                    out[role].append((p.stem, liked, fit, what))
    return {r: sorted(v, key=lambda x: (not x[1], -x[2]))[:top] for r, v in out.items()}


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if argv[:1] != ["pools"]:
        print(__doc__)
        return
    for role, rows in pools().items():
        print(f"\n{role}")
        for gid, liked, fit, what in rows:
            print(f"  {gid}  {'liked ' if liked else '      '} fitness {fit:.2f}  {what}")


if __name__ == "__main__":
    main()
