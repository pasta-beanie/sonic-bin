"""A synth dream as genes (7 Dec, option 2): a genome may carry a [synth] table, the recipe of one of
Dreaming Ears' synth dreams (sonic_bin/dreaming/synth.py) and a level. The organism renders the recipe
once (cached by its contents) and plays it as a looped bed beside the texture's clouds.

  [synth]
  level = 0.25                 # 0-0.6, like every part's level
  spec = { kind = "synth", seed = 7, seconds = 16, voices = [ ... ], space = { ... } }

A genome with no [synth] table plays exactly as before (validate() leaves it without one), so the
population as bred today is untouched. Mutation (only in a genome that carries one): one number of the
recipe moves a small step inside synth.py's own ranges, a glide's one end, a count by one, or the seed
changes, or the level moves; every result is checked again by synth.validate(), and a step it refuses is
not taken. Crossover: [synth] travels with [texture] (it plays on the texture's bed layer).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "renders" / ".synth-cache"          # renders/ is git-ignored
LEVEL = (0.0, 0.6)
MIN_SECONDS = 4.0
STEP = 0.12                                         # a nudge: this share of a range (or of its octaves)
SEED_SHARE, LEVEL_SHARE = 0.1, 0.15                 # of synth mutations: a new seed, the level
_BUFS: dict = {}


class SynthGeneError(ValueError):
    pass


def validate_synth(tab, rep: list) -> dict | None:
    """A [synth] table checked: the level clamped, the recipe passed by synth.validate() (a recipe it
    refuses is an error: an organism can't play half a recipe). None when there is no table."""
    from ..dreaming import synth
    if tab is None:
        return None
    if not isinstance(tab, dict) or not isinstance(tab.get("spec"), dict):
        raise SynthGeneError("[synth] needs a spec (a synth dream's recipe)")
    try:
        lv = float(tab.get("level", 0.25))
    except (TypeError, ValueError):
        raise SynthGeneError("synth.level is not a number")
    if not math.isfinite(lv):
        raise SynthGeneError("synth.level is not finite")
    y = min(LEVEL[1], max(LEVEL[0], lv))
    if y != lv:
        rep.append(f"synth.level {lv:g} -> {y:g}")
    spec = copy.deepcopy(tab["spec"])
    if spec.get("kind") != "synth":
        raise SynthGeneError("synth.spec is not a synth dream's recipe (kind = \"synth\")")
    try:
        synth.validate(spec)
    except synth.SpecError as e:
        raise SynthGeneError(f"synth.spec: {e}") from None
    if float(spec["seconds"]) < MIN_SECONDS:
        raise SynthGeneError(f"synth.spec: at least {MIN_SECONDS:g} s to loop")
    for k in tab:
        if k not in ("level", "spec"):
            rep.append(f"dropped synth.{k}")
    return {"level": round(y, 6), "spec": spec}


# ---------- mutation ----------

def _rule(table: dict, kind: str | None, key: str):
    rules = table[kind] if kind is not None else table
    return rules.get(key)


def _leaves(spec: dict) -> list[tuple[list, str, tuple]]:
    """Every number in the recipe that may move: (the dict holding it, its key, its (lo, hi) range)."""
    from ..dreaming import synth
    out = []

    def add(d, table, kind=None):
        for k, v in d.items():
            r = _rule(table, kind, k) if k != "type" else None
            if isinstance(r, tuple) and len(r) == 2 and all(isinstance(x, (int, float)) for x in r):
                if isinstance(v, (int, float)) and not isinstance(v, bool) or isinstance(v, list) and len(v) == 2:
                    out.append((d, k, r))

    for v in spec["voices"]:
        add(v["source"], synth.SOURCES, v["source"]["type"])
        for st in v.get("body", []):
            add(st, synth.BODIES, st["type"])
        add(v["time"], synth.TIMES, v["time"]["type"])
        add(v, synth.VOICE)
    add(spec.get("space", {}), synth.SPACE)
    return out


def _step(x: float, lo: float, hi: float, whole: bool, rng) -> float:
    if whole:
        return float(min(hi, max(lo, round(x) + int(rng.choice((-1, 1))))))
    if lo > 0 and hi / lo > 20:                                # hz, seconds, rates: a step in octaves
        y = x * 2 ** (rng.normal(0.0, STEP) * math.log2(hi / lo))
    else:
        y = x + rng.normal(0.0, STEP) * (hi - lo)
    return float(min(hi, max(lo, y)))


def mutate_synth(g: dict, rng, tries: int = 6) -> str | None:
    """One change to the genome's synth dream, in place. Returns what changed, or None."""
    from ..dreaming import synth
    tab = g.get("synth")
    if not tab:
        return None
    u = rng.random()
    if u < SEED_SHARE:
        old = tab["spec"]["seed"]
        tab["spec"]["seed"] = int(rng.integers(1, 2 ** 31 - 1))
        return f"synth.seed {old} -> {tab['spec']['seed']}"
    if u < SEED_SHARE + LEVEL_SHARE:
        old = tab["level"]
        tab["level"] = float(min(LEVEL[1], max(LEVEL[0], old + rng.normal(0.0, STEP) * (LEVEL[1] - LEVEL[0]))))
        return f"synth.level {old:.3g} -> {tab['level']:.3g}"
    for _ in range(tries):
        trial = copy.deepcopy(tab["spec"])
        leaves = _leaves(trial)
        if not leaves:
            return None
        d, k, (lo, hi) = leaves[int(rng.integers(len(leaves)))]
        whole = k in synth.INT_KEYS
        old = d[k]
        if isinstance(old, list):                              # a glide: one end moves
            i = int(rng.integers(2))
            d[k] = list(old)
            d[k][i] = _step(float(old[i]), lo, hi, whole, rng)
        else:
            d[k] = _step(float(old), lo, hi, whole, rng)
            if whole:
                d[k] = int(d[k])
        try:
            synth.validate(trial)
        except synth.SpecError:
            continue                                           # a step the recipe can't take: try another
        tab["spec"] = trial
        return f"synth {k} {_fmt(old)} -> {_fmt(d[k])}"
    return None


def _fmt(v) -> str:
    return "-".join(f"{float(x):.3g}" for x in v) if isinstance(v, list) else f"{float(v):.3g}"


# ---------- sound ----------

def key(spec: dict) -> str:
    return hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]


def buffer(spec: dict, sr: int = 48000) -> np.ndarray | None:
    """The recipe rendered once as (n, 2) float32, levelled like a field recording (RMS about -16 dBFS,
    its peaks under 0.9), cached on disk by its contents. Call while a piece is built, never on the
    audio thread. None if it can't be rendered (the bed is then silent, like a missing recording)."""
    from ..dreaming import synth
    k = (key(spec), sr)
    if k in _BUFS:
        return _BUFS[k]
    path = CACHE / f"{k[0]}_{sr}.npy"
    buf = None
    try:
        buf = np.load(path)
    except (OSError, ValueError):
        try:
            x = synth.render(spec)
            if sr != synth.SR:
                from scipy.signal import resample_poly
                g = math.gcd(sr, synth.SR)
                x = resample_poly(x, sr // g, synth.SR // g, axis=0)
            x = x - x.mean(axis=0)
            rms, peak = float(np.sqrt((x ** 2).mean())), float(np.abs(x).max())
            if peak > 1e-6:
                buf = (x * min(1.0 / max(1e-6, rms * 6.0), 0.9 / peak)).astype(np.float32)
                CACHE.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp.npy")
                np.save(tmp, buf)
                tmp.replace(path)
        except (synth.SpecError, ValueError, OSError):
            buf = None
    _BUFS[k] = buf
    return buf


def describe(g: dict) -> str:
    tab = g.get("synth")
    if not tab:
        return ""
    s = tab["spec"]
    kinds = ", ".join(f"{v['source']['type']}{'+' + '+'.join(b['type'] for b in v.get('body', [])) if v.get('body') else ''}"
                      for v in s["voices"])
    return f"synth dream bed ({kinds}; {float(s['seconds']):g} s loop, level {tab['level']:.2f})"


def distance(ga: dict, gb: dict) -> float:
    """0 (the same dream, or neither has one) .. 1 (one has a dream, the other not, or different recipes)."""
    a, b = ga.get("synth"), gb.get("synth")
    if not a and not b:
        return 0.0
    if not a or not b:
        return 1.0
    return 0.0 if key(a["spec"]) == key(b["spec"]) else 1.0
