"""A pad's sound source as genes (7 Dec day session, IDEAS 50): which way the pad makes its sound, and
that way's own settings, carried, mutated and passed on like any other genes.

A genome may have a [source] table: family = "wash" (the original detuned pad, dsp/pad.Wash), "fm"
(soft FM, dsp/sources.FMTone) or "resonator" (noise through tuned resonances, dsp/sources.ResonatorTone),
and only that family's genes. A genome with no [source] table is a "wash": it sounds exactly as it
always has, and validate() leaves it without one (old genomes, the Pi's, are untouched byte for byte).

Mutation: a family's own numbers move locally inside their ranges (as operators.op_nudge); a family
change is a rare, separate event that starts the new family from a fresh valid set (never carrying
an FM ratio over as a ring time). Crossover: [source] travels with [pad] (it is the pad's voice).
"""
from __future__ import annotations

import math

FAMILIES = ("wash", "fm", "resonator")
# family -> gene -> (lo, hi): every number clamped into these
SCHEMA = {
    "wash": {},
    "fm": {"ratio": (0.5, 4.0), "index": (0.0, 2.5), "drift_s": (8.0, 120.0), "bloom": (0.0, 1.0),
           "bloom_s": (2.0, 20.0)},
    "resonator": {"ring_s": (0.1, 6.0), "spacing": (1.0, 1.12), "colour": (0.0, 1.0), "air": (0.0, 1.0)},
}
# a fresh family starts here (then mutate() moves it): the middle of each sketch below
FRESH = {
    "wash": {},
    "fm": {"ratio": 1.0, "index": 0.6, "drift_s": 40.0, "bloom": 0.3, "bloom_s": 8.0},
    "resonator": {"ring_s": 1.5, "spacing": 1.0, "colour": 0.45, "air": 0.25},
}
# the day session's sketches (same notes, different bodies)
SKETCHES = {
    "fm_pure": {"family": "fm", "ratio": 1.0, "index": 0.25, "drift_s": 50.0, "bloom": 0.0, "bloom_s": 8.0},
    "fm_metal": {"family": "fm", "ratio": 1.414, "index": 0.8, "drift_s": 30.0, "bloom": 0.0, "bloom_s": 8.0},
    "fm_bloom": {"family": "fm", "ratio": 2.0, "index": 0.35, "drift_s": 60.0, "bloom": 0.9, "bloom_s": 7.0},
    "res_breath": {"family": "resonator", "ring_s": 0.25, "spacing": 1.0, "colour": 0.3, "air": 0.7},
    "res_bowed": {"family": "resonator", "ring_s": 1.5, "spacing": 1.0, "colour": 0.5, "air": 0.2},
    "res_hollow": {"family": "resonator", "ring_s": 4.5, "spacing": 1.03, "colour": 0.7, "air": 0.05},
}
FAMILY_CHANGE = 0.08            # the share of mutations of a sourced genome that change its family
STEP = 0.12


class SourceError(ValueError):
    pass


def family(g: dict) -> str:
    """The genome's pad family ("wash" when it has no [source])."""
    return (g.get("source") or {}).get("family", "wash")


def validate_source(src, rep: list) -> dict | None:
    """A [source] table checked: a known family and only its genes, each clamped. None for a plain
    wash with nothing else (so it is dropped and the genome stays as it was)."""
    if src is None:
        return None
    if not isinstance(src, dict):
        raise SourceError("[source] is not a table")
    fam = src.get("family", "wash")
    if fam not in FAMILIES:
        raise SourceError(f"source.family: unknown {fam!r} (one of {', '.join(FAMILIES)})")
    out = {"family": fam}
    for k, (lo, hi) in SCHEMA[fam].items():
        v = src.get(k, FRESH[fam][k])
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise SourceError(f"source.{k} is not a number")
        if not math.isfinite(x):
            raise SourceError(f"source.{k} is not finite")
        y = min(hi, max(lo, x))
        if y != x:
            rep.append(f"source.{k} {x:g} -> {y:g}")
        out[k] = round(y, 6)
    for k in src:
        if k != "family" and k not in SCHEMA[fam]:
            rep.append(f"dropped source.{k} (not a {fam} gene)")
    return None if fam == "wash" else out


def fresh(fam: str, rng=None) -> dict:
    """A valid new set for a family, a little apart from its centre."""
    out = {"family": fam, **FRESH[fam]}
    if rng is not None:
        for k, (lo, hi) in SCHEMA[fam].items():
            out[k] = float(min(hi, max(lo, out[k] + rng.normal(0.0, 0.1) * (hi - lo))))
    return out


def mutate_source(g: dict, rng, family_change: float = FAMILY_CHANGE) -> str | None:
    """One change to a genome's pad source, in place: usually one of its family's numbers moves a
    small step; now and then (family_change) the family itself changes, starting fresh. A plain wash
    changes family only by that event. Returns what changed, or None."""
    src = g.get("source")
    fam = family(g)
    if fam == "wash" or rng.random() < family_change:
        if fam == "wash" and rng.random() >= family_change:
            return None
        new = [f for f in FAMILIES if f != fam][int(rng.integers(len(FAMILIES) - 1))]
        if new == "wash":
            g.pop("source", None)
        else:
            g["source"] = fresh(new, rng)
        return f"source.family {fam} -> {new}"
    genes = list(SCHEMA[fam])
    k = genes[int(rng.integers(len(genes)))]
    lo, hi = SCHEMA[fam][k]
    old = float(src[k])
    new = float(min(hi, max(lo, old + rng.normal(0.0, STEP) * (hi - lo))))
    src[k] = new
    return f"source.{k} {old:.3g} -> {new:.3g}"


def describe(g: dict) -> str:
    s = g.get("source") or {}
    fam = family(g)
    if fam == "fm":
        return f"FM pad (ratio {s['ratio']:.2f}, index {s['index']:.2f}, bloom {s['bloom']:.2f})"
    if fam == "resonator":
        return f"resonator pad (ring {s['ring_s']:.2f} s, spacing {s['spacing']:.3f}, colour {s['colour']:.2f}, air {s['air']:.2f})"
    return "wash pad (original)"


def distance(ga: dict, gb: dict) -> float:
    """0 (the same source) .. 1: a different family is 1; within a family, the mean share of range."""
    fa, fb = family(ga), family(gb)
    if fa != fb:
        return 1.0
    if fa == "wash":
        return 0.0
    sa, sb = ga["source"], gb["source"]
    return sum(abs(float(sa[k]) - float(sb[k])) / (hi - lo) for k, (lo, hi) in SCHEMA[fa].items()) / len(SCHEMA[fa])
