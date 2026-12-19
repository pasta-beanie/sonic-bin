"""Variation on ambient genomes (5 Dec; the chip operators, on layers and patterns, are at git tag
before-retire-chip): mutation and crossover. Every result goes back through validate(), so nothing
leaves SCHEMA's limits.

Mutation makes n small changes, each one of:
  nudge    one number moves by a small step (a share of its range); a whole number by one
  choice   one choice changes (the mode, the pad's wave, voicing or colour, the accents' timbre,
           reverse, the field recording)
  root     the key moves by a musical interval (a fourth or fifth, sometimes a step)
  ratios   the clouds' pitch ratios become another of RATIO_SETS
  pair     a range (swell_s, chord_s, field_band) stretches or shifts
  seed     a new seed: the same organism, its accents and clouds at other moments
Crossover takes whole sections (drone, pad, texture, accents, space, weather, tuning) from one
parent or the other: a component is never half one organism, half another.
"""
from __future__ import annotations

import copy

import numpy as np

from .genome import COMPONENTS, RATIO_SETS, SCHEMA, dumps, validate

STEP = 0.12                        # a nudge: a normal step of this share of the gene's range
SECTIONS = tuple(SCHEMA)           # tuning, drone, pad, texture, accents, space, weather
INTERVALS = (7, -7, 5, -5, 2, -2)  # semitones the key may move by (fifths and fourths likelier)


def _fields() -> list[str]:
    try:
        from ..dsp.field import available
        return [""] + available()
    except Exception:
        return [""]


def _genes(kinds) -> list[tuple[str, str]]:
    return [(s, k) for s, genes in SCHEMA.items() for k, spec in genes.items() if spec[0] in kinds]


def op_nudge(g, rng):
    sec, k = _genes(("f", "i"))[int(rng.integers(len(_genes(("f", "i")))))]
    spec = SCHEMA[sec][k]
    lo, hi = spec[1], spec[2]
    old = g[sec][k]
    if spec[0] == "i":
        new = int(min(hi, max(lo, old + int(rng.choice((-1, 1))))))
    else:
        new = float(min(hi, max(lo, old + rng.normal(0.0, STEP) * (hi - lo))))
    g[sec][k] = new
    return f"{sec}.{k} {old:g} -> {new:.3g}"


def op_choice(g, rng):
    opts = _genes(("c", "b", "name"))
    sec, k = opts[int(rng.integers(len(opts)))]
    spec, old = SCHEMA[sec][k], g[sec][k]
    if spec[0] == "b":
        g[sec][k] = not old
    else:
        pool = [c for c in (spec[1] if spec[0] == "c" else _fields()) if c != old]
        if not pool:                                # no other recording to pick (field module absent): nudge instead
            return op_nudge(g, copy.deepcopy(rng))  # on a copy, so the shared rng draws the same for later ops
        g[sec][k] = str(pool[int(rng.integers(len(pool)))])
        if spec[0] == "name" and g[sec][k] and g[sec]["field_level"] < 0.05:
            g[sec]["field_level"] = 0.15            # a new recording is heard
    return f"{sec}.{k} {old!s} -> {g[sec][k]!s}"


def op_root(g, rng):
    old = g["tuning"]["root_hz"]
    lo, hi = SCHEMA["tuning"]["root_hz"][1:]
    hz = old * 2 ** (int(rng.choice(INTERVALS, p=[0.25, 0.25, 0.15, 0.15, 0.1, 0.1])) / 12)
    while hz > hi:
        hz /= 2
    while hz < lo:
        hz *= 2
    g["tuning"]["root_hz"] = round(min(hi, max(lo, hz)), 3)
    return f"key {old:.1f} -> {g['tuning']['root_hz']:.1f} Hz"


def op_ratios(g, rng):
    old = list(g["texture"]["pitch_ratios"])
    pool = [list(r) for r in RATIO_SETS if list(r) != old]
    g["texture"]["pitch_ratios"] = pool[int(rng.integers(len(pool)))]
    return f"texture.pitch_ratios -> {g['texture']['pitch_ratios']}"


def op_pair(g, rng):
    sec, k = (("weather", "swell_s"), ("weather", "chord_s"), ("texture", "field_band"))[int(rng.integers(3))]
    a, b = g[sec][k]
    f = float(np.exp(rng.normal(0.0, 0.2)))
    if rng.random() < 0.5:                          # shift both
        a, b = a * f, b * f
    else:                                           # stretch the upper one
        b = max(a * 1.1, b * f)
    g[sec][k] = [float(a), float(b)]
    return f"{sec}.{k} -> {a:.0f}-{b:.0f}"


def op_seed(g, rng):
    g["seed"] = int(rng.integers(1, 2 ** 31 - 1))
    return "a new seed"


# the pad's sound source mutates only in a genome that already carries one (7 Dec): the population as
# bred today (no [source]) keeps the operators and random draws it always had
SOURCE_WEIGHT = 0.15
SYNTH_WEIGHT = 0.25                # a genome carrying a synth dream (7 Dec, evo/synth_gene.py): its recipe mutates too
OPERATORS = [(op_nudge, 0.62), (op_choice, 0.16), (op_root, 0.06), (op_ratios, 0.04), (op_pair, 0.08), (op_seed, 0.04)]


MUTATE_TRIES = 4                   # a draw that changes nothing (a gene held at its bound) is drawn again, this many times at most


def mutate(parent: dict, rng, n_ops: int | None = None) -> tuple[dict, list[str]]:
    """A changed copy of parent and what changed. n_ops: how many changes (default 1-3).
    Only a draw that leaves the genome as it was is drawn again, so a changed child is never redrawn."""
    base = validate(parent)[0]
    for _ in range(MUTATE_TRIES):
        g, notes = _mutate_once(base, rng, n_ops)
        if dumps(g) != dumps(base):
            break
    return g, notes


def _mutate_once(base: dict, rng, n_ops: int | None) -> tuple[dict, list[str]]:
    g = copy.deepcopy(base)
    n = int(n_ops) if n_ops else int(rng.choice([1, 1, 2, 2, 3]))
    table = OPERATORS + [(op_source, SOURCE_WEIGHT)] if (SOURCE_WEIGHT and "source" in g) else OPERATORS
    if SYNTH_WEIGHT and "synth" in g:
        table = table + [(op_synth, SYNTH_WEIGHT)]
    ops, w = zip(*table)
    w = np.array(w) / sum(w)
    notes = []
    for _ in range(max(1, n)):
        op = ops[int(rng.choice(len(ops), p=w))]
        note = op(g, rng)
        if note:
            notes.append(note)
    g, rep = validate(g)
    return g, notes + [f"repaired: {r}" for r in rep]


def op_source(g, rng):
    """The pad's sound source (evo/sources.py): a family's own number, now and then the family."""
    from .sources import mutate_source
    return mutate_source(g, rng) or op_nudge(g, copy.deepcopy(rng))   # a wash pad may draw no change: nudge (on a copy of rng)


def op_synth(g, rng):
    """The genome's synth dream (evo/synth_gene.py): one number of its recipe, its seed or its level."""
    from .synth_gene import mutate_synth
    return mutate_synth(g, rng)


def crossover(a: dict, b: dict, rng) -> tuple[dict, list[str]]:
    """Whole sections from either parent: at least one from each."""
    a, b = validate(a)[0], validate(b)[0]
    take = [bool(rng.random() < 0.5) for _ in SECTIONS]
    if all(take) or not any(take):
        take[int(rng.integers(len(SECTIONS)))] ^= True
    g = copy.deepcopy(a)
    for sec, from_b in zip(SECTIONS, take):
        if from_b:
            g[sec] = copy.deepcopy(b[sec])
            if sec == "pad":                        # the pad's sound source travels with it (7 Dec)
                g.pop("source", None)
                if "source" in b:
                    g["source"] = copy.deepcopy(b["source"])
            if sec == "texture":                    # the synth dream plays on the texture's bed layer (7 Dec)
                g.pop("synth", None)
                if "synth" in b:
                    g["synth"] = copy.deepcopy(b["synth"])
    g["seed"] = int(rng.integers(1, 2 ** 31 - 1))
    g, rep = validate(g)
    got = [s for s, t in zip(SECTIONS, take) if t]
    comps = [s for s in got if s in COMPONENTS]
    return g, [f"crossover: {', '.join(got)} from {b.get('id', 'b')}"
               + (f" ({len(comps)} of the four components)" if comps else "")] + [f"repaired: {r}" for r in rep]
