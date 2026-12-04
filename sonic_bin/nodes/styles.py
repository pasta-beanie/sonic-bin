"""Which organisms can play in a style (docs/plan-four-nodes.md, stage 4).

Each organism's part for a node is measured from its genome, the way the population's niches
sort organisms (fast or slow, dense or sparse, sustained or percussive, bright or dark), but per
part, because a node only plays its part:
  density     notes a second at 120 bpm, from its patterns
  sustain     the share of the time it sounds (a drone 1, a click almost 0)
  brightness  roughly where its sound sits, in Hz (register x wave)
It is worked out from the genome, not rendered, so it is instant and safe to ask while playing.

A style takes a part unless it clearly doesn't belong: ambient leaves out parts that are dense
and short, chip leaves out pitched parts with too few notes (or that only hold), and textures
that ring. IDM takes everyone. A hand tag in evo/style_tags.toml always wins:

    g00895 = ["idm", "chip"]       # this organism plays in these styles, whatever it measures

Each style has its own population (your choice, 4 December; chip only for now): seeded from
evo/'s living organisms that fit it, and its breeder keeps only offspring with a part that fits
(sonic_bin/nodes/evolution.py). Newcomers must fit too.

    python -m sonic_bin.nodes.styles      every living organism's parts, measured, and their styles
"""
from __future__ import annotations

import json
import math
import sys
import tomllib

from ..generators import binary
from .group import EVO, NODES, PITCHED, load_genome, role_layers

TAGS = EVO / "style_tags.toml"
REF_STEPS_S = 8.0               # 16 steps a bar at 120 bpm
# open (taste), IDEAS 40: where a style draws its lines
AMBIENT_MAX_DENSITY = {"bass": 3.0, "melody": 4.0, "texture": 6.0}   # notes a second ...
AMBIENT_SUSTAIN = 0.5           # ... unless it sounds at least this share of the time
CHIP_MIN_DENSITY = 1.0          # pitched parts need this many notes a second ...
CHIP_MAX_SUSTAIN = 0.8          # ... and must not only hold; textures must be shorter than this


def _hits(pat: dict) -> float:
    """The share of steps a pattern fires on."""
    k = pat.get("kind", "prob")
    if k == "euclid":
        return pat.get("k", 4) / max(1, pat.get("n", 16))
    if k == "bits":
        bits = binary.from_text(pat.get("text", "a"))
        return bits.count("1") / max(1, len(bits))
    if k == "every":
        return 1.0 / max(1, pat.get("n", 4))
    if k == "prob":
        return float(pat.get("p", 0.25))
    if k == "primes":
        return 1.0 - math.prod(1.0 - 1.0 / max(2, q) for q in pat.get("of", [2]))
    return 0.4                  # ca, logistic: about this busy


WAVE_BRIGHT = {"sine": 1.0, "triangle": 1.5, "pulse": 4.0, "square": 3.0, "saw": 4.0, "noise": 8.0}


def measure(g: dict, role: str) -> dict | None:
    """The part's density, sustain and brightness, or None if the organism has no such part."""
    mine = role_layers(g, role)
    if not mine:
        return None
    root = float((g.get("tuning") or {}).get("root_hz", 110.0))
    step_ms = 1000.0 / REF_STEPS_S
    density, sustain, bright, weight = 0.0, 0.0, 0.0, 0.0
    for L in mine:
        v = L.get("voice")
        if v == "drone":
            d, s = 0.0, 1.0
        else:
            h = _hits(L.get("pattern") or {})
            d = h * REF_STEPS_S
            s = min(1.0, h * float(L.get("length_ms", 20.0)) / step_ms)
        if v in ("click",):
            b = 4000.0
        elif v == "noise":
            lo, hi = L.get("band") or (200.0, 8000.0)
            b = math.sqrt(float(lo) * float(hi))
        elif v == "train":
            b = 2500.0
        else:
            wave = L.get("wave", "sine") if v in ("kick", "bass", "arp") else "sine"
            b = root * 2.0 ** int(L.get("octave", 0)) * WAVE_BRIGHT.get(wave, 1.0)
        lv = float(L.get("level", 0.2))
        density += d
        sustain = max(sustain, s)
        bright += b * lv
        weight += lv
    return {"density": round(density, 2), "sustain": round(sustain, 2), "brightness": round(bright / max(weight, 1e-9))}


def tags(path=None) -> dict:
    """{gid: [styles]} from the hand tags file (evo/style_tags.toml); {} if there is none."""
    try:
        with open(path or TAGS, "rb") as f:
            return {str(k): [str(s) for s in v] for k, v in tomllib.load(f).items()}
    except (OSError, ValueError):
        return {}


def fits_measure(style: str, role: str, m: dict) -> bool:
    if style == "ambient":
        return role == "harmony" or m["sustain"] >= AMBIENT_SUSTAIN or m["density"] <= AMBIENT_MAX_DENSITY.get(role, 4.0)
    if style == "chip":
        if role == "harmony":
            return True
        if role in PITCHED:
            return m["density"] >= CHIP_MIN_DENSITY and m["sustain"] < CHIP_MAX_SUSTAIN
        return m["sustain"] < CHIP_MAX_SUSTAIN
    return True


def fits(gid: str, g: dict, role: str, style: str, tagged: dict | None = None) -> bool:
    """Can this organism's part play in this style? A hand tag wins over the measurement."""
    t = (tags() if tagged is None else tagged).get(gid)
    if t is not None:
        return style in t
    m = measure(g, role)
    return m is not None and fits_measure(style, role, m)


def fits_style(g: dict, style: str, tagged: dict | None = None) -> bool:
    """Does any of this organism's parts fit the style? (What a style's own population keeps.)"""
    return any(fits(g.get("id", ""), g, r, style, tagged if tagged is not None else {}) for r in NODES)


def main(argv=None):
    from .group import STYLE_ORDER
    try:
        living = json.loads((EVO / "state.json").read_text()).get("living", [])
    except (OSError, ValueError):
        living = []
    tagged = tags()
    print(f"{'':8s} {'part':8s} {'notes/s':>8s} {'sustain':>8s} {'bright':>7s}  styles")
    count = {(s, r): 0 for s in STYLE_ORDER for r in NODES}
    for gid in living:
        g = load_genome(gid)
        for r in NODES:
            m = measure(g, r)
            if m is None:
                continue
            ok = [s for s in STYLE_ORDER if fits(gid, g, r, s, tagged)]
            for s in ok:
                count[(s, r)] += 1
            print(f"{gid:8s} {r:8s} {m['density']:8.1f} {m['sustain']:8.2f} {m['brightness']:7.0f}  "
                  f"{' '.join(ok)}{'  (tagged)' if gid in tagged else ''}")
    print("\nliving players per style and part:")
    for s in STYLE_ORDER:
        print(f"  {s:8s} " + "  ".join(f"{r} {count[(s, r)]}" for r in NODES))


if __name__ == "__main__":
    main(sys.argv[1:])
