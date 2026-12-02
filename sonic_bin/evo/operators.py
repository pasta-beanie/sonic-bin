"""Variation: mutation and crossover. Every result goes back through validate()."""
from __future__ import annotations

import copy

import numpy as np

from ..cyber.sensors import SENSORS
from .genome import EFFECTOR_VOCAB, GenomeError, validate

JUST_SCALES = [
    [1.0, 1.125, 1.25, 1.5, 1.666667],           # major pentatonic
    [1.0, 1.2, 1.5, 1.8],                          # minor-ish
    [1.0, 1.25, 1.5, 1.875, 2.25],                 # major 7 + 9
    [1.0, 1.142857, 1.285714, 1.5, 1.714286],      # septimal
    [1.0, 1.0625, 1.125, 1.5, 1.6875],             # 17-limit cluster
    [1.0, 1.006, 1.5, 1.509],                      # beating pairs
    [1.0, 1.333333, 1.5, 2.0],                     # open fourths and fifths
]
TEXTS = ["feedback", "loop", "ashby", "homeostat", "signal", "noise", "001101", "cybernetic", "error", "drift"]


def _r(rng, lo, hi):
    return float(rng.uniform(lo, hi))


def random_pattern(rng) -> dict:
    k = rng.choice(["euclid", "prob", "bits", "ca", "every", "primes", "logistic"])
    if k == "euclid":
        n = int(rng.choice([8, 12, 16, 16, 32]))
        return {"kind": "euclid", "k": int(rng.integers(1, max(2, n // 2))), "n": n, "rotate": int(rng.integers(n))}
    if k == "prob":
        return {"kind": "prob", "p": round(_r(rng, 0.03, 0.4), 3)}
    if k == "bits":
        return {"kind": "bits", "text": str(rng.choice(TEXTS))}
    if k == "ca":
        return {"kind": "ca", "rule": int(rng.choice([30, 90, 110, 45, 73, 22, 126])), "offset": int(rng.integers(16))}
    if k == "every":
        n = int(rng.choice([2, 3, 4, 6, 8, 12, 16]))
        return {"kind": "every", "n": n, "offset": int(rng.integers(n))}
    if k == "primes":
        return {"kind": "primes", "of": sorted(set(int(x) for x in rng.choice([2, 3, 5, 7, 11, 13], int(rng.integers(1, 4)))))}
    # half the time: a periodic window of the logistic map (journal experiment 3: the
    # period-3 window at r ~ 3.83 scored best, acting like a polymeter against the bar)
    windows = [3.5, 3.5441, 3.6275, 3.7389, 3.8284]          # periods 4, 8, 6, 5, 3
    r = float(rng.choice(windows)) if rng.random() < 0.5 else round(_r(rng, 3.4, 3.95), 3)
    return {"kind": "logistic", "r": r, "threshold": round(_r(rng, 0.5, 0.9), 3)}


def random_layer(rng, name: str, voice: str | None = None) -> dict:
    voice = voice or str(rng.choice(["click", "click", "noise", "blip", "blip", "train", "drone", "kick", "bass", "arp"]))
    L = {"name": name, "voice": voice}
    if voice != "drone":
        L["pattern"] = random_pattern(rng)
    if voice == "click":
        L.update(level=round(_r(rng, 0.15, 0.4), 3), pan=str(rng.choice(["alternate", "random", "spread"])))
    elif voice == "noise":
        L.update(level=round(_r(rng, 0.08, 0.25), 3), length_ms=round(_r(rng, 1, 20), 2), pan="random")
        if rng.random() < 0.5:
            lo = _r(rng, 500, 6000)
            L["band"] = [round(lo), round(lo * _r(rng, 1.5, 4))]
    elif voice == "blip":
        L.update(level=round(_r(rng, 0.05, 0.2), 3), length_ms=round(_r(rng, 8, 120), 1), octave=int(rng.integers(-2, 5)),
                 degrees=[int(x) for x in rng.integers(0, 6, int(rng.integers(1, 5)))], pan="spread")
    elif voice == "kick":
        # chip layers start quiet so they don't swamp their host's balance; evolution can turn them up
        L.update(level=round(_r(rng, 0.08, 0.16), 3), length_ms=round(_r(rng, 120, 300), 1), octave=-2, degrees=[0],
                 pattern={"kind": "euclid", "k": int(rng.choice([2, 3, 4])), "n": 16, "rotate": 0}, partials=int(rng.integers(3, 9)))
    elif voice in ("bass", "arp"):
        bass = voice == "bass"
        L.update(level=round(_r(rng, 0.05, 0.1) if bass else _r(rng, 0.03, 0.06), 3),
                 length_ms=round(_r(rng, 80, 300) if bass else _r(rng, 40, 140), 1),
                 octave=int(rng.integers(-2, 0)) if bass else int(rng.integers(1, 3)),
                 degrees=[int(x) for x in rng.integers(0, 6, int(rng.integers(2, 6)))], pan="centre" if bass else "spread",
                 wave=str(rng.choice(["pulse", "square", "saw", "triangle"])), duty=float(rng.choice([0.125, 0.25, 0.5])),
                 partials=int(rng.integers(4, 33)))
    elif voice == "train":
        L.update(level=round(_r(rng, 0.05, 0.15), 3), length_ms=round(_r(rng, 30, 300), 1),
                 rate_hz=round(_r(rng, 20, 250), 1), pan="random")
    else:
        L.update(level=round(_r(rng, 0.02, 0.06), 3), degrees=sorted(set(int(x) for x in rng.integers(0, 6, int(rng.integers(1, 5))))),
                 octave=int(rng.integers(-1, 2)))
    return L


def _fresh_name(g, base="l"):
    names = {L["name"] for L in g["layer"]}
    i = 0
    while f"{base}{i}" in names:
        i += 1
    return f"{base}{i}"


def _drop_layer_refs(g, name):
    c = g["cyber"]
    c["effectors"].pop(f"gain:{name}", None)
    c["targets"] = {k: v for k, v in c["targets"].items() if not k.startswith(name + ".")}
    c["regulators"] = [r for r in c["regulators"] if r[0] in c["targets"] and r[1] in c["effectors"]]


# --- mutation operators: each changes g in place and returns a description ---------------
def op_drift(g, rng):
    what = []
    for _ in range(int(rng.integers(1, 4))):
        roll = rng.random()
        if roll < 0.12:
            g["bpm"] = round(g["bpm"] * _r(rng, 0.92, 1.08), 2)
            what.append(f"bpm -> {g['bpm']:g}")
        elif roll < 0.22:
            g["tuning"]["root_hz"] = round(g["tuning"]["root_hz"] * 2 ** (int(rng.integers(-7, 8)) / 12), 2)
            what.append(f"root -> {g['tuning']['root_hz']:g} Hz")
        elif roll < 0.6:
            L = g["layer"][int(rng.integers(len(g["layer"])))]
            keys = ["level", "length_ms", "octave", "pattern", "pan"]
            if "wave" in L:
                keys += ["wave", "duty", "partials"]
            key = str(rng.choice(keys))
            if key == "wave":
                L["wave"] = str(rng.choice(["pulse", "square", "saw", "triangle", "noise"]))
            elif key == "duty":
                L["duty"] = float(rng.choice([0.125, 0.25, 0.5]))
            elif key == "partials":
                L["partials"] = int(round(L["partials"] * _r(rng, 0.5, 2.0)))
            elif key == "level":
                L["level"] = round(L.get("level", 0.2) * _r(rng, 0.7, 1.4), 4)
            elif key == "length_ms":
                L["length_ms"] = round(L.get("length_ms", 20) * _r(rng, 0.5, 2.0), 2)
            elif key == "octave":
                L["octave"] = int(L.get("octave", 0) + rng.choice([-1, 1]))
            elif key == "pan":
                L["pan"] = str(rng.choice(["alternate", "random", "spread", "centre"]))
            elif L.get("pattern"):
                p = L["pattern"]
                if p["kind"] == "euclid":
                    p["k"] = int(p["k"] + rng.choice([-1, 1]))
                    p["rotate"] = int(p.get("rotate", 0) + rng.choice([-1, 1]))
                elif p["kind"] == "prob":
                    p["p"] = round(p["p"] * _r(rng, 0.6, 1.6), 4)
                elif p["kind"] == "ca":
                    p["rule"] = int(p["rule"] ^ (1 << int(rng.integers(8))))
                elif p["kind"] == "every":
                    p["n"] = int(p["n"] + rng.choice([-1, 1]))
                elif p["kind"] == "logistic":
                    p["r"] = round(p["r"] + _r(rng, -0.06, 0.06), 4)
                    p["threshold"] = round(p["threshold"] + _r(rng, -0.05, 0.05), 4)
                elif p["kind"] == "bits":
                    p["text"] = str(rng.choice(TEXTS))
                elif p["kind"] == "primes":
                    p["of"] = sorted(set(p["of"]) ^ {int(rng.choice([2, 3, 5, 7, 11, 13]))}) or [3]
            what.append(f"{L['name']}.{key}")
        elif roll < 0.75:
            s = g["structure"]
            key = str(rng.choice(["cut_per_bar", "breath_bars", "drift_cents"]))
            if key == "breath_bars":
                s[key] = int(s.get(key, 2) + rng.choice([-1, 1]))
            else:
                s[key] = round(s.get(key, 0) + _r(rng, -0.03, 0.03) * (100 if key == "drift_cents" else 1), 4)
            what.append(f"structure.{key}")
        elif roll < 0.82:
            c = g["cyber"]
            key = str(rng.choice(["rupture", "rupture_strength", "target_drift"]))
            if key == "rupture":
                c["rupture"] = str(rng.choice(["cut", "revoice", "throw"]))
            elif key == "rupture_strength":
                c["rupture_strength"] = round(c.get("rupture_strength", 0.5) + _r(rng, -0.2, 0.2), 4)
            else:
                c["target_drift"] = round(c.get("target_drift", 0.0) + _r(rng, -0.03, 0.05), 4)
            what.append(f"cyber.{key}")
        else:
            c = g["cyber"]
            if c["targets"] and rng.random() < 0.5:
                k = str(rng.choice(sorted(c["targets"])))
                c["targets"][k][0] = round(c["targets"][k][0] + _r(rng, -0.06, 0.06), 4)
                what.append(f"target {k}")
            elif c["regulators"]:
                r = c["regulators"][int(rng.integers(len(c["regulators"])))]
                r[3] = round(r[3] * _r(rng, 0.7, 1.4), 4)
                r[4] = round(r[4] * _r(rng, 0.7, 1.4), 4)
                what.append(f"gains {r[0]}->{r[1]}")
    return "drift " + ", ".join(what)


def op_rewire(g, rng):
    c = g["cyber"]
    if not c["regulators"] or not c["effectors"]:
        return op_add_target(g, rng)
    r = c["regulators"][int(rng.integers(len(c["regulators"])))]
    roll = rng.random()
    if roll < 0.5:
        r[1] = str(rng.choice(sorted(c["effectors"])))
        return f"rewire {r[0]} -> {r[1]}"
    if roll < 0.75:
        r[2] = -r[2]
        return f"reverse {r[0]} -> {r[1]}"
    r[0] = str(rng.choice(sorted(c["targets"])))
    return f"rewire sensor {r[0]} -> {r[1]}"


def op_add_layer(g, rng):
    if len(g["layer"]) >= 7:
        return op_remove_layer(g, rng)
    L = random_layer(rng, _fresh_name(g))
    g["layer"].append(L)
    return f"add layer {L['name']} ({L['voice']})"


def op_remove_layer(g, rng):
    if len(g["layer"]) <= 1:
        return op_add_layer(g, rng)
    L = g["layer"].pop(int(rng.integers(len(g["layer"]))))
    _drop_layer_refs(g, L["name"])
    return f"remove layer {L['name']}"


def op_pattern(g, rng):
    cands = [L for L in g["layer"] if L["voice"] != "drone"]
    if not cands:
        return op_add_layer(g, rng)
    L = cands[int(rng.integers(len(cands)))]
    L["pattern"] = random_pattern(rng)
    return f"{L['name']} pattern -> {L['pattern']['kind']}"


def op_tuning(g, rng):
    t = g["tuning"]
    roll = rng.random()
    if roll < 0.6:
        t["system"] = "just"
        t["ratios"] = list(JUST_SCALES[int(rng.integers(len(JUST_SCALES)))])
    elif roll < 0.8:
        t["system"] = str(rng.choice(["equal", "harmonic"]))
    else:
        t["system"] = "inharmonic"
        t["stretch"] = round(_r(rng, 0.95, 1.15), 4)
    return f"tuning -> {t['system']}"


def op_add_target(g, rng):
    c = g["cyber"]
    free = [s for s in SENSORS if s not in c["targets"]]
    if not free or len(c["targets"]) >= 5:
        return op_remove_target(g, rng)
    s = str(rng.choice(free))
    c["targets"][s] = [round(_r(rng, 0.15, 0.7), 3), round(_r(rng, 0.04, 0.12), 3)]
    if not c["effectors"] or rng.random() < 0.4:
        e = str(rng.choice(sorted(set(EFFECTOR_VOCAB) - {"bpm"})))
        lo, hi, rate = EFFECTOR_VOCAB[e]
        c["effectors"].setdefault(e, [round((lo + hi) / 2, 4), lo, hi, rate * 0.5])
    e = str(rng.choice(sorted(c["effectors"])))
    c["regulators"].append([s, e, float(rng.choice([-1.0, 1.0])), round(_r(rng, 0.5, 2.0), 3), round(_r(rng, 0.03, 0.2), 3)])
    return f"add target {s} (via {e})"


def op_remove_target(g, rng):
    c = g["cyber"]
    if len(c["targets"]) <= 1:
        return op_add_target(g, rng)
    s = str(rng.choice(sorted(c["targets"])))
    del c["targets"][s]
    c["regulators"] = [r for r in c["regulators"] if r[0] != s]
    return f"remove target {s}"


def random_section(g, rng, name):
    names = [L["name"] for L in g["layer"]]
    k = int(rng.integers(1, len(names) + 1))
    sec = {"name": name, "bars": int(rng.choice([2, 4, 4, 8])), "energy": round(_r(rng, 0.3, 1.6), 3),
           "register": float(rng.choice([0, 0, -7, -5, 5, 7, 12])), "rest": bool(rng.random() < 0.15),
           "layers": [names[int(i)] for i in rng.choice(len(names), k, replace=False)] if rng.random() < 0.6 else []}
    if g["cyber"]["targets"] and rng.random() < 0.5:
        s = str(rng.choice(sorted(g["cyber"]["targets"])))
        sec["targets"] = {s: round(_r(rng, -0.15, 0.15), 3)}
    return sec


def op_form(g, rng):
    """Create or reshape the organism's form: sections, energy, register, which layers, rests, goals."""
    form = g.setdefault("form", {})
    secs = form.get("sections") or []
    if len(secs) < 2:
        n = int(rng.integers(2, 5))
        form["sections"] = [random_section(g, rng, "ABCDEFGH"[i]) for i in range(n)]
        if rng.random() < 0.5:                                 # a return: A B A'
            again = dict(form["sections"][0], name="A2")
            again["energy"] = round(again["energy"] * _r(rng, 0.8, 1.3), 3)
            form["sections"].append(again)
        return f"new form ({len(form['sections'])} sections)"
    roll = rng.random()
    i = int(rng.integers(len(secs)))
    if roll < 0.2 and len(secs) < 7:
        if rng.random() < 0.5:
            src = secs[int(rng.integers(len(secs)))]
            secs.append(dict(src, name=src["name"] + "'"))
            return f"form: return of {src['name']}"
        secs.insert(i, random_section(g, rng, f"S{len(secs)}"))
        return "form: new section"
    if roll < 0.3 and len(secs) > 2:
        secs.pop(i)
        return "form: drop a section"
    if roll < 0.4:
        j = int(rng.integers(len(secs)))
        secs[i], secs[j] = secs[j], secs[i]
        return "form: reorder"
    sec = secs[i]
    key = str(rng.choice(["bars", "energy", "register", "layers", "rest"]))
    if key == "bars":
        sec["bars"] = int(max(1, sec["bars"] + rng.choice([-2, -1, 1, 2, 4])))
    elif key == "energy":
        sec["energy"] = round(sec["energy"] * _r(rng, 0.6, 1.6), 3)
    elif key == "register":
        sec["register"] = float(sec.get("register", 0) + rng.choice([-7, -5, 5, 7]))
    elif key == "rest":
        sec["rest"] = not sec.get("rest", False)
    else:
        names = [L["name"] for L in g["layer"]]
        cur = set(sec.get("layers") or names)
        cur ^= {str(rng.choice(names))}
        sec["layers"] = sorted(cur) if cur and cur != set(names) else []
    return f"form: {sec['name']}.{key}"


def ensure_backbone(g, rng) -> str | None:
    """The beat backbone (user's taste, 2 December): every offspring carries a kick that holds
    the metre. It is added if missing (replacing a random other layer when the organism is full),
    and it plays in every section; the kick already thins by the metre with the section's energy,
    so a quiet section keeps only the downbeat and the backbone builds with the form."""
    kicks = [L["name"] for L in g["layer"] if L["voice"] == "kick"]
    note = None
    if not kicks:
        if len(g["layer"]) >= 7:
            others = [i for i, L in enumerate(g["layer"]) if L["voice"] != "drone"] or list(range(len(g["layer"])))
            old = g["layer"].pop(int(rng.choice(others)))
            _drop_layer_refs(g, old["name"])
        L = random_layer(rng, _fresh_name(g, "beat"), "kick")
        L["level"] = round(_r(rng, 0.12, 0.22), 3)          # a backbone is heard, not a hint
        g["layer"].append(L)
        kicks = [L["name"]]
        note = f"beat backbone {L['name']} (kick, {L['pattern']['k']} per bar)"
    for sec in (g.get("form") or {}).get("sections") or []:
        if sec.get("layers") and not set(kicks) & set(sec["layers"]):
            sec["layers"] = sorted(set(sec["layers"]) | {kicks[0]})
    return note


# simple just intervals within the octave that a scale can grow by, one note at a time
JUST_POOL = (16 / 15, 9 / 8, 8 / 7, 7 / 6, 6 / 5, 5 / 4, 9 / 7, 4 / 3, 7 / 5, 10 / 7, 3 / 2, 8 / 5, 5 / 3, 12 / 7,
             7 / 4, 16 / 9, 9 / 5, 15 / 8)
SCALE_NOTES = (3, 9)            # how small and how large an evolved scale may become
PITCHED = ("blip", "drone", "bass", "arp")


GROOVE_VOICES = ("click", "noise", "blip")


def random_groove(rng) -> dict:
    return {"accent": round(_r(rng, 0.3, 0.9), 3), "roll": round(_r(rng, 0.04, 0.25), 3),
            "roll_n": int(rng.choice([2, 3, 4, 4, 6]))}


def op_groove(g, rng):
    """Rhythm that knows the metre (user's taste, 2 December): give a layer a groove, or reshape one.
    accent: strong beats louder, weak steps softer; roll: the chance a hit becomes a fast burst of
    roll_n repeats inside its step (ratchets, drills)."""
    layers = [L for L in g["layer"] if L["voice"] in GROOVE_VOICES]
    if not layers:
        return "groove: no percussive layer"
    L = layers[int(rng.integers(len(layers)))]
    if not L.get("groove"):
        L["groove"] = random_groove(rng)
        return f"{L['name']} groove {L['groove']}"
    gr = L["groove"]
    key = str(rng.choice(["accent", "roll", "roll_n", "off"]))
    if key == "accent":
        gr["accent"] = round(min(1.0, max(0.0, gr["accent"] + rng.choice([-0.2, 0.2]))), 3)
    elif key == "roll":
        gr["roll"] = round(min(0.6, max(0.0, gr["roll"] * _r(rng, 0.5, 1.8) + 0.01)), 3)
    elif key == "roll_n":
        gr["roll_n"] = int(rng.choice([2, 3, 4, 6]))
    else:
        L.pop("groove")
        return f"{L['name']} groove off"
    return f"{L['name']} groove.{key} -> {gr.get(key)}"


def op_harmony(g, rng):
    """Small harmonic steps: a note added to, dropped from or swapped in the scale (just and equal
    tunings), or a note added to, dropped from or moved in one pitched layer's chord / melody."""
    t = g["tuning"]
    layers = [L for L in g["layer"] if L["voice"] in PITCHED]
    scale = t.get("system", "just") in ("just", "equal")
    if scale and (not layers or rng.random() < 0.5):
        rs = sorted({round(float(r), 6) for r in t.get("ratios") or [1.0]} | {1.0})
        free = [round(r, 6) for r in JUST_POOL if all(abs(r - x) > 0.01 for x in rs)]
        roll = rng.random()
        if (roll < 0.45 or len(rs) <= SCALE_NOTES[0]) and len(rs) < SCALE_NOTES[1] and free:
            r = float(rng.choice(free))
            rs.append(r)
            what = f"scale + {r:.4g}"
        elif roll < 0.75 and len(rs) > SCALE_NOTES[0]:
            r = float(rng.choice(rs[1:]))
            rs.remove(r)
            what = f"scale - {r:.4g}"
        elif free and len(rs) > 1:
            old = float(rng.choice(rs[1:]))
            rs[rs.index(old)] = new = float(rng.choice(free))
            what = f"scale {old:.4g} -> {new:.4g}"
        else:
            return "harmony: no change"
        t["ratios"] = sorted(rs)
        return what
    if not layers:
        return "harmony: no pitched layer"
    L = layers[int(rng.integers(len(layers)))]
    ds = list(L.get("degrees") or [0])
    roll = rng.random()
    if roll < 0.4 and len(ds) < 8:
        ds.append(int(rng.integers(0, 12)))
        what = "note added"
    elif roll < 0.6 and len(ds) > 1:
        ds.pop(int(rng.integers(len(ds))))
        what = "note dropped"
    else:
        i = int(rng.integers(len(ds)))
        ds[i] = int(ds[i] + rng.choice([-2, -1, 1, 2])) % 12
        what = "note moved"
    L["degrees"] = sorted(set(ds)) if L["voice"] == "drone" else ds
    return f"{L['name']} {what}: {L['degrees']}"


OPERATORS = [(op_drift, 0.34), (op_rewire, 0.13), (op_add_layer, 0.07), (op_remove_layer, 0.05), (op_pattern, 0.10),
             (op_tuning, 0.06), (op_harmony, 0.08), (op_groove, 0.10), (op_add_target, 0.05), (op_remove_target, 0.05), (op_form, 0.15)]


def mutate(parent: dict, rng, n_ops: int | None = None) -> tuple[dict, list[str]]:
    for _attempt in range(12):
        g = copy.deepcopy(parent)
        g["seed"] = int(rng.integers(1, 2 ** 31 - 1)) if rng.random() < 0.3 else g.get("seed", 1)
        k = n_ops or int(rng.choice([1, 1, 2, 3]))
        names = [o for o, _ in OPERATORS]
        w = np.array([w for _, w in OPERATORS])
        notes = []
        for _ in range(k):
            op = names[int(rng.choice(len(names), p=w / w.sum()))]
            notes.append(op(g, rng))
        notes += [n for n in [ensure_backbone(g, rng)] if n]
        try:
            g, rep = validate(g)
            return g, notes + ([f"repaired: {'; '.join(rep[:3])}"] if rep else [])
        except GenomeError:
            continue
    g = copy.deepcopy(parent)
    ensure_backbone(g, rng)
    return validate(g)[0], ["no viable mutation (copy)"]


EFFECTOR_POOL = (4, 6)          # a child keeps this many effectors (if its parents had them) to rewire to


def _rename(name: str, ren: dict):
    """A parent's sensor or effector name as it is called in the child, None if its layer was left out."""
    if name.startswith("gain:"):
        n = ren.get(name[5:])
        return None if n is None else f"gain:{n}"
    if "." in name:
        layer, rest = name.split(".", 1)
        n = ren.get(layer)
        return None if n is None else f"{n}.{rest}"
    return name


def _cross_cyber(ca: dict, cb: dict, ren: tuple, rng) -> dict:
    """Self-regulation of a crossover child. References to layers follow each parent's layers
    under their names in the child; targets are inherited per sensor; regulators from both
    parents are kept where their sensor and effector survive; the child keeps a POOL of
    effectors (the wired ones plus unwired ones from both parents) so ultrastability has
    something to rewire to; both parents' memories are merged (successes and trials added)."""
    side = (ca, cb)
    first = 0 if rng.random() < 0.5 else 1
    out = copy.deepcopy(side[first])
    tg = {}
    for i in (0, 1):
        for s_, v in side[i]["targets"].items():
            n = _rename(s_, ren[i])
            if n is not None and (n not in tg or rng.random() < 0.5):
                tg[n] = list(v)
    tg = {k: v for k, v in tg.items() if rng.random() < 0.75} or tg
    effs = {}
    for i in (first, 1 - first):
        for e, v in side[i]["effectors"].items():
            n = _rename(e, ren[i])
            if n is not None:
                effs.setdefault(n, list(v))
    regs, seen = [], set()
    for i in (first, 1 - first):
        for r in side[i]["regulators"]:
            s_, e = _rename(r[0], ren[i]), _rename(r[1], ren[i])
            if s_ in tg and e in effs and (s_, e) not in seen:
                seen.add((s_, e))
                regs.append([s_, e] + list(r[2:]))
    used = [r[1] for r in regs]
    spare = [e for e in effs if e not in used]
    rng.shuffle(spare)
    size = int(rng.integers(EFFECTOR_POOL[0], EFFECTOR_POOL[1] + 1))
    keep = list(dict.fromkeys(used)) + spare[:max(0, size - len(set(used)))]
    mem = {}
    for i in (0, 1):
        for key, (succ, n) in (side[i].get("memory") or {}).items():
            s_, e, d = (key.split("|") + ["", "", ""])[:3]
            s_, e = _rename(s_, ren[i]), _rename(e, ren[i])
            if s_ is None or e is None:
                continue
            k2 = f"{s_}|{e}|{d}"
            m0 = mem.get(k2, [0, 0])
            mem[k2] = [m0[0] + int(succ), m0[1] + int(n)]
    out.update(targets=tg, effectors={e: effs[e] for e in keep}, regulators=regs, memory=mem)
    if "rewire" in out:
        out["rewire"] = {s_: [e for e in es if e in keep] for s_, es in out["rewire"].items() if s_ in tg}
    return out


def crossover(a: dict, b: dict, rng) -> tuple[dict, list[str]]:
    for _attempt in range(12):
        g = copy.deepcopy(a if rng.random() < 0.5 else b)
        other = b if g["id"] == a["id"] else a
        for sec in ("tuning", "structure", "form"):
            if rng.random() < 0.5 and sec in other:
                g[sec] = copy.deepcopy(other[sec])
        if rng.random() < 0.5:
            g["bpm"] = other["bpm"]
        pool = [(0, copy.deepcopy(L)) for L in a["layer"]] + [(1, copy.deepcopy(L)) for L in b["layer"]]
        rng.shuffle(pool)
        k = int(rng.integers(max(1, min(len(a["layer"]), len(b["layer"]))), min(7, len(pool)) + 1))
        layers, names, ren = [], set(), ({}, {})          # ren[parent][old layer name] = name in the child
        for src, L in pool[:k]:
            base = L["name"]
            n = base
            i = 1
            while n in names:
                n = f"{base[:13]}{i}"
                i += 1
            ren[src].setdefault(base, n)
            L["name"] = n
            names.add(n)
            layers.append(L)
        g["layer"] = layers
        g["cyber"] = _cross_cyber(a["cyber"], b["cyber"], ren, rng)
        tg = g["cyber"]["targets"]
        ca = a["cyber"]
        if not tg and ca["targets"]:
            continue
        beat = ensure_backbone(g, rng)
        try:
            g, rep = validate(g)
            return g, [f"crossover {a['id']} x {b['id']}: {len(layers)} layers"] + ([beat] if beat else [])
        except GenomeError:
            continue
    g = copy.deepcopy(a)
    ensure_backbone(g, rng)
    return validate(g)[0], ["no viable crossover (copy of first parent)"]
