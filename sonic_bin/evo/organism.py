"""organism: turn a (validated) genome into a playable piece module.

The module has the same shape as a hand-written piece (NAME, BPM, LAYERS, step(),
optional TARGETS / EFFECTORS / REGULATORS ...), so it plays through the normal
engine: bar-line swaps, self-regulation, safety, OSC, GUI, Ears.
"""
from __future__ import annotations

import math
import types

from ..generators import binary, numeric
from .genome import validate

MAX_HZ = 17500.0


def metric_strength(i_bar: int, n: int) -> int:
    """How strong a step is in the bar: 3 downbeat, 2 half bar, 1 beat, 0 between beats."""
    return 3 if i_bar == 0 else 2 if i_bar % max(1, n // 2) == 0 else 1 if i_bar % max(1, n // 4) == 0 else 0


def ratio_of(tuning: dict, degree: int) -> float:
    sysname = tuning.get("system", "just")
    rs = tuning.get("ratios") or [1.0]
    if sysname == "harmonic":
        return float(degree + 1)
    if sysname == "inharmonic":
        return float((degree + 1) ** tuning.get("stretch", 1.07))
    r = rs[degree % len(rs)] * 2 ** (degree // len(rs))
    if sysname == "equal":
        r = 2 ** (round(12 * math.log2(r)) / 12)
    return float(r)


class _Pattern:
    """When does a layer fire? Deterministic given the piece's seeded rng."""

    def __init__(self, spec: dict, steps: int):
        self.kind = spec.get("kind", "prob")
        self.spec = spec
        self.steps = steps
        if self.kind == "euclid":
            self.bits = binary.euclid(spec["k"], spec["n"], spec.get("rotate", 0))
        elif self.kind == "bits":
            self.bits = binary.from_text(spec["text"])
        elif self.kind == "ca":
            self.cells = numeric.automaton(spec["rule"], 64, 1)[0]
            self.idx = [(32 - steps // 2 + spec.get("offset", 0) + i) % 64 for i in range(steps)]
            self.started = False
            self.row = "0" * steps
        elif self.kind == "logistic":
            self.x = 0.37

    def new_bar(self):
        if self.kind == "ca":
            if self.started:
                self.cells = numeric.automaton(self.spec["rule"], 64, 2, self.cells)[1]
            self.started = True
            self.row = "".join("1" if self.cells[i] else "0" for i in self.idx)

    def fires(self, step: int, step_in_bar: int, rng) -> bool:
        k, s = self.kind, self.spec
        if k == "euclid" or k == "bits":
            return self.bits[step % len(self.bits)] == "1"
        if k == "prob":
            return rng.random() < s["p"]
        if k == "ca":
            return self.row[step_in_bar % len(self.row)] == "1"
        if k == "every":
            return (step - s.get("offset", 0)) % s["n"] == 0
        if k == "primes":
            return any(step % q == 0 for q in s["of"])
        if k == "logistic":
            self.x = s["r"] * self.x * (1 - self.x)
            if not 0 < self.x < 1:
                self.x = 0.37
            return self.x > s["threshold"]
        return False


def build_module(genome: dict, tune=None) -> types.ModuleType:
    """tune: optional tune(p, L, degree) -> Hz, which replaces the genome's own tuning (the
    four-node group retunes every pitched layer to one shared chord). Without it: unchanged."""
    g, _ = validate(genome)
    m = types.ModuleType(f"organism_{g['id']}")
    m.GENOME = g
    m.NAME = g["id"]
    m.BPM = g["bpm"]
    m.SEED = g["seed"]
    m.STEPS_PER_BAR = g["steps"]
    layers = g["layer"]
    m.LAYERS = [L["name"] for L in layers]
    bands = sorted({tuple(L["band"]) for L in layers if L["voice"] == "noise" and L.get("band")})
    m.NOISE_BANDS = [tuple(b) for b in bands]
    c = g["cyber"]
    if c["targets"]:
        m.TARGETS = {k: tuple(v) for k, v in c["targets"].items()}
        m.EFFECTORS = {k: tuple(v) for k, v in c["effectors"].items()}
        m.REGULATORS = [tuple(r) for r in c["regulators"]]
        effs = list(c["effectors"])
        m.REWIRE_CANDIDATES = {s: list(c.get("rewire", {}).get(s, effs)) for s in c["targets"]}
        m.ULTRASTABLE_AFTER_S = c["ultrastable_after"]
        m.DISTURBANCES_PER_MINUTE = c["disturbances_per_minute"]
        m.DISTURBANCE_KINDS = tuple(c["disturbance_kinds"])
        m.SENSOR_SMOOTHING_S = dict(c["smoothing"])
        m.MEMORY = dict(c.get("memory", {}))
        m.TARGET_DRIFT = float(c.get("target_drift", 0.0))
        m.TARGET_DRIFT_PERIOD_S = float(c.get("target_drift_period", 60.0))
        m.RUPTURE = str(c.get("rupture", "none"))
        m.RUPTURE_STRENGTH = float(c.get("rupture_strength", 0.5))
        hz = float(g["tuning"]["root_hz"])                 # the settle tone: its own root, in a clear register
        while hz < 440.0:
            hz *= 2
        while hz >= 1760.0:
            hz /= 2
        m.SETTLE_HZ = hz
    defaults = {k: v[0] for k, v in c["effectors"].items()}
    form = (g.get("form") or {}).get("sections") or []
    if len(form) >= 2:
        m.SECTIONS = [(sec["name"], sec["bars"]) for sec in form]
    tuning = g["tuning"]
    st = g["structure"]

    def fx(p, name, fallback):
        return p.fx.get(name, defaults.get(name, fallback))

    def setup(p):
        p.state.pats = [None if L["voice"] == "drone" else _Pattern(L["pattern"], g["steps"]) for L in layers]
        p.state.side = [1] * len(layers)
        p.state.deg = [0] * len(layers)
        p.state.cents = 0.0
        p.state.flags = ""

    def section(p):
        return form[p.section % len(form)] if form else None

    def pitch(p, L, extra_deg=0):
        sec = section(p)
        reg = fx(p, "register", 0.0) + p.disturbance.get("register", 0.0) + (sec["register"] if sec else 0.0)
        d = L["degrees"][extra_deg % len(L["degrees"])]
        if tune is not None:
            hz = tune(p, L, d) * 2 ** (reg / 12)
        else:
            root = tuning["root_hz"] * 2 ** (p.state.cents / 1200)
            hz = root * ratio_of(tuning, d) * 2 ** L["octave"] * 2 ** (reg / 12)
        return min(MAX_HZ, max(25.0, hz))

    def pan_of(p, i, L, rng):
        pn = L.get("pan", 0.0)
        if pn == "alternate":
            p.state.side[i] = -p.state.side[i]
            return float(p.state.side[i])
        if pn == "random":
            return float(rng.uniform(-1, 1))
        if pn == "spread":
            return float(rng.choice([-1.0, 0.0, 1.0]))
        if pn == "centre":
            return 0.0
        return float(pn)

    def layer_on(p, L):
        sec = section(p)
        return not sec or not sec["layers"] or L["name"] in sec["layers"]

    def drones(p, i, L, breath: bool):
        nv = len(L["degrees"])
        n_on = max(1, min(nv, int(round(fx(p, "voices", nv)))))
        sec = section(p)
        quiet = 0.0 if not layer_on(p, L) else (0.3 if sec and sec["rest"] else 1.0)
        if breath:
            cycle = p.steps(g["steps"] * max(1, st["breath_bars"]))
            rest = fx(p, "breath_rest", 0.3)
            sound = int(cycle * (1 - rest))
            rise, fall = min(p.ms(2500), sound // 3), min(p.ms(3000), sound // 2)
        else:
            rise, fall, sound = p.ms(1500), 0, 0
        for v in range(nv):
            pan = -0.7 + 1.4 * v / max(1, nv - 1) if nv > 1 else 0.0
            p.tone(L["name"], hz=pitch(p, L, v), amp=L["level"] * quiet if v < n_on else 0.0, pan=pan, voice=v, ramp=rise)
            if breath:
                p.tone(L["name"], amp=0.0, voice=v, ramp=fall, delay=max(rise, sound - fall))

    def chip(p, i, L, ms, i_bar):
        """Additive chip roles: a pitch-swept kick, a bassline that restarts on the root each
        bar, and an arpeggio that runs up and down the layer's degrees."""
        v = L["voice"]
        if v == "kick":
            hz, sweep, decay = pitch(p, L, 0), 4.0, ms / 3
        elif v == "bass":
            p.state.deg[i] = 0 if i_bar == 0 else p.state.deg[i] + 1
            hz, sweep, decay = pitch(p, L, p.state.deg[i]), 1.0, ms
        else:
            k = len(L["degrees"])
            p.state.deg[i] += 1
            j = p.state.deg[i] % max(1, 2 * k - 2)
            hz, sweep, decay = pitch(p, L, j if j < k else 2 * k - 2 - j), 1.0, ms / 2
        p.chip(L["name"], hz, ms=ms, amp=L["level"], pan=0.0 if v != "arp" else pan_of(p, i, L, p.rng),
               wave=L["wave"], duty=L["duty"], partials=max(1, round(L["partials"] * fx(p, "partials", 1.0))), sweep=sweep, decay_ms=decay)

    def step(p):
        i_bar, rng = p.step_in_bar, p.rng
        act = fx(p, "activity", 1.0)
        lenf = fx(p, "length", 1.0)
        sec = section(p)
        if sec:
            act *= 0.12 if sec["rest"] else sec["energy"]
            if i_bar == 0 and p.bar_in_section == 0:
                p.retarget(sec["targets"])                  # this section pursues its own goals
                for i, L in enumerate(layers):
                    if L["voice"] == "drone" and st["breath_bars"] == 0:
                        drones(p, i, L, False)
        if i_bar == 0:
            if st["drift_cents"] > 0:
                p.state.cents += float(rng.normal(0, st["drift_cents"]))
                p.state.cents = max(-600.0, min(600.0, p.state.cents))
            if p.state.flags:
                p.bits(p.state.flags)
            p.state.flags = ""
            for pt in p.state.pats:
                if pt is not None:
                    pt.new_bar()
            for i, L in enumerate(layers):
                if L["voice"] == "drone":
                    bb = st["breath_bars"]
                    if bb > 0 and p.bar % bb == 0:
                        drones(p, i, L, True)
                    elif bb == 0 and (p.bar == 0 or p.bar % 4 == 0):
                        drones(p, i, L, False)
            if st["cut_per_bar"] > 0 and rng.random() < st["cut_per_bar"]:
                a, b = st["cut_steps"]
                p.cut(steps=int(rng.integers(min(a, b), max(a, b) + 1)), delay=p.steps(int(rng.integers(0, g["steps"]))))
        first = True
        for i, L in enumerate(layers):
            pt = p.state.pats[i]
            if pt is None:
                continue
            if not layer_on(p, L):
                pt.fires(p.step, i_bar, rng)                 # keep the pattern's own clock running
                continue
            on = pt.fires(p.step, i_bar, rng)
            if L["voice"] == "kick":
                # the kick thins by the metre, never at random: off-beats go first, then it halves
                # to beats 1 and 3, then only the downbeat is left, so the pulse stays a pulse
                strength = metric_strength(i_bar, g["steps"])
                on = on and strength >= (0 if act >= 0.9 else 1 if act >= 0.6 else 2 if act >= 0.35 else 3)
            elif on and act < 1.0 and rng.random() > act:
                on = False
            elif not on and act > 1.0 and rng.random() < (act - 1.0) * 0.3:
                on = True
            if first:
                p.state.flags += "1" if on else "0"
                first = False
            if not on:
                continue
            v = L["voice"]
            ms = max(0.5, L["length_ms"] * lenf)
            if v in ("click", "noise", "blip"):
                # groove (user's taste, 2 December): accents lean on the metre; a roll turns one
                # hit into 2-6 fast repeats inside the step. Without a groove gene: exactly as before.
                gr = L.get("groove")
                amp, hits = L["level"], 1
                if gr:
                    amp *= 1 + gr["accent"] * (metric_strength(i_bar, g["steps"]) / 3 - 0.5)
                    if gr["roll"] > 0 and rng.random() < gr["roll"]:
                        hits = int(gr["roll_n"])
                        ms = min(ms, 0.9 * 1000 * p.step_samples / p.sr / hits)
                pan = pan_of(p, i, L, rng)
                for k in range(hits):
                    d, a = int(k * p.step_samples / hits), amp * 0.9 ** k
                    if v == "click":
                        p.click(L["name"], a, pan=pan, delay=d, offset=int(L.get("offset", 0)))
                    elif v == "noise":
                        p.noise(L["name"], ms=ms, amp=a, pan=pan, delay=d,
                                band=tuple(L["band"]) if L.get("band") else None)
                    else:
                        p.state.deg[i] += 1                  # a blip roll runs along the layer's notes
                        p.blip(L["name"], pitch(p, L, p.state.deg[i]), ms=ms, amp=a, pan=pan, delay=d,
                               ramp=min(p.ms(1), int(ms * 48 / 4)))
            elif v in ("kick", "bass", "arp"):
                if v == "kick":                              # the backbone: regulation may lengthen it, never
                    ms = max(ms, L["length_ms"])             # shrink it to a tick (its decay follows its length)
                chip(p, i, L, ms, i_bar)
            elif v == "train":
                reg = fx(p, "register", 0.0) + p.disturbance.get("register", 0.0)
                p.train(L["name"], min(400.0, L["rate_hz"] * 2 ** (reg / 12)), ms=ms, amp=L["level"],
                        pan=pan_of(p, i, L, rng))

    m.setup = setup
    m.step = step
    return m
