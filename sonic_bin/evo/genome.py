"""Genomes: an ambient soundscape as data (5 Dec: the ambient instrument; the chip genome, with its
layers, step patterns, kick and self-regulation, retired: git tag before-retire-chip).

A genome is a plain TOML file (<population>/genomes/<id>.toml) with one table per component of an
ambient soundscape, and two for the room and the weather:

  [tuning]   root_hz (the drone's root, 36-82 Hz) and mode (lydian, dorian ...)
  [drone]    the low foundation: level, fifth, octave, warmth, drift, attack
  [pad]      the evolving pad: level, wave, brightness, detune, copies, attack/release, LFO, width,
             voicing, colour (how its chords are stacked: sus2, seventh, add9 ...)
  [texture]  granular clouds (grain_ms, density_hz, scan_jitter, reverse, shimmer, pitch_ratios,
             cloud_s, gap) and an optional field-recording bed (field, field_level, field_band)
  [accents]  sparse foreground notes: timbre (bell, pluck, swell), per_min, decay, sends
  [space]    the room: reverb_s, delay_l_ms / delay_r_ms, feedback, delay_to_reverb, reverb_hpf_hz, wet
  [weather]  the slow macro: swell_s (two periods, s), depth, chord_s (how long a chord holds, s)

organism.py plays any VALID genome. validate() is the gate: every number is clamped into SCHEMA's
permanent limits (which evolution can never widen) and every choice must be one of SCHEMA's.
"""
from __future__ import annotations

import copy
import json
import math
import re
import tomllib
from pathlib import Path

KIND = "ambient"
MODES = {"ionian": (0, 2, 4, 5, 7, 9, 11), "lydian": (0, 2, 4, 6, 7, 9, 11), "mixolydian": (0, 2, 4, 5, 7, 9, 10),
         "dorian": (0, 2, 3, 5, 7, 9, 10), "aeolian": (0, 2, 3, 5, 7, 8, 10)}
COLOURS = {"triad": (0, 2, 4), "sus2": (0, 1, 4), "sus4": (0, 3, 4), "seventh": (0, 2, 4, 6),
           "ninth": (0, 2, 4, 6, 8), "add9": (0, 2, 4, 8)}          # scale steps stacked on the chord's root
RATIO_SETS = ((1.0, 1.0, 1.5, 2.0), (1.0, 1.0, 1.0, 2.0), (0.5, 1.0, 1.0, 2.0), (1.0, 1.5, 2.0, 3.0), (1.0, 1.0, 1.0, 1.0))
COMPONENTS = ("drone", "pad", "texture", "accents")

# Quorum sensing (8 Dec, nodes/group.py Group._quorum): every component carries two genes. quorum: how
# crowded the room may be (the other parts' activity, 0-1) before this part backs off; under it, it
# comes in. quorum_hyst: the gap between backing off and coming back, so a voice does not flicker.
QUORUM = {"quorum": ("f", 0.0, 1.0), "quorum_hyst": ("f", 0.02, 0.4)}
QUORUM_START = {"quorum": (0.40, 0.70), "quorum_hyst": (0.08, 0.20)}   # an organism bred before the genes existed
                                                                        # starts somewhere in here, by its id


def quorum_start(gid: str, sec: str, name: str) -> float:
    """The starting value of a quorum gene for an organism that has none: spread over QUORUM_START by
    its id and part, the same every time it is read (so the population starts varied, with no file
    on the Pi rewritten)."""
    import zlib
    lo, hi = QUORUM_START[name]
    u = (zlib.crc32(f"{gid}/{sec}/{name}".encode()) % 10007) / 10006.0
    return round(lo + (hi - lo) * u, 4)


# section -> gene -> ("f", lo, hi) | ("i", lo, hi) | ("b",) | ("c", choices) | ("pair", lo, hi) | ("ratios",) | ("band", lo, hi) | ("name",)
SCHEMA = {
    "tuning": {"root_hz": ("f", 36.0, 82.0), "mode": ("c", tuple(MODES))},
    "drone": {"level": ("f", 0.0, 0.6), "fifth": ("f", 0.0, 1.0), "octave": ("i", 0, 1), "warmth": ("f", 0.0, 1.0),
              "drift_cents": ("f", 0.0, 20.0), "drift_s": ("f", 15.0, 240.0), "attack_s": ("f", 2.0, 20.0), **QUORUM},
    "pad": {"level": ("f", 0.0, 0.6), "wave": ("c", ("saw", "triangle", "sine")), "bright": ("f", 0.0, 1.0),
            "detune_cents": ("f", 0.0, 25.0), "copies": ("i", 1, 4), "attack_s": ("f", 2.0, 15.0),
            "release_s": ("f", 3.0, 20.0), "lfo_s": ("f", 8.0, 120.0), "lfo_depth": ("f", 0.0, 1.5),
            "width": ("f", 0.0, 1.0), "voicing": ("c", ("close", "open", "spread")), "octave": ("i", -1, 1),
            "colour": ("c", tuple(COLOURS)), **QUORUM},
    "texture": {"level": ("f", 0.0, 0.6), "grain_ms": ("f", 30.0, 400.0), "density_hz": ("f", 4.0, 60.0),
                "scan_jitter": ("f", 0.0, 0.5), "reverse": ("b",), "shimmer": ("f", 0.0, 1.2), "pitch_ratios": ("ratios",),
                "cloud_s": ("f", 4.0, 16.0), "gap": ("f", 0.4, 1.5), "octave": ("i", 0, 1),
                "field": ("name",), "field_level": ("f", 0.0, 0.6), "field_band": ("band", 80.0, 12000.0), **QUORUM},
    "accents": {"level": ("f", 0.0, 0.6), "timbre": ("c", ("bell", "pluck", "swell")), "per_min": ("f", 0.0, 12.0),
                "decay_s": ("f", 0.3, 6.0), "octave": ("i", 1, 3), "delay_send": ("f", 0.0, 1.0),
                "reverb_send": ("f", 0.0, 1.0), **QUORUM},
    "space": {"reverb_s": ("f", 2.0, 16.0), "delay_l_ms": ("f", 60.0, 1500.0), "delay_r_ms": ("f", 60.0, 1500.0),
              "feedback": ("f", 0.0, 0.8), "delay_to_reverb": ("f", 0.0, 1.0), "reverb_hpf_hz": ("f", 80.0, 400.0),
              "wet": ("f", 0.2, 1.0)},
    "weather": {"swell_s": ("pair", 60.0, 480.0), "depth": ("f", 0.0, 1.0), "chord_s": ("pair", 25.0, 90.0)},
}
# a gene missing from a genome takes this (so a hand-written founder may leave things out)
DEFAULTS = {
    "tuning": {"root_hz": 55.0, "mode": "lydian"},
    "drone": {"level": 0.3, "fifth": 0.4, "octave": 0, "warmth": 0.3, "drift_cents": 5.0, "drift_s": 60.0, "attack_s": 8.0,
              "quorum": 0.55, "quorum_hyst": 0.14},
    "pad": {"level": 0.3, "wave": "saw", "bright": 0.4, "detune_cents": 8.0, "copies": 3, "attack_s": 6.0,
            "release_s": 8.0, "lfo_s": 40.0, "lfo_depth": 0.5, "width": 0.7, "voicing": "open", "octave": 0,
            "colour": "add9", "quorum": 0.55, "quorum_hyst": 0.14},
    "texture": {"level": 0.25, "grain_ms": 140.0, "density_hz": 24.0, "scan_jitter": 0.15, "reverse": True,
                "shimmer": 0.4, "pitch_ratios": [1.0, 1.0, 1.5, 2.0], "cloud_s": 8.0, "gap": 0.8, "octave": 0,
                "field": "", "field_level": 0.0, "field_band": [200.0, 5000.0], "quorum": 0.55, "quorum_hyst": 0.14},
    "accents": {"level": 0.2, "timbre": "bell", "per_min": 3.0, "decay_s": 2.0, "octave": 2, "delay_send": 0.5,
                "reverb_send": 0.7, "quorum": 0.55, "quorum_hyst": 0.14},
    "space": {"reverb_s": 9.0, "delay_l_ms": 320.0, "delay_r_ms": 480.0, "feedback": 0.5, "delay_to_reverb": 0.5,
              "reverb_hpf_hz": 220.0, "wet": 0.6},
    "weather": {"swell_s": [180.0, 300.0], "depth": 0.6, "chord_s": [30.0, 70.0]},
}


class GenomeError(ValueError):
    pass


# --- TOML ----------------------------------------------------------------------------
def load(path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def _scalar(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if not math.isfinite(v):
            raise GenomeError("non-finite number")
        return repr(round(v, 6))
    if isinstance(v, str):
        return json.dumps(v)              # TOML basic strings accept JSON escapes
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_scalar(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_key(k)} = {_scalar(x)}" for k, x in v.items()) + "}"
    raise GenomeError(f"cannot write {type(v).__name__}")


def _key(k: str) -> str:
    return k if all(c.isalnum() or c in "_-" for c in k) else _scalar(str(k))


def dumps(g: dict) -> str:
    """Write a genome as TOML (top-level values, then tables, then [[layer]])."""
    lines = []
    tables = []
    for k, v in g.items():
        if k == "layer":
            continue
        if isinstance(v, dict):
            tables.append((k, v))
        else:
            lines.append(f"{_key(k)} = {_scalar(v)}")
    for name, t in tables:
        lines.append("")
        lines.append(f"[{name}]")
        for k, v in t.items():
            lines.append(f"{_key(k)} = {_scalar(v)}")
    for lay in g.get("layer", []):
        lines.append("")
        lines.append("[[layer]]")
        for k, v in lay.items():
            lines.append(f"{_key(k)} = {_scalar(v)}")
    return "\n".join(lines) + "\n"


def save(g: dict, path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(dumps(g))
    tmp.replace(p)                       # atomic: readers never see half a file


# --- validation --------------------------------------------------------------------------
def _clamp(v, lo, hi, what, repairs):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise GenomeError(f"{what} is not a number")
    if not math.isfinite(x):
        raise GenomeError(f"{what} is not finite")
    y = min(hi, max(lo, x))
    if y != x:
        repairs.append(f"{what} {x:g} -> {y:g}")
    return y


def _gene(spec, v, what, rep):
    k = spec[0]
    if k == "f":
        return round(_clamp(v, spec[1], spec[2], what, rep), 6)
    if k == "i":
        return int(round(_clamp(v, spec[1], spec[2], what, rep)))
    if k == "b":
        if not isinstance(v, (bool, int)):
            raise GenomeError(f"{what} is not true/false")
        return bool(v)
    if k == "c":
        if v not in spec[1]:
            raise GenomeError(f"{what}: unknown {v!r} (one of {', '.join(spec[1])})")
        return v
    if k == "pair":
        if not isinstance(v, (list, tuple)) or len(v) != 2:
            raise GenomeError(f"{what} is not a pair")
        a, b = sorted(_clamp(x, spec[1], spec[2], what, rep) for x in v)
        return [round(a, 3), round(b, 3)]
    if k == "ratios":
        if not isinstance(v, (list, tuple)) or not 1 <= len(v) <= 6:
            raise GenomeError(f"{what}: 1-6 pitch ratios")
        return [round(_clamp(x, 0.25, 4.0, what, rep), 4) for x in v]
    if k == "band":
        if not isinstance(v, (list, tuple)) or len(v) != 2:
            raise GenomeError(f"{what} is not a band")
        lo = _clamp(min(v), spec[1], spec[2] / 1.5, what, rep)
        hi = _clamp(max(v), lo * 1.5, spec[2], what, rep)
        return [round(lo, 1), round(hi, 1)]
    if k == "name":
        v = str(v or "")
        if not re.fullmatch(r"[a-z0-9_]{0,32}", v):
            raise GenomeError(f"{what}: a short lower-case name (or empty), not {v!r}")
        return v
    raise GenomeError(f"{what}: bad schema")


def validate(genome: dict) -> tuple[dict, list[str]]:
    """Check a genome against the permanent limits. Returns (repaired copy, repairs).
    Raises GenomeError when it cannot be made playable (e.g. an old chip genome)."""
    g = copy.deepcopy(genome)
    rep: list[str] = []
    if not isinstance(g.get("id", ""), str) or not g.get("id"):
        raise GenomeError("missing id")
    if g.get("kind", KIND) != KIND or "layer" in g:
        raise GenomeError(f"{g['id']} is not an ambient genome (a retired chip genome?)")
    g["kind"] = KIND
    g["seed"] = int(g.get("seed", 1)) & 0x7FFFFFFF
    for sec, genes in SCHEMA.items():
        got = g.get(sec) or {}
        if not isinstance(got, dict):
            raise GenomeError(f"[{sec}] is not a table")
        out = {}
        for name, spec in genes.items():
            if name in QUORUM and name not in got:
                out[name] = quorum_start(g["id"], sec, name)
                continue
            out[name] = _gene(spec, got.get(name, DEFAULTS[sec][name]), f"{sec}.{name}", rep)
        g[sec] = out
    if "source" in g:                    # the pad's sound source (7 Dec, evo/sources.py): absent = the original wash
        from .sources import SourceError, validate_source
        try:
            src = validate_source(g["source"], rep)
        except SourceError as e:
            raise GenomeError(str(e)) from None
        if src is None:
            g.pop("source")
        else:
            g["source"] = src
    if "synth" in g:                     # a synth dream's recipe played as a bed (7 Dec, evo/synth_gene.py): absent = none
        from .synth_gene import SynthGeneError, validate_synth
        try:
            syn = validate_synth(g["synth"], rep)
        except SynthGeneError as e:
            raise GenomeError(str(e)) from None
        if syn is None:
            g.pop("synth")
        else:
            g["synth"] = syn
    if sum(g[c]["level"] for c in COMPONENTS) + g["texture"]["field_level"] + (g.get("synth") or {}).get("level", 0.0) <= 0.02:
        raise GenomeError("silent: every component's level is 0")
    for k in list(g):
        if k not in SCHEMA and k not in ("id", "kind", "seed", "generation", "parents", "about", "family", "source", "synth"):
            g.pop(k)
            rep.append(f"dropped unknown {k}")
    return g, rep


def descriptor(g: dict) -> list:
    """Where a genome sits among genomes (each axis about 0-1), from its genes: for distances and
    families, without a listen."""
    d, p, t, a, s = g["drone"], g["pad"], g["texture"], g["accents"], g["space"]
    return [d["level"] / 0.6, p["level"] / 0.6, p["bright"], t["level"] / 0.6, t["grain_ms"] / 400.0,
            t["density_hz"] / 60.0, float(t["reverse"]), t["shimmer"] / 1.2, a["level"] / 0.6, a["per_min"] / 12.0,
            s["reverb_s"] / 16.0, (math.log2(g["tuning"]["root_hz"] / 36.0)) / 1.2]


def part_distance(ga: dict, gb: dict, part: str) -> float:
    """How different two genomes' versions of one part are, 0 (the same genes) to 1, the mean over
    that part's genes: a number by its share of the gene's range, a choice or a name 0 or 1."""
    diffs = []
    for gene, spec in SCHEMA[part].items():
        x = ga.get(part, {}).get(gene, DEFAULTS[part][gene])
        y = gb.get(part, {}).get(gene, DEFAULTS[part][gene])
        if spec[0] in ("f", "i"):
            diffs.append(min(1.0, abs(float(x) - float(y)) / (spec[2] - spec[1])))
        elif spec[0] == "pair":
            diffs.append(min(1.0, sum(abs(float(u) - float(v)) for u, v in zip(x, y)) / 2 / (spec[2] - spec[1])))
        elif spec[0] == "band":
            diffs.append(min(1.0, sum(abs(math.log2(max(u, 1.0) / max(v, 1.0))) for u, v in zip(x, y)) / 2
                             / math.log2(spec[2] / spec[1])))
        elif spec[0] == "ratios":
            diffs.append(0.0 if [float(u) for u in x] == [float(v) for v in y] else 1.0)
        else:
            diffs.append(0.0 if x == y else 1.0)
    return sum(diffs) / len(diffs)


def describe(g: dict) -> str:
    """One line: what kind of soundscape this is."""
    t, p, x, a = g.get("tuning", {}), g.get("pad", {}), g.get("texture", {}), g.get("accents", {})
    field = f" + {x.get('field')} bed" if x.get("field") and x.get("field_level", 0) > 0 else ""
    if g.get("synth"):
        field += " + synth dream bed"
    return (f"{g['id']} gen {g.get('generation', 0)}: {t.get('mode')} on {t.get('root_hz', 0):.0f} Hz; "
            f"{p.get('wave')} pad ({p.get('colour')}), {'reversed ' if x.get('reverse') else ''}clouds{field}, "
            f"{a.get('timbre')} accents {a.get('per_min', 0):.1f}/min; {g.get('space', {}).get('reverb_s', 0):.0f} s room")
