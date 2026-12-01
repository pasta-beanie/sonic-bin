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


def random_layer(rng, name: str) -> dict:
    voice = str(rng.choice(["click", "click", "noise", "blip", "blip", "train", "drone"]))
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
            key = str(rng.choice(["level", "length_ms", "octave", "pattern", "pan"]))
            if key == "level":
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
                c["rupture"] = str(rng.choice(["none", "cut", "revoice", "throw"]))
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


OPERATORS = [(op_drift, 0.34), (op_rewire, 0.13), (op_add_layer, 0.07), (op_remove_layer, 0.05), (op_pattern, 0.10),
             (op_tuning, 0.06), (op_add_target, 0.05), (op_remove_target, 0.05), (op_form, 0.15)]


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
        try:
            g, rep = validate(g)
            return g, notes + ([f"repaired: {'; '.join(rep[:3])}"] if rep else [])
        except GenomeError:
            continue
    return validate(copy.deepcopy(parent))[0], ["no viable mutation (copy)"]


def crossover(a: dict, b: dict, rng) -> tuple[dict, list[str]]:
    for _attempt in range(12):
        g = copy.deepcopy(a if rng.random() < 0.5 else b)
        other = b if g["id"] == a["id"] else a
        for sec in ("tuning", "structure", "form"):
            if rng.random() < 0.5 and sec in other:
                g[sec] = copy.deepcopy(other[sec])
        if rng.random() < 0.5:
            g["bpm"] = other["bpm"]
        pool = [copy.deepcopy(L) for L in a["layer"]] + [copy.deepcopy(L) for L in b["layer"]]
        rng.shuffle(pool)
        k = int(rng.integers(max(1, min(len(a["layer"]), len(b["layer"]))), min(7, len(pool)) + 1))
        layers, names = [], set()
        for L in pool[:k]:
            base = L["name"]
            n = base
            i = 1
            while n in names:
                n = f"{base[:13]}{i}"
                i += 1
            L["name"] = n
            names.add(n)
            layers.append(L)
        g["layer"] = layers
        ca, cb = a["cyber"], b["cyber"]
        tg = {}
        for s in set(ca["targets"]) | set(cb["targets"]):
            src = ca if (s in ca["targets"] and (s not in cb["targets"] or rng.random() < 0.5)) else cb
            if rng.random() < 0.75:
                tg[s] = list(src["targets"][s])
        tg = {k2: v for k2, v in tg.items() if "." not in k2 or k2.split(".")[0] in names}
        effs = {**cb["effectors"], **ca["effectors"]}
        effs = {k2: v for k2, v in effs.items() if not k2.startswith("gain:") or k2[5:] in names}
        regs = [list(r) for r in ca["regulators"] + cb["regulators"] if r[0] in tg and r[1] in effs]
        seen, uniq = set(), []
        for r in regs:
            key = (r[0], r[1])
            if key not in seen:
                seen.add(key)
                uniq.append(r)
        used = {r[1] for r in uniq}
        g["cyber"] = dict(copy.deepcopy(g["cyber"]), targets=tg, effectors={k2: v for k2, v in effs.items() if k2 in used},
                          regulators=uniq)
        if not tg and ca["targets"]:
            continue
        try:
            g, rep = validate(g)
            return g, [f"crossover {a['id']} x {b['id']}: {len(layers)} layers"]
        except GenomeError:
            continue
    return validate(copy.deepcopy(a))[0], ["no viable crossover (copy of first parent)"]
