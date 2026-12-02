"""Genomes: a piece as data.

A genome is a plain TOML file (evo/genomes/<id>.toml). It describes layers
(voice + pattern + pitch + level + pan), a tuning, structure rules (cuts,
breathing, drift), the self-regulation (targets, effectors, regulators,
disturbances) and a seed. organism.py turns any VALID genome into a playable
piece. validate() is the gate: nothing plays until it has passed, and numeric
values are clamped into the permanent limits (which evolution can never widen).
"""
from __future__ import annotations

import copy
import json
import math
import tomllib
from pathlib import Path

from ..cyber.effectors import EffectorSpec
from ..cyber.sensors import SENSORS

VOICES = ("click", "noise", "blip", "train", "drone", "kick", "bass", "arp")
CHIP_VOICES = {"kick": "triangle", "bass": "pulse", "arp": "pulse"}   # role -> default wave
CHIP_WAVES = ("pulse", "square", "saw", "triangle", "noise")
PATTERNS = ("euclid", "prob", "bits", "ca", "every", "primes", "logistic")
TUNINGS = ("just", "equal", "harmonic", "inharmonic")
PANS = ("alternate", "random", "spread", "centre")
DISTURBANCE_KINDS = ("burst", "register", "silence", "kick")

# Effectors a genome may declare: name -> (absolute min, absolute max, absolute max rate/s)
EFFECTOR_VOCAB = {
    "activity": (0.0, 1.5, 0.2),       # scales how often layers fire
    "length": (0.25, 4.0, 0.5),        # scales sound lengths
    "register": (-12.0, 12.0, 3.0),    # semitones, pitched voices
    "breath_rest": (0.05, 0.8, 0.05),  # share of each breath the drones rest
    "voices": (1.0, 6.0, 0.3),         # how many drone voices sound
    "partials": (0.25, 4.0, 0.5),      # scales the partial count of chip voices (additive brightness)
    "cutoff": (300.0, 20000.0, 2000.0),
    "delay_mix": (0.0, 0.7, 0.1),
    "delay_feedback": (0.0, 0.85, 0.1),
    "delay_time": (0.05, 1.5, 0.05),
    "bpm": (30.0, 220.0, 6.0),
}
LIMITS = {
    "bpm": (30.0, 220.0), "steps": (4, 32), "layers": (1, 8), "level": (0.0, 0.6),
    "hz": (25.0, 17500.0), "length_ms": (0.5, 2000.0), "root_hz": (30.0, 2000.0),
    "disturbances_per_minute": (0.0, 20.0), "ultrastable_after": (5.0, 300.0),
    "kp": (0.0, 10.0), "ki": (0.0, 2.0), "cut_per_bar": (0.0, 0.5), "drift_cents": (0.0, 50.0),
    "rate_hz": (0.5, 400.0), "tolerance": (0.01, 0.4),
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


def validate(genome: dict) -> tuple[dict, list[str]]:
    """Check a genome against the permanent limits. Returns (repaired copy, repairs).
    Raises GenomeError when it cannot be made playable."""
    g = copy.deepcopy(genome)
    rep: list[str] = []
    if not isinstance(g.get("id", ""), str) or not g.get("id"):
        raise GenomeError("missing id")
    g["seed"] = int(g.get("seed", 1)) & 0x7FFFFFFF
    g["bpm"] = _clamp(g.get("bpm", 100), *LIMITS["bpm"], "bpm", rep)
    g["steps"] = int(_clamp(g.get("steps", 16), *LIMITS["steps"], "steps", rep))
    t = g.setdefault("tuning", {})
    if t.get("system", "just") not in TUNINGS:
        raise GenomeError(f"unknown tuning {t.get('system')!r}")
    t["root_hz"] = _clamp(t.get("root_hz", 220.0), *LIMITS["root_hz"], "tuning.root_hz", rep)
    ratios = t.get("ratios") or [1.0, 1.25, 1.5]
    t["ratios"] = [_clamp(r, 0.125, 16.0, "tuning ratio", rep) for r in ratios][:12]
    t["stretch"] = _clamp(t.get("stretch", 1.0), 0.8, 1.3, "tuning.stretch", rep)
    layers = g.get("layer") or []
    if not (LIMITS["layers"][0] <= len(layers) <= LIMITS["layers"][1]):
        raise GenomeError(f"{len(layers)} layers (allowed {LIMITS['layers'][0]}-{LIMITS['layers'][1]})")
    names = set()
    for i, L in enumerate(layers):
        nm = str(L.get("name", f"l{i}"))[:16]
        if not nm.replace("_", "").isalnum() or nm in names or nm == "disturbance":
            raise GenomeError(f"bad or duplicate layer name {nm!r}")
        names.add(nm)
        L["name"] = nm
        if L.get("voice") not in VOICES:
            raise GenomeError(f"layer {nm}: unknown voice {L.get('voice')!r}")
        L["level"] = _clamp(L.get("level", 0.2), *LIMITS["level"], f"{nm}.level", rep)
        pan = L.get("pan", 0.0)
        if isinstance(pan, str):
            if pan not in PANS:
                raise GenomeError(f"layer {nm}: unknown pan {pan!r}")
        else:
            L["pan"] = _clamp(pan, -1.0, 1.0, f"{nm}.pan", rep)
        L["length_ms"] = _clamp(L.get("length_ms", 20.0), *LIMITS["length_ms"], f"{nm}.length_ms", rep)
        L["octave"] = int(_clamp(L.get("octave", 0), -3, 5, f"{nm}.octave", rep))
        L["degrees"] = [int(d) % 12 for d in (L.get("degrees") or [0])][:8]
        if L.get("groove") and L["voice"] in ("click", "noise", "blip"):
            gr = L["groove"]
            L["groove"] = {"accent": _clamp(gr.get("accent", 0.0), 0.0, 1.0, f"{nm}.groove.accent", rep),
                           "roll": _clamp(gr.get("roll", 0.0), 0.0, 0.6, f"{nm}.groove.roll", rep),
                           "roll_n": int(_clamp(gr.get("roll_n", 2), 2, 6, f"{nm}.groove.roll_n", rep))}
        else:
            L.pop("groove", None)
        if L["voice"] == "train":
            L["rate_hz"] = _clamp(L.get("rate_hz", 60.0), *LIMITS["rate_hz"], f"{nm}.rate_hz", rep)
        if L["voice"] in CHIP_VOICES:
            if L.get("wave", CHIP_VOICES[L["voice"]]) not in CHIP_WAVES:
                raise GenomeError(f"layer {nm}: unknown wave {L.get('wave')!r}")
            L["wave"] = L.get("wave", CHIP_VOICES[L["voice"]])
            L["duty"] = _clamp(L.get("duty", 0.25), 0.05, 0.5, f"{nm}.duty", rep)
            L["partials"] = int(_clamp(L.get("partials", 12), 1, 64, f"{nm}.partials", rep))
        if L["voice"] == "noise" and L.get("band"):
            b = L["band"]
            lo = _clamp(b[0], 30.0, 18000.0, f"{nm}.band", rep)
            hi = _clamp(b[1], lo * 1.2, 20000.0, f"{nm}.band", rep)
            L["band"] = [round(lo), round(hi)]
        pat = L.get("pattern") or {"kind": "prob", "p": 0.25}
        if L["voice"] != "drone":
            if pat.get("kind") not in PATTERNS:
                raise GenomeError(f"layer {nm}: unknown pattern {pat.get('kind')!r}")
            k = pat["kind"]
            if k == "euclid":
                pat["n"] = int(_clamp(pat.get("n", 16), 1, 32, f"{nm}.n", rep))
                pat["k"] = int(_clamp(pat.get("k", 4), 0, pat["n"], f"{nm}.k", rep))
                pat["rotate"] = int(pat.get("rotate", 0)) % max(1, pat["n"])
            elif k == "prob":
                pat["p"] = _clamp(pat.get("p", 0.25), 0.0, 1.0, f"{nm}.p", rep)
            elif k == "bits":
                txt = str(pat.get("text", "sonic"))
                if not txt or any(ord(c) > 127 for c in txt):
                    raise GenomeError(f"layer {nm}: bits text must be ASCII")
                pat["text"] = txt[:64]
            elif k == "ca":
                pat["rule"] = int(_clamp(pat.get("rule", 30), 0, 255, f"{nm}.rule", rep))
                pat["offset"] = int(pat.get("offset", 0)) % 64
            elif k == "every":
                pat["n"] = int(_clamp(pat.get("n", 4), 1, 64, f"{nm}.n", rep))
                pat["offset"] = int(pat.get("offset", 0)) % pat["n"]
            elif k == "primes":
                ps = [int(_clamp(x, 2, 97, f"{nm}.primes", rep)) for x in (pat.get("of") or [2, 3])][:6]
                pat["of"] = ps
            elif k == "logistic":
                pat["r"] = _clamp(pat.get("r", 3.7), 2.5, 4.0, f"{nm}.r", rep)
                pat["threshold"] = _clamp(pat.get("threshold", 0.6), 0.05, 0.95, f"{nm}.threshold", rep)
            L["pattern"] = pat
    form = g.get("form") or {}
    secs = []
    for j, sec in enumerate((form.get("sections") or [])[:8]):
        sec = dict(sec)
        sec["name"] = str(sec.get("name", f"s{j}"))[:12]
        sec["bars"] = int(_clamp(sec.get("bars", 4), 1, 32, "form.bars", rep))
        sec["energy"] = _clamp(sec.get("energy", 1.0), 0.0, 2.0, "form.energy", rep)
        sec["register"] = _clamp(sec.get("register", 0.0), -12.0, 12.0, "form.register", rep)
        sec["rest"] = bool(sec.get("rest", False))
        sec["layers"] = [n for n in (sec.get("layers") or []) if n in names]
        sec["targets"] = {k: _clamp(v, -0.3, 0.3, "form.target shift", rep)
                          for k, v in (sec.get("targets") or {}).items() if k in SENSORS}
        secs.append(sec)
    g["form"] = {"sections": secs} if len(secs) >= 2 else {"sections": []}
    s = g.setdefault("structure", {})
    s["cut_per_bar"] = _clamp(s.get("cut_per_bar", 0.0), *LIMITS["cut_per_bar"], "structure.cut_per_bar", rep)
    cs = s.get("cut_steps") or [1, 4]
    s["cut_steps"] = [int(_clamp(cs[0], 1, 32, "cut_steps", rep)), int(_clamp(cs[-1], 1, 32, "cut_steps", rep))]
    s["breath_bars"] = int(_clamp(s.get("breath_bars", 2), 0, 16, "structure.breath_bars", rep))
    s["drift_cents"] = _clamp(s.get("drift_cents", 0.0), *LIMITS["drift_cents"], "structure.drift_cents", rep)
    c = g.setdefault("cyber", {})
    effs = c.get("effectors", {}) or {}
    out_e = {}
    for name, v in effs.items():
        base = name.split(":", 1)[0]
        if name.startswith("gain:"):
            if name[5:] not in names:
                raise GenomeError(f"effector {name}: no such layer")
            lo_a, hi_a, rate_a = 0.0, 1.0, 1.0
        elif base in EFFECTOR_VOCAB:
            lo_a, hi_a, rate_a = EFFECTOR_VOCAB[base]
        else:
            raise GenomeError(f"unknown effector {name!r}")
        d, lo, hi, rate = (list(v) + [None] * 4)[:4]
        lo = _clamp(lo if lo is not None else lo_a, lo_a, hi_a, f"{name}.min", rep)
        hi = _clamp(hi if hi is not None else hi_a, lo, hi_a, f"{name}.max", rep)
        rate = _clamp(rate if rate is not None else rate_a, 0.0, rate_a, f"{name}.rate", rep)
        d = _clamp(d if d is not None else (lo + hi) / 2, lo, hi, f"{name}.default", rep)
        spec = EffectorSpec.make(name, d, lo, hi, rate)     # and the engine's absolute limits
        out_e[name] = [spec.default, spec.lo, spec.hi, spec.rate]
    c["effectors"] = out_e
    tg = {}
    valid_sensors = set(SENSORS) | {f"{n}.{s_}" for n in names for s_ in SENSORS}
    for name, v in (c.get("targets", {}) or {}).items():
        if name not in valid_sensors:
            raise GenomeError(f"unknown sensor {name!r}")
        tg[name] = [_clamp(v[0], 0.0, 1.0, f"target {name}", rep), _clamp(v[1], *LIMITS["tolerance"], f"tolerance {name}", rep)]
    c["targets"] = tg
    regs = []
    for r in c.get("regulators", []) or []:
        sensor, eff = str(r[0]), str(r[1])
        if sensor not in tg:
            raise GenomeError(f"regulator for {sensor!r} has no target")
        if eff not in out_e:
            raise GenomeError(f"regulator drives unknown effector {eff!r}")
        direction = 1.0 if float(r[2]) >= 0 else -1.0
        regs.append([sensor, eff, direction, _clamp(r[3], *LIMITS["kp"], "kp", rep), _clamp(r[4], *LIMITS["ki"], "ki", rep)])
    c["regulators"] = regs
    c["ultrastable_after"] = _clamp(c.get("ultrastable_after", 25.0), *LIMITS["ultrastable_after"], "ultrastable_after", rep)
    c["disturbances_per_minute"] = _clamp(c.get("disturbances_per_minute", 1.0), *LIMITS["disturbances_per_minute"],
                                          "disturbances_per_minute", rep)
    kinds = [k for k in (c.get("disturbance_kinds") or list(DISTURBANCE_KINDS)) if k in DISTURBANCE_KINDS]
    c["disturbance_kinds"] = kinds or ["kick"]
    sm = {}
    for k, v in (c.get("smoothing", {}) or {}).items():
        if k in SENSORS:
            sm[k] = _clamp(v, 0.1, 20.0, f"smoothing {k}", rep)
    c["smoothing"] = sm
    mem = {}
    for k, v in list((c.get("memory") or {}).items())[:80]:
        parts = str(k).split("|")
        if len(parts) == 3 and parts[0] in valid_sensors and parts[2] in ("+1", "-1"):
            s_, n_ = int(max(0, v[0])), int(max(0, v[1]))
            mem[str(k)] = [min(s_, n_), min(n_, 400)]
    c["memory"] = mem
    c["target_drift"] = _clamp(c.get("target_drift", 0.0), 0.0, 0.15, "target_drift", rep)
    c["target_drift_period"] = _clamp(c.get("target_drift_period", 60.0), 10.0, 600.0, "target_drift_period", rep)
    if c.get("rupture", "none") not in ("none", "cut", "revoice", "throw"):
        raise GenomeError(f"unknown rupture {c.get('rupture')!r}")
    if c.get("rupture", "none") == "none" and c.get("targets"):
        # every rewiring is heard: an organism chooses how (and how strongly), not whether
        c["rupture"] = ("cut", "revoice", "throw")[int(g.get("seed", 0)) % 3]
        rep.append(f"rupture none -> {c['rupture']} (adaptation is always audible)")
    c["rupture"] = c.get("rupture", "none")
    c["rupture_strength"] = _clamp(c.get("rupture_strength", 0.5), 0.2, 1.0, "rupture_strength", rep)
    return g, rep


def describe(g: dict) -> str:
    """One line: what kind of organism this is."""
    voices = ", ".join(f"{L['name']}:{L['voice']}" + (f"/{L['pattern']['kind']}" if L.get("pattern") and L["voice"] != "drone" else "")
                       for L in g.get("layer", []))
    t = g.get("tuning", {})
    return (f"{g['id']} gen {g.get('generation', 0)}: {g.get('bpm', 0):g} bpm, {t.get('system')} on "
            f"{t.get('root_hz', 0):.0f} Hz; {voices}; targets {', '.join(g.get('cyber', {}).get('targets', {}))}")
