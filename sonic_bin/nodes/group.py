"""The four-node group (docs/plan-four-nodes.md): a central pulse, the clock, and four nodes
around it (bass, harmony, melody, texture). Each node is one of today's organisms playing only
its sounds of that role, all on one tempo and one shared chord.

Stage 1, one piece. A node plays its donor's layers of its role as they were bred (voices,
  patterns, grooves, lengths), with its own memory, on the pulse donor's tempo (inside the
  style's range). Pitched layers are retuned to the shared chord in their own register: harmony
  plays chord tones; bass, melody and the kick play the chord's scale.
Stage 2, the melodic score. Every bar, the notes bass and melody played in the last four bars
  are scored 0-1 on four things: they fit the chord, they move like a melody, figures come back
  (with variation), they land on the pulse. The chord moves on, at a 4-bar line, once the score
  reaches a threshold that starts out of reach and falls the longer the chord holds: a group
  scoring GOOD earns its change after about chord_s seconds, a better one sooner, a weaker one
  later, and none is stuck forever.
Stage 3, the ecosystem. Each of the four nodes has an energy reserve (0-1). Playing costs energy,
  more the bigger its share of the whole sound (half loudness, half busyness), so a node that
  takes over tires first; resting brings it back. Every bar a node decides, on the pulse, whether
  to play or rest from its urge: its energy, plus the group's motion through its own random
  wiring (some play into the motion, some fill the quiet); a rested node always comes back.
  Motion is the group's note activity, blended with the picture's motion while TouchDesigner is
  linked; when the link drops, the picture's part fades out and the group goes on by ear, nothing
  reset. A node that stays depleted (its wiring keeps it playing while it is tired, so its energy
  stays low) is replaced, on the next bar line, by the next organism of its role, with new wiring,
  while the other three play on (Ashby's stepping switch); the melodic score buys the pitched
  nodes patience. The pulse never rests and never goes. If the whole group stays too
  busy or too sparse, the pulse eases the tempo, TEMPO_STEP bpm at a time.
Evolution (4 December). Each organism also has a lifespan, in bars, set by the evolution rate
  (0 = most of a set, 1 = about three phrases). Once it has lived it out, it leaves at the end
  of its next rest: its newcomer comes in where it would have come back. Newcomers come from
  evolve mode's breeder and population (sonic_bin/nodes/evolution.py puts one in `offers` when a
  node is due); if none is ready, the old one plays on and leaves at a later rest (or bar, if
  depleted). Only offline, with no breeder, do they come from a fixed list (`candidates`).

    python -m sonic_bin.nodes.group pools      the candidates for each role
"""
from __future__ import annotations

import copy
import json
import math
import sys
import tomllib
import types
from pathlib import Path

import numpy as np

from ..engine.harmony import CYCLE, HOME_HZ, QUALITIES, Harmony
from ..evo.organism import build_module
from ..evo.population import PART_OF_VOICE
from ..styles import ORDER, PULSES, REGISTRY

ROOT = Path(__file__).resolve().parents[2]
EVO = ROOT / "evo"

ROLES = ("pulse", "bass", "harmony", "melody", "texture")
NODES = ("bass", "harmony", "melody", "texture")       # the four around the pulse: they keep the balance
PITCHED = ("bass", "harmony", "melody")
ROLE_OF_VOICE = {"kick": "pulse", **PART_OF_VOICE}
SLOTS = {"pulse": ("pulse", "pulse2"), "bass": ("bass",), "harmony": ("harm", "harm2"), "melody": ("mel", "mel2"),
         "texture": ("tex", "tex2")}                  # 9 layers in all, whoever plays them (pulse2: chip's snare)
# A style is how the group plays its organisms (docs/plan-four-nodes.md, stage 4), never a change
# to an organism: five parts (palette, harmony, rhythm, arc, space), one file per style in
# sonic_bin/styles/ (base.py says what each part holds). STYLES is the flat view config.toml's
# [nodes.styles.<name>] tables (IDEAS 41-43) and the tests use; the group plays the Style objects.
STYLES = {name: st.block() for name, st in REGISTRY.items()}
STYLE_ORDER = ORDER                                  # the habitat's Y key cycles them (config.toml
                                                     # [nodes] styles_on picks which: chip only, 4 Dec)
STYLE_POPS = EVO / "styles"                          # each style's own population (sonic_bin/nodes/evolution.py)


def style_blocks(overrides: dict | None = None) -> dict:
    """STYLES with config.toml's [nodes.styles.<name>] laid over them (per-role tables merged)."""
    out = {}
    for name, base in STYLES.items():
        st = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
        for k, v in ((overrides or {}).get(name) or {}).items():
            if isinstance(st.get(k), dict) and isinstance(v, dict):
                st[k].update(v)
            else:
                st[k] = tuple(v) if isinstance(v, list) else v
        out[name] = st
    return out


def style_objects(overrides: dict | None = None) -> dict:
    """{name: Style}, as the group plays them: style_blocks() laid over each registered style
    (so config.toml, and a test that changes STYLES, change the style that plays)."""
    return {name: REGISTRY[name].from_block(block) for name, block in style_blocks(overrides).items()}

# the scale each chord quality implies (just intonation), for bass and melody
SCALES = {
    "major": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 15 / 8),
    "minor": (1.0, 9 / 8, 6 / 5, 4 / 3, 3 / 2, 8 / 5, 9 / 5),
    "sus4": (1.0, 9 / 8, 4 / 3, 3 / 2, 5 / 3, 16 / 9),
    "seventh": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 7 / 4),
    "minor7": (1.0, 9 / 8, 6 / 5, 4 / 3, 3 / 2, 5 / 3, 9 / 5),
    "add9": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 15 / 8),
    "maj7": (1.0, 9 / 8, 5 / 4, 3 / 2, 5 / 3, 15 / 8),          # lydian-ish, the fourth left out
    "sus2": (1.0, 9 / 8, 4 / 3, 3 / 2, 5 / 3),                  # no third: neither major nor minor
    "m9": (1.0, 9 / 8, 6 / 5, 4 / 3, 3 / 2, 5 / 3, 9 / 5),     # dorian
}
# colours a style may play the engine's chords as (Style.harmony.colours); the engine's six-chord
# cycle itself only ever draws from QUALITIES, so adding here changes no style that doesn't ask
COLOURS = {**QUALITIES,
           "maj7": (1.0, 5 / 4, 3 / 2, 15 / 8),
           "sus2": (1.0, 9 / 8, 3 / 2, 2.0),
           "m9": (1.0, 9 / 8, 6 / 5, 3 / 2)}
# the chord's own tones within one octave, for harmony
CHORD_TONES = {q: tuple(sorted({r for r in rs if r < 2.0})) for q, rs in COLOURS.items()}
# each role's register: where its lowest note (degree 0) sits, in Hz. A donor keeps the octave
# closest to where it was bred, inside this window, so the nodes never crowd one another.
ROLE_RANGE = {"pulse": (45.0, 90.0), "bass": (50.0, 110.0), "harmony": (110.0, 220.0), "melody": (330.0, 1320.0)}

SCORE_BARS = 4            # the melodic score hears this many bars
GOOD = 0.72               # a group scoring this earns its chord change after chord_s (3 Dec: the
                          # middle half of 16 random IDM groups scored 0.68-0.72)
COST = 0.03               # energy a playing node spends per bar at an even share (x its share / even)
RECOVER = 0.15            # energy a resting node gets back per bar
REST_AT = 0.35            # a playing node rests once its urge falls below this ...
PLAY_AT = 0.65            # ... and a resting one plays again once its urge rises above this: rests are
                          # breaths of ~2 bars, phrases ~10 (4 Dec: rests of 5-6 bars sounded like holes)
WIRING = 0.5              # how far the motion moves a node's urge, either way, wired at random (below
                          # 0.7, so a rested node always comes back: 1 - WIRING/2 > PLAY_AT)
DEPLETED = 0.3            # a node whose energy averages below this over its last ...
DEPLETED_BARS = 32        # ... this many bars stays depleted: replaced (pitched nodes: over x 0.5-1.5
                          # the bars, by the melodic score). 3 Dec: by ear alone (10 random groups,
                          # 20 min) no node's 32-bar average fell below 0.31; a typical one is ~0.45
KNOB_DB = 6.0             # a node's intensity at +-1: this many dB louder or softer ...
KNOB_ACTIVITY = 2.0       # ... and this many times more or fewer notes
FADE_DB = 30.0            # the build-up (a style's arc.enter): a part comes in this many dB down and
                          # rises to its level over the style's fade_bars, new notes louder each bar
LIFE_BARS = (1500, 48)    # an organism's lifespan at evolution rate 0 and 1 (log in between): about
                          # most of a set (45 min at 130 bpm) and three phrases (90 s); 0.5 is ~270 bars
LIFE_JITTER = 0.25        # each arrival lives +-this share longer or shorter, so the four don't leave together
PICTURE_FADE = 0.25       # per bar: how fast the picture's part of the motion follows the link
TEMPO_EVERY = 8           # bars between tempo checks
TEMPO_STEP = 2.0          # bpm


def load_genome(gid: str) -> dict:
    """A living, bookmarked, archived or founding organism by id, in evo/ or a style's population."""
    for root in [EVO, *sorted(STYLE_POPS.glob("*"))]:
        for folder in ("genomes", "bookmarks", "archive", "founders"):
            p = root / folder / f"{gid}.toml"
            if p.exists():
                with open(p, "rb") as f:
                    return tomllib.load(f)
    raise FileNotFoundError(f"no organism {gid!r} in evo/")


def role_layers(g: dict, role: str) -> list[dict]:
    """The donor's layers of this role, loudest first, at most one per slot."""
    mine = [L for L in g.get("layer", []) if ROLE_OF_VOICE.get(L.get("voice")) == role]
    return sorted(mine, key=lambda L: -float(L.get("level", 0.2)))[:len(SLOTS[role])]


def chord_hz(harmony: Harmony, i: int, role: str, base_hz: float, degree: int, colours=None) -> float:
    """The pitch of `degree` on chord i, for a layer of `role` whose donor sat at base_hz
    (colours: the style's chord colours, Style.harmony.colours)."""
    centre, q = harmony.chords[i % CYCLE]
    q = colours.get(q, q) if colours and colours.get(q) in COLOURS else q
    rs = CHORD_TONES[q] if role == "harmony" else SCALES[q]
    k = round(math.log2(base_hz / centre))              # the donor's register, on this chord ...
    lo, hi = ROLE_RANGE.get(role, (20.0, 20000.0))
    while centre * 2.0 ** k < lo:                       # ... inside its role's window
        k += 1
    while centre * 2.0 ** k >= hi and centre * 2.0 ** (k - 1) >= lo:
        k -= 1
    return centre * 2.0 ** k * rs[degree % len(rs)] * 2.0 ** (degree // len(rs))


def is_chord_tone(hz: float, harmony: Harmony, i: int, colours=None) -> bool:
    centre, q = harmony.chords[i % CYCLE]
    q = colours.get(q, q) if colours and colours.get(q) in COLOURS else q
    x = math.log2(hz / centre) % 1.0
    return any(min(abs(x - math.log2(r) % 1.0), 1.0 - abs(x - math.log2(r) % 1.0)) < 0.01 for r in COLOURS[q])


# --- stage 2: the melodic score --------------------------------------------------------
def _interval(semis: float) -> float:
    a = abs(semis)
    if a < 0.5:
        return 0.6            # a repeated note: fine, but not yet a line
    if a <= 2.5:
        return 1.0            # a step
    if a <= 4.5:
        return 0.8            # a small leap
    if a <= 7.5:
        return 0.5
    if a <= 12.5:
        return 0.25
    return 0.0


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


def melodic_score(notes, steps: int, start: float, weights: dict) -> tuple[float, dict]:
    """notes: (absolute step, role, layer, semitones, chord tone?) for bass and melody in the
    window [start, start + SCORE_BARS bars). Returns (score 0-1, its four parts)."""
    beat = max(1, steps // 4)
    eighth = max(1, steps // 8)
    mel = [n for n in notes if n[1] == "melody"]
    if not notes:
        return 0.0, {"fit": 0.0, "motion": 0.0, "figures": 0.0, "pulse": 0.0}

    def on_grid(s, every):
        return abs(s - round(s)) < 1e-6 and round(s) % every == 0

    # 1. fits the chord: chord tones, strong beats counting double
    w = [2.0 if on_grid(n[0], beat) else 1.0 for n in notes]
    fit = sum(wi for wi, n in zip(w, notes) if n[4]) / sum(w)
    # 2. moves like a melody: steps and small leaps, inside about an octave and a half
    ivs = []
    for layer in {n[2] for n in mel}:
        line = sorted((n for n in mel if n[2] == layer), key=lambda n: n[0])
        ivs += [_interval(b[3] - a[3]) for a, b in zip(line, line[1:])]
    motion = sum(ivs) / len(ivs) if ivs else 0.0
    if mel:
        span = max(n[3] for n in mel) - min(n[3] for n in mel)
        motion *= min(1.0, 19.0 / span) if span > 19.0 else 1.0
    # 3. figures come back, with variation: each bar's rhythm and its interval shapes (so a
    #    figure moved to another beat or another note still counts) against the bars before it
    rhythm, shapes = {}, {}
    for layer in {n[2] for n in mel}:
        line = sorted((n for n in mel if n[2] == layer), key=lambda n: n[0])
        for k, n in enumerate(line):
            b = int((n[0] - start) // steps)
            rhythm.setdefault(b, set()).add((layer, round(2 * (n[0] % steps)) / 2))
            if k >= 2:
                shapes.setdefault(b, set()).add((layer, round(n[3] - line[k - 1][3]),
                                                 round(line[k - 1][3] - line[k - 2][3])))
    sims = []
    keys = sorted(rhythm)
    for j, b in enumerate(keys[1:], 1):
        r = max(_jaccard(rhythm[b], rhythm[a]) for a in keys[:j])
        sh = max(_jaccard(shapes.get(b, set()), shapes.get(a, set())) for a in keys[:j])
        sims.append(max(0.0, 1.0 - abs(0.5 * (r + sh) - 0.7) / 0.7))   # best at 70% the same
    figures = sum(sims) / len(sims) if sims else 0.0
    # 4. lands on the pulse: notes on the eighths, and the beats themselves sounded
    on8 = sum(1 for n in notes if on_grid(n[0], eighth)) / len(notes)
    beats = {int(n[0] // beat) for n in notes if (n[0] % beat) < 1.0}
    pulse = 0.5 * on8 + 0.5 * min(1.0, len(beats) / (SCORE_BARS * steps / beat))
    parts = {"fit": fit, "motion": motion, "figures": figures, "pulse": pulse}
    score = sum(weights[k] * v for k, v in parts.items()) / sum(weights.values())
    return score, parts


def threshold(age_s: float, chord_s: float) -> float:
    """The score that earns a chord change once the chord has held age_s: out of reach at
    first, GOOD after chord_s, and zero after chord_s / (1 - GOOD) (18 minutes at 5), so no
    group is stuck forever."""
    return 1.0 - (1.0 - GOOD) * age_s / max(1.0, chord_s)


# --- the nodes ---------------------------------------------------------------------------
def node_genome(g: dict, role: str, bpm: float, steps: int, gain_db: float, pulse: str = "own") -> dict:
    """The donor's layers of one role, renamed to the role's slots, as a genome of their own.
    The pulse plays its loudest kick, as the style's pulse kind has it (styles/base.py PULSES:
    "own", "four" adds a snare on 2 and 4, "heartbeat" ...)."""
    mine = role_layers(g, role)
    if not mine:
        raise ValueError(f"{g.get('id', '?')} has no {role} layer")
    if role == "pulse":
        mine = mine[:1]
    layers = []
    for k, L in enumerate(mine):
        L = copy.deepcopy(L)
        L["name"] = SLOTS[role][k]
        L["level"] = min(0.6, float(L.get("level", 0.2)) * 10.0 ** (gain_db / 20.0))
        if role == "harmony":                           # voice v sounds chord tone v (root, third, fifth ...)
            L["degrees"] = list(range(len(L.get("degrees") or [0])))
        layers.append(L)
    if role == "pulse":                                 # the style's pulse kind (sonic_bin/styles/base.py PULSES)
        kind = PULSES.get(pulse, PULSES["own"])        # an unknown kind (a typo in config.toml) plays its own
        layers = kind(layers, max(1, steps // 4), lambda x: min(0.6, x * 10.0 ** (gain_db / 20.0)))
    return {"id": str(g.get("id", "node")), "seed": int(g.get("seed", 1)), "bpm": bpm, "steps": steps,
            "tuning": {"system": "just", "root_hz": 110.0, "ratios": [1.0]},
            "structure": {"cut_per_bar": 0.0, "cut_steps": [1, 2], "drift_cents": 0.0,
                          "breath_bars": int(g.get("structure", {}).get("breath_bars", 0))},
            "cyber": {}, "form": {}, "layer": layers}


class Node:
    """One organism in one role: its own module, the home register of each of its layers, and
    its knob (which scales its layers' levels and its activity)."""

    def __init__(self, role: str, gid: str, g: dict, bpm: float, steps: int, gain_db: float, tune, pulse="own"):
        self.role, self.gid = role, gid
        self.genome = node_genome(g, role, bpm, steps, gain_db, pulse)
        root = float(g["tuning"]["root_hz"])
        self.base = {L["name"]: root * 2.0 ** int(L.get("octave", 0)) for L in self.genome["layer"]}
        self.module = build_module(self.genome, tune=tune)
        self.layers = self.module.GENOME["layer"]
        self.level0 = [float(L["level"]) for L in self.layers]

    def set_knob(self, view, k: float) -> None:
        pal = view.group.style.palette
        # the pulse's style level is built into its node already (pulse_node); the others' is added here
        db = KNOB_DB * k + (0.0 if self.role == "pulse" else pal.gains_db.get(self.role, 0.0))
        db += getattr(view.group, "fade_db", {}).get(self.role, 0.0)    # coming in (the build-up)
        for L, lv in zip(self.layers, self.level0):
            L["level"] = lv * 10.0 ** (db / 20.0)
        view.fx["activity"] = KNOB_ACTIVITY ** k * pal.activity.get(self.role, 1.0)
        view.fx["length"] = pal.length.get(self.role, 1.0)


class NodeView:
    """What a node's organism receives as `p`: the group's context, with the node's own memory
    and knob, and every note it plays heard by the group."""

    def __init__(self, p, node: Node, group):
        self._p, self.node, self.group = p, node, group
        self.state = types.SimpleNamespace()
        self.fx = {}

    def __getattr__(self, k):
        return getattr(self._p, k)

    def bits(self, s):
        if self.node.role == "pulse":                   # the pulse's pattern is the one TouchDesigner sees
            self._p.bits(s)

    def _softened(self, kind: str, a: tuple, k: dict):
        """A style may only soften a role's clicks and trains (Palette.voices "gain")."""
        v = self.group.style.palette.voice(self.node.role, kind)
        if v is None or "gain" not in v:
            return a, k
        g = v["gain"]
        if kind == "click" and a:                       # click(layer, amp, ...)
            return (a[0] * g,) + tuple(a[1:]), k
        if kind == "train" and len(a) >= 5:             # train(layer, hz, ms, samples, steps, amp, ...)
            return a[:4] + (a[4] * g,) + tuple(a[5:]), k
        return a, {**k, "amp": k.get("amp", 1.0 if kind == "click" else 0.5) * g}   # train(layer, hz, ..., amp=)

    def _cloud(self, kind: str, layer, a: tuple, k: dict):
        """The style plays this unpitched note (noise, click, train) as a granular cloud on a chord tone
        (Palette.voices "granular"), or None: as the organism plays it."""
        v = self.group.style.palette.voice(self.node.role, kind)
        if v is None or v.get("voice") != "granular":
            return None
        st = self.state
        st.clouds = getattr(st, "clouds", 0) + 1
        hz = 2.0 * chord_hz(self.group.spec.harmony, self.group.chord_i, "harmony", 220.0, st.clouds % 4,
                            self.group.style.harmony.colours)
        amp = a[0] if kind == "click" and a else k.get("amp", {"click": 1.0, "train": 0.5}.get(kind, 0.3))
        self._voiced(layer, hz, {**k, "amp": amp}, v)
        return True

    def click(self, layer, *a, **k):
        self.group.busy[self.node.role] += 1
        if self._cloud("click", layer, a, k):
            return None
        a, k = self._softened("click", a, k)
        return self._p.click(layer, *a, **k)

    def noise(self, layer, *a, **k):
        self.group.busy[self.node.role] += 1
        v = self.group.style.palette.voice(self.node.role, "noise")
        if v is not None and v.get("voice") == "bed":       # a slow-breathing noise bed instead of a burst
            ms = self._held(k, v)
            k = {**k, "ms": ms, "ramp": self._p.ms(min(ms / 2.5, v.get("ramp_ms", 1500.0))),
                 "band": tuple(v.get("band", k.get("band") or (300.0, 2500.0))),
                 "amp": k.get("amp", 0.3) * v.get("gain", 1.0)}
        elif self._cloud("noise", layer, a, k):            # a reversed cloud on a chord tone
            return None
        return self._p.noise(layer, *a, **k)

    def _held(self, k: dict, v: dict) -> float:
        """How long a note of the style's voice holds, ms: the organism's own, stretched, at least min_ms."""
        return max(float(k.get("ms") or 100.0) * v.get("stretch", 1.0), v.get("min_ms", 0.0))

    def _voiced(self, layer, hz, k: dict, v: dict):
        """Play a note on the style's own voice (Palette.voices): the organism's pitch, timing, pan, level."""
        arc = self.group.arc() if self.group.style.arc.bright else None
        common = {"ms": self._held(k, v), "amp": k.get("amp", 0.3) * v.get("gain", 1.0), "pan": k.get("pan", 0.0),
                  "delay": k.get("delay", 0), "offset": k.get("offset", 0)}
        if v["voice"] == "bell":
            return self._p.bell(layer, hz, decay_ms=v.get("decay_ms", 0.0), **common)
        if v["voice"] == "granular":
            # one cloud at a time per layer: a new one waits until the last is `gap` of the way through
            # its swell (CPU stays low, the mix spacious)
            last = getattr(self.state, "cloud_at", {})
            now = self._p.now + int(common["delay"])
            if now - last.get(layer, -10 ** 12) < v.get("gap", 0.75) * self._p.ms(common["ms"]):
                return None
            self.state.cloud_at = {**last, layer: now}
            shimmer = v.get("shimmer", 0.6) * (1.0 + self.group.style.arc.bright * arc if arc is not None else 1.0)
            common["pan"] *= 0.5                                # the cloud has its own width: only lean it
            return self._p.granular(layer, hz, grain_ms=v.get("grain_ms", 140.0), density_hz=v.get("density_hz", 28.0),
                                    reverse=v.get("reverse", True), shimmer=max(0.0, shimmer), **common)
        bright = v.get("bright", 0.5) + (self.group.style.arc.bright * arc if arc is not None else 0.0)
        return self._p.pad(layer, hz, wave=v.get("wave", "saw"), attack_ms=v.get("attack_ms", 1500.0),
                           release_ms=v.get("release_ms", 2500.0), detune_cents=v.get("detune_cents", 7.0),
                           copies=v.get("copies", 3), bright=min(1.0, max(0.0, bright)), **common)

    def train(self, layer, *a, **k):
        self.group.busy[self.node.role] += 1
        if self._cloud("train", layer, a, k):
            return None
        a, k = self._softened("train", a, k)
        return self._p.train(layer, *a, **k)

    def blip(self, layer, hz, *a, **k):
        v = self.group.style.palette.voice(self.node.role, "blip")
        if v is not None and v.get("voice") in ("pad", "bell", "granular") and not a:
            self.group.note(self, layer, hz, k.get("delay", 0))
            return self._voiced(layer, hz, k, v)
        self.group.style.palette.blip(self.node.role, k)
        self.group.note(self, layer, hz, k.get("delay", 0))
        return self._p.blip(layer, hz, *a, **k)

    def chip(self, layer, hz, *a, **k):
        v = self.group.style.palette.voice(self.node.role, "chip")
        if v is not None and v.get("voice") in ("pad", "bell", "granular") and not a:
            self.group.note(self, layer, hz, k.get("delay", 0))
            return self._voiced(layer, hz, k, v)
        hz = self.group.style.palette.chip(self.node.role, hz, k, self.state)
        self.group.note(self, layer, hz, k.get("delay", 0))
        return self._p.chip(layer, hz, *a, **k)

    def tone(self, layer, hz=None, amp=None, **k):
        if hz is not None and amp:
            self.group.note(self, layer, hz, k.get("delay", 0))
        return self._p.tone(layer, hz=hz, amp=amp, **k)


class Group:
    """The running group (one per playing instance): who plays, the chord, the score, and each
    node's energy, state and wiring."""

    def __init__(self, p, spec):
        self.p, self.spec = p, spec
        self.rng = np.random.default_rng(spec.seed + 7)
        self.style_name = spec.style
        self.style = spec.styles[spec.style]
        self.next_style = None                          # asked for (the window's Y key): starts on a 4-bar line
        self.pending = None                             # a saved combination (L), built by the main thread: next 4-bar line
        self.combo = None                               # the last combination saved or loaded, for the window
        self.chord_s = self.style.harmony.chord_s or spec.chord_s
        self.chord_i, self.chord_at = 0, 0
        self.score, self.parts, self.thr = 0.0, {}, 1.0
        self.notes: list = []
        self.busy = {r: 0 for r in ROLES}               # notes this bar, per role
        self.busy_last = None                           # ... and last bar
        self.busy_window: list = []                     # notes per bar, the four nodes
        self.nodes, self.views = {}, {}
        self.energy = {r: 1.0 for r in NODES}
        self.playing = {r: True for r in NODES}
        self.since = {r: 0 for r in NODES}              # bars in the current state
        self.knob = {r: 0.0 for r in NODES}
        self.urge = {r: 1.0 for r in NODES}
        self.wiring = {r: 0.0 for r in NODES}
        self.share = {r: 1.0 / len(NODES) for r in NODES}
        self.recent = {r: [] for r in NODES}           # energy, bar by bar, since it arrived
        self.age = {r: 0 for r in NODES}
        self.motion = {"audio": 0.5, "picture": 0.5, "weight": 0.0, "blend": 0.5}
        self.swaps: list = []
        self.chords: list = []
        self.used = {r: [spec.donors[r]] for r in ROLES}
        self.rate = float(spec.rate)                    # evolution rate 0-1 (the main thread may move it)
        self.life = {r: 1.0 for r in NODES}             # this arrival's lifespan, as a share of the rate's
        self.info = {r: {} for r in NODES}              # what the window says about who plays (parents, generation)
        self.want = {r: False for r in NODES}           # due to leave: the main thread prepares a newcomer ...
        self.offers = {r: None for r in NODES}          # ... and puts it here: (id, Node, info)
        self.breeder = False                            # the main thread says it is there
        self.breeder_note, self.breeder_warn = "", False   # where it is, when the Pi breeds (block 6)
        self.slot_index = {name: p._inst.layer(name).index for r in ROLES for name in SLOTS[r]}
        self.view: dict = {}
        self.fade_db = {r: 0.0 for r in NODES}         # the build-up: how far down a part still is ...
        self.entered = {r: 0 for r in NODES}           # ... and the bar it came in on (None: not yet)
        for r in ROLES:
            self._arrive(r, spec.donors[r], spec.pulse_node(spec.donors[r], *spec.pulse_of(self.style_name)) if r == "pulse" else None)
        for r in NODES:                                 # the style's build: the pulse alone, the others later
            if self.style.arc.enter.get(r, 0) > 0:
                self.playing[r], self.entered[r] = False, None

    # --- who plays -------------------------------------------------------------------
    def _arrive(self, r: str, gid: str, node=None, info=None) -> None:
        node = node or self.spec.make_node(r, gid)
        view = NodeView(self.p, node, self)
        node.module.setup(view)
        self.nodes[r], self.views[r] = node, view
        if r in NODES:
            self.energy[r], self.playing[r], self.since[r] = 1.0, True, 0
            self.knob[r], self.recent[r], self.age[r] = 0.0, [], 0
            self.wiring[r] = float(self.rng.uniform(-WIRING, WIRING))   # Ashby: new wiring with every arrival
            self.life[r] = float(self.rng.uniform(1.0 - LIFE_JITTER, 1.0 + LIFE_JITTER))
            self.info[r], self.want[r] = dict(info or {}), False
            self.entered[r], self.fade_db[r] = getattr(self.p, "bar", 0), 0.0   # a newcomer: in now (fading in, where the style has a build)
            node.set_knob(view, 0.0)

    def _fade(self, r: str) -> None:
        """The node's held notes fade out."""
        e = self.p._engine
        for name in SLOTS[r]:
            idx = self.slot_index[name]
            for (li, v) in list(e.tones):
                if li == idx:
                    self.p.tone(name, amp=0.0, voice=v, ramp=self.p.ms(1500))

    def lifespan(self, r: str) -> float:
        """This node's lifespan in bars, at the current evolution rate."""
        slow, fast = LIFE_BARS
        return slow * (fast / slow) ** max(0.0, min(1.0, self.rate)) * self.life[r]

    def _ready(self, r: str) -> bool:
        """Someone is ready to take this node's place."""
        return self.offers[r] is not None or any(g != self.nodes[r].gid for g in self.spec.candidates[r])

    def _swap(self, r: str, why: str) -> bool:
        """The newcomer the breeder prepared, else (offline) the next on the fixed list, joins on
        this bar line. False if there is none yet: the old one plays on."""
        old = self.nodes[r]
        offer, self.offers[r] = self.offers[r], None
        if offer is not None:
            gid, node, info = offer
        else:
            pool = [g for g in self.spec.candidates[r] if g != old.gid]
            if not pool:
                return False                            # nobody ready: deferred
            fresh = [g for g in pool if g not in self.used[r]]
            if not fresh:                               # everyone has played: start the round again
                self.used[r] = [old.gid]
                fresh = pool
            gid, node, info = fresh[0], None, {}
            self.used[r].append(gid)
        self._fade(r)
        self._arrive(r, gid, node, info)
        self.swaps.append((self.p.now, r, old.gid, gid, why, list(self.info[r].get("parents", []))))
        self.p._engine.events.emit((self.p.now, "swap", r, old.gid, gid, why))
        return True

    # --- what the nodes play ------------------------------------------------------------
    def note(self, view, layer: str, hz: float, delay: int) -> None:
        r = view.node.role
        self.busy[r] += 1
        if r in ("bass", "melody"):
            at = self.p.step + delay / self.p.step_samples
            self.notes.append((at, r, layer, 12.0 * math.log2(hz / HOME_HZ),
                               is_chord_tone(hz, self.spec.harmony, self.chord_i, self.style.harmony.colours)))

    def tune(self, view, L, degree: int) -> float:
        return chord_hz(self.spec.harmony, self.chord_i, view.node.role, view.node.base[L["name"]], degree,
                        self.style.harmony.colours)

    # --- once a bar ---------------------------------------------------------------------
    def bar(self) -> None:
        p = self.p
        steps = p._inst.steps_per_bar
        self._build(p.bar)
        if p.bar > 0:
            self._ecosystem()
            start = p.step - SCORE_BARS * steps
            self.notes = [n for n in self.notes if n[0] >= start]
            self.score, self.parts = melodic_score([n for n in self.notes if n[0] < p.step], steps, start,
                                                   self.style.harmony.weights)
        if p.bar % 4 == 0 and p.bar > 0 and self.pending is not None:
            self._load_combo(self.pending)              # a 4-bar line: a saved combination ...
        elif p.bar % 4 == 0 and self.next_style and p.bar > 0:
            self._set_style(self.next_style)            # ... or the style ...
        self.thr = threshold((p.now - self.chord_at) / p.sr, self.chord_s)
        if p.bar % 4 == 0:                              # ... the chord, the tempo
            if p.bar == 0:
                p._engine.events.emit((p.now, "style", self.style_name))     # for TouchDesigner
                self._space()
                self._chord(p)
            elif self.score >= self.thr:
                self.chord_i = (self.chord_i + 1) % CYCLE
                self.chord_at = p.now
                self.thr = 1.0
                self._chord(p)
            if self.spec.balance and p.bar % TEMPO_EVERY == 0 and len(self.busy_window) >= TEMPO_EVERY:
                self._tempo()
        p._engine.events.emit((p.now, "score", round(self.score, 3), round(self.thr, 3),
                               {k: round(v, 3) for k, v in self.parts.items()}))
        if p.bar > 0:
            p._engine.events.emit((p.now, "nodes", {r: (round(self.share[r], 3), round(self.energy[r], 3),
                                                       "playing" if self.playing[r] else "resting",
                                                       self.nodes[r].gid) for r in NODES},
                                   self.busy_window[-1] if self.busy_window else 0))
        self._publish()

    def _build(self, bar: int) -> None:
        """The build-up (a style's arc.enter): a part waits for its bar, then comes in FADE_DB down
        and rises to its level over fade_bars (a part on bar 0 opens at its level: a held note keeps
        the level it started at, so a faded opener stays quiet for its whole first note). From then on the ecosystem has it, as any other.
        A part the style does not name comes in now (so a switch to a style without one ends it)."""
        arc = self.style.arc
        for r in NODES:
            if self.entered[r] is None:
                if bar < arc.enter.get(r, 0):
                    continue
                self.entered[r] = bar
                self.playing[r], self.since[r], self.energy[r] = True, 0, 1.0
                self.age[r], self.recent[r] = 0, []
                self.p._engine.events.emit((self.p.now, "enter", r, self.nodes[r].gid))
            k = bar - self.entered[r]
            fade = -FADE_DB * (1.0 - k / arc.fade_bars) if arc.enter.get(r, 0) > 0 and 0 <= k < arc.fade_bars else 0.0
            if fade != self.fade_db[r]:
                self.fade_db[r] = fade
                self.nodes[r].set_knob(self.views[r], self.knob[r])

    def levels(self) -> None:
        """For TouchDesigner (osc/sender.py), on every step: the layers each node sounds on (none
        while it rests: the pump reads their levels as they are heard, so the event log stays the
        same at any block size), and whether this step starts a beat and a bar."""
        p = self.p
        slots = {r: tuple(self.slot_index[n] for n in SLOTS[r]) if self.playing[r] else () for r in NODES}
        spb = max(1, p._inst.steps_per_bar // p._inst.beats_per_bar)
        p._engine.events.emit((p.now, "nodestep", slots, int(p.step_in_bar % spb == 0), int(p.step_in_bar == 0)))

    def cycle_style(self) -> str:
        """The next style in STYLE_ORDER after the one asked for (or playing); it starts on the
        next 4-bar line. Asked again before then, it moves on one more."""
        order = [s for s in self.spec.order if s in self.spec.styles] or list(self.spec.styles)
        cur = self.next_style or self.style_name
        self.next_style = order[(order.index(cur) + 1) % len(order)] if cur in order else order[0]
        if self.next_style == self.style_name:
            self.next_style = None                      # all the way round: stay
        return self.next_style or self.style_name

    def _set_style(self, name: str) -> None:
        """Play in another style from this bar line: its tempo, pulse, chord hold, score, waves,
        levels, note counts and lengths. The organisms stay; newcomers will fit the style."""
        p = self.p
        self.next_style = None
        if name == self.style_name or name not in self.spec.styles:
            return
        self.style_name, self.style = name, self.spec.styles[name]
        self.chord_s = self.style.harmony.chord_s or self.spec.chord_s
        lo, hi = self.style.rhythm.bpm
        bpm = p._engine.transport.bpm
        p.set_bpm(self.style.rhythm.start_bpm or min(hi, max(lo, bpm)))
        self._arrive("pulse", self.nodes["pulse"].gid, self.spec.pulse_node(self.nodes["pulse"].gid, *self.spec.pulse_of(name)))
        for r in NODES:
            if self.playing[r]:
                self.nodes[r].set_knob(self.views[r], self.knob[r])
        self.busy_window = []                           # the tempo rule starts listening afresh
        self._space()
        p._engine.events.emit((p.now, "style", name))

    def _load_combo(self, c: dict) -> None:
        """A saved combination plays from this bar line: its organisms, style, tempo and chord.
        The main thread built its nodes and its pulse (every style's variant) beforehand."""
        p = self.p
        self.pending = None
        for r, (gid, node) in c["nodes"].items():
            old = self.nodes[r]
            if gid == old.gid or node is None:
                continue
            self._fade(r)
            self._arrive(r, gid, node, (c.get("info") or {}).get(r))
            self.offers[r] = None
            self.swaps.append((p.now, r, old.gid, gid, "loaded", list(self.info[r].get("parents", []))))
            p._engine.events.emit((p.now, "swap", r, old.gid, gid, "loaded"))
        style = c["style"] if c["style"] in self.spec.styles else self.style_name
        pulse = c.get("pulse")
        if pulse and pulse != self.nodes["pulse"].gid:
            self._arrive("pulse", pulse, self.spec.pulse_node(pulse, *self.spec.pulse_of(style)))
        if style != self.style_name:
            self._set_style(style)
        self.next_style = None
        if c.get("bpm"):
            lo, hi = self.style.rhythm.bpm
            p.set_bpm(min(hi, max(lo, float(c["bpm"]))))
        self.chord_i, self.chord_at, self.thr = int(c.get("chord", 0)) % CYCLE, p.now, 1.0
        self._chord(p)
        self.combo = c.get("name")
        p._engine.events.emit((p.now, "combo", c.get("name"), style))

    def _space(self) -> None:
        """The style's room around the group (phase 8's delay and reverb, when it plays)."""
        d = getattr(self.p._engine, "depth", None)
        if d is not None and hasattr(d, "set_space"):
            d.set_space(self.style.space.depth)

    def arc(self) -> float | None:
        """Where the style's slow energy curve is now (-1..1), or None if the style has none."""
        return self.style.arc.at(self.p.now / self.p.sr, self.spec.seed)

    def _chord(self, p) -> None:
        self.chords = (self.chords + [(p.now, self.chord_i)])[-12:]
        p._engine.events.emit((p.now, "chord", self.chord_i, self.spec.harmony.name(self.chord_i)))

    def _ecosystem(self) -> None:
        """Shares, motion, energy, who plays and who rests, and who is replaced."""
        p = self.p
        energy = p.layer_energy()                       # the bar before last, measured to the sample ...
        busy, self.busy_last = self.busy_last, self.busy  # ... and the notes of that same bar
        bar_s = 60.0 * p._inst.beats_per_bar / p._engine.transport.bpm
        self.busy_window = (self.busy_window + [sum(self.busy[r] for r in NODES)])[-TEMPO_EVERY:]
        self.busy = {r: 0 for r in ROLES}
        self._motion(bar_s)
        if energy is None or busy is None:
            return
        loud = {r: float(sum(energy[self.slot_index[n]] for n in SLOTS[r])) for r in NODES}
        tl, tb = sum(loud.values()), sum(busy[r] for r in NODES)
        bar_share = {r: 0.5 * (loud[r] / tl if tl > 0 else 0.0) + 0.5 * (busy[r] / tb if tb > 0 else 0.0)
                     for r in NODES}
        for r in NODES:
            self.share[r] += 0.25 * (bar_share[r] - self.share[r])     # about four bars of memory
        if not self.spec.balance:
            return
        even = 1.0 / len(NODES)
        m = self.motion["blend"]
        arc = self.arc()
        lived = None                                    # lived its life out, and its rest is over
        for r in NODES:
            if self.entered[r] is None:                 # still waiting for its bar (the build-up)
                continue
            self.age[r] += 1
            self.since[r] += 1
            self.energy[r] = spend(self.energy[r], self.playing[r], bar_share[r] / even)
            self.urge[r] = self.energy[r] + self.wiring[r] * (0.5 - m)
            if self.playing[r] and self.urge[r] < REST_AT:
                self.playing[r], self.since[r] = False, 0
                self._fade(r)
            elif not self.playing[r] and self.urge[r] > PLAY_AT:
                if lived is None and self.age[r] >= self.lifespan(r) and self._ready(r):
                    lived = r                           # its newcomer comes in instead, below
                else:
                    self.playing[r], self.since[r] = True, 0
            if self.playing[r]:                         # fresh: fuller; tired: softer, sparser
                k = (self.energy[r] - 0.5) + self.wiring[r] * (0.5 - m)
                if arc is not None:                     # the style's slow swell: fuller at its height
                    k += self.style.arc.depth * arc
                self.knob[r] = max(-1.0, min(1.0, k))
                self.nodes[r].set_knob(self.views[r], self.knob[r])
            self.recent[r] = (self.recent[r] + [self.energy[r]])[-2 * DEPLETED_BARS:]
        if arc is not None and self.style.arc.pulse and "pulse" in self.nodes:   # the pulse rises with the swell
            k = max(-1.0, min(1.0, self.style.arc.pulse_bias + self.style.arc.pulse * arc))
            self.knob["pulse"] = k
            self.nodes["pulse"].set_knob(self.views["pulse"], k)
        r = self.depleted()                             # one newcomer a bar, on the bar line; the others play on
        if not (r and self._swap(r, "depleted")) and lived:
            if not self._swap(lived, "lifespan"):
                self.playing[lived], self.since[lived] = True, 0     # nobody after all: it comes back
        for r in NODES:
            low = self.low(r)
            self.want[r] = self.age[r] >= self.lifespan(r) or (low is not None and low < DEPLETED)
            if not self.want[r] and self.offers[r] is not None:
                self.offers[r] = None                   # no longer due (the rate moved): a fresher one when it is

    def low(self, r: str):
        """The node's energy averaged over its last bars (pitched nodes: the better the melodic
        score, the more bars), or None while it is too new to judge."""
        n = int(round(DEPLETED_BARS * ((0.5 + self.score) if r in PITCHED else 1.0)))
        h = self.recent[r]
        return sum(h[-n:]) / n if len(h) >= n else None

    def depleted(self):
        """The node that has stayed depleted (the lowest, if any averages below DEPLETED), else None."""
        best = None
        for r in NODES:
            x = self.low(r)
            if x is not None and x < DEPLETED and (best is None or x < best[1]):
                best = (r, x)
        return best[0] if best else None

    def _motion(self, bar_s: float) -> None:
        """The group's motion: its note activity (0 = sparse, 1 = busy, by the style), blended
        with the picture's motion as far as TouchDesigner is linked and the loop is on."""
        lo, hi = self.style.rhythm.busy
        rate = (self.busy_window[-1] if self.busy_window else 0) / bar_s
        a = max(0.0, min(1.0, (rate - lo) / (hi - lo)))
        mo = self.motion
        mo["audio"] += 0.5 * (a - mo["audio"])          # about two bars of memory
        pic = self.p.picture()
        want = float(pic.get("weight", 0.0)) if pic else 0.0
        if pic:
            mo["picture"] = max(0.0, min(1.0, float(pic.get("motion", 0.5))))
        mo["weight"] += PICTURE_FADE * (want - mo["weight"])   # linked or lost: it eases, never jumps
        if mo["weight"] < 1e-3 and want == 0.0:
            mo["weight"] = 0.0
        mo["blend"] = (1.0 - mo["weight"]) * mo["audio"] + mo["weight"] * mo["picture"]

    def _tempo(self) -> None:
        p = self.p
        bar_s = 60.0 * p._inst.beats_per_bar / p._engine.transport.bpm
        rate = sum(self.busy_window) / (len(self.busy_window) * bar_s)
        lo, hi = self.style.rhythm.busy
        blo, bhi = self.style.rhythm.bpm
        bpm = p._engine.transport.bpm
        if rate > hi and bpm > blo:
            p.set_bpm(max(blo, bpm - TEMPO_STEP))
        elif rate < lo and bpm < bhi:
            p.set_bpm(min(bhi, bpm + TEMPO_STEP))

    def _publish(self) -> None:
        """What the window shows, rebuilt once a bar and swapped in whole (read from another thread)."""
        p = self.p
        sr = p.sr
        self.view = {
            "t": p.now / sr, "bar": p.bar, "steps": p._inst.steps_per_bar, "beats": p._inst.beats_per_bar, "cycle": CYCLE,
            "pulse": self.nodes["pulse"].gid,
            "nodes": {r: {"id": self.nodes[r].gid, "energy": round(self.energy[r], 3),
                          "state": "playing" if self.playing[r] else "resting", "since": self.since[r],
                          "age": self.age[r], "knob": round(self.knob[r], 3), "share": round(self.share[r], 3),
                          "urge": round(self.urge[r], 3), "wiring": round(self.wiring[r], 3),
                          "average": None if self.low(r) is None else round(self.low(r), 3),
                          "life": round(self.lifespan(r)), "gen": self.info[r].get("generation"),
                          "parents": self.info[r].get("parents", []), "ready": self.offers[r] is not None}
                      for r in NODES},
            "rate": round(self.rate, 3), "life_range": list(LIFE_BARS), "breeder": self.breeder,
            "breeder_note": self.breeder_note, "breeder_warn": self.breeder_warn,
            "style": self.style_name, "styles": list(self.spec.order), "next_style": self.next_style,
            "tempo_range": list(self.style.rhythm.bpm),
            "combo": self.combo, "pending": (self.pending or {}).get("name"),
            "motion": {k: round(v, 3) for k, v in self.motion.items()},
            "chord": [self.chord_i, self.spec.harmony.name(self.chord_i), self.spec.harmony.chords[self.chord_i % CYCLE][1]],
            "score": round(self.score, 3), "thr": round(min(1.0, self.thr), 3),
            "parts": {k: round(v, 3) for k, v in self.parts.items()},
            "swaps": [(t / sr, r, a, b, why, par) for t, r, a, b, why, par in self.swaps[-12:]],
            "n_swaps": len(self.swaps),
            "chords": [(t / sr, i) for t, i in self.chords],
            "layers": {name: r for r in ROLES for name in SLOTS[r]},
        }

    def status(self) -> str:
        centre, q = self.spec.harmony.chords[self.chord_i % CYCLE]
        on = sum(1 for r in NODES if self.playing[r])
        return (f"{self.style_name}  chord {self.chord_i + 1}/{CYCLE} {q}  score {self.score:.2f}/{min(1.0, self.thr):.2f}  "
                f"playing {on}/4  swaps {len(self.swaps)}")


def spend(energy: float, playing: bool, load: float) -> float:
    """One bar of a node's energy: playing costs COST x load (its share / an even share);
    resting restores RECOVER."""
    e = energy - COST * load if playing else energy + RECOVER
    return max(0.0, min(1.0, e))


def _rotation(donor: str, others) -> list:
    """The fixed list a role's newcomers come from offline: the donor and the others in turn
    (empty when there are no others: newcomers come only from the breeder)."""
    others = [g for g in others if g != donor]
    return [donor] + others if others else []


class Spec(types.SimpleNamespace):
    """What build_group decided, shared by every instance of the piece."""


def build_group(donors: dict, style: str = "idm", gains_db: dict | None = None, chord_s: float = 300.0,
                seed: int = 1, candidates: dict | None = None, balance: bool = True, rate: float = 0.5,
                styles: dict | None = None, order=None):
    """donors: role -> organism id, for all five roles. candidates: role -> ids that may be
    swapped in when no breeder offers a newcomer (default: the role pools; {r: []} for none).
    rate: the evolution rate, 0-1. styles: config.toml's [nodes.styles] (changes to STYLES).
    order: the styles Y moves between (default STYLE_ORDER). Returns a playable piece module."""
    gains_db = gains_db or {}
    missing = [r for r in ROLES if not donors.get(r)]
    if missing:
        raise ValueError(f"no organism chosen for {', '.join(missing)}")
    if candidates is None:
        candidates = {r: [gid for gid, *_ in rows] for r, rows in pools().items()}
    genomes = {}
    for r in ROLES:
        for gid in [donors[r]] + list(candidates.get(r, [])):
            if (r, gid) not in genomes:
                g = genomes[(r, gid)] = load_genome(gid)
                if not role_layers(g, r):
                    raise ValueError(f"{gid} has no {r} layer")
    blocks = style_objects(styles)
    if style not in blocks:
        raise ValueError(f"no style {style!r} (styles: {', '.join(blocks)})")
    lo, hi = blocks[style].rhythm.bpm
    clock = genomes[("pulse", donors["pulse"])]
    spec = Spec(donors=dict(donors), style=style, chord_s=float(chord_s), seed=int(seed), balance=balance,
                styles=blocks, order=tuple(order or STYLE_ORDER), bpm=blocks[style].rhythm.start_bpm or min(hi, max(lo, float(clock["bpm"]))),
                steps=int(clock.get("steps", 16)),
                harmony=Harmony(np.random.default_rng(int(seed)), float(chord_s), float(chord_s)),
                rate=float(rate), candidates={r: _rotation(donors[r], candidates.get(r, [])) for r in ROLES})

    def tune(view, L, degree):
        return view.group.tune(view, L, degree)

    built = {}

    def make_node(r, gid):
        if (r, gid) not in built:
            built[(r, gid)] = Node(r, gid, genomes[(r, gid)], spec.bpm, spec.steps, float(gains_db.get(r, 0.0)), tune)
        return built[(r, gid)]
    spec.make_node = make_node
    pulses = {}

    def pulse_node(gid, kind, gain=None):
        """The pulse donor's node playing pulse `kind` (the donor's own pattern, four on the floor, a
        heartbeat ...) at a style's pulse level (None: the first style's that plays that kind)."""
        g0 = first_gain.get(kind, 0.0)
        gain = g0 if gain is None else gain
        key = (gid, kind) if gain == g0 else (gid, kind, gain)   # (id, kind) as always; another level: its own
        if key not in pulses:
            pulses[key] = Node("pulse", gid, genomes.get(("pulse", gid)) or load_genome(gid), spec.bpm, spec.steps,
                               float(gains_db.get("pulse", 0.0)) + gain, tune, kind)
        return pulses[key]
    first_gain = {}
    for st in blocks.values():                          # each kind's level: the first style's that plays it
        first_gain.setdefault(st.rhythm.pulse, st.palette.gains_db.get("pulse", 0.0))
    spec.pulse_node = pulse_node
    spec.pulse_of = lambda name: (blocks[name].rhythm.pulse, blocks[name].palette.gains_db.get("pulse", 0.0))
    spec._pulse_cache = pulses                          # (id, kind[, level]) -> Node: built off the audio thread
    spec.new_node = lambda r, gid, g: Node(r, gid, g, spec.bpm, spec.steps, float(gains_db.get(r, 0.0)), tune)
    for r in ROLES:                                     # every candidate is built now, off the audio thread
        for gid in spec.candidates[r]:
            make_node(r, gid)
    for gid in {donors["pulse"], *spec.candidates["pulse"]}:  # and the pulse as every style plays it
        for st in blocks.values():
            pulse_node(gid, *spec.pulse_of(st.name))

    m = types.ModuleType("nodes")
    m.NAME = "nodes"
    m.BPM = spec.bpm
    m.SEED = spec.seed
    m.STEPS_PER_BAR = spec.steps
    m.LAYERS = [name for r in ROLES for name in SLOTS[r]]
    m.NOISE_BANDS = sorted({tuple(L["band"]) for n in [*built.values(), *pulses.values()] for L in n.layers
                            if L["voice"] == "noise" and L.get("band")})
    m.METER_LAYERS = True                               # each node's loudness is measured on its own
    m.BANDLIMIT = True                                  # clean high squares and pulses (IDEAS 3)
    m.STYLE = style
    m.SPEC = spec
    m.HARMONY = spec.harmony
    m.NODE_OF_LAYER = {name: r for r in ROLES for name in SLOTS[r]}

    def setup(p):
        p.state.group = Group(p, spec)

    def step(p):
        g = p.state.group
        if p.step_in_bar == 0:
            g.bar()
        g.levels()
        for r in ROLES:                                 # a resting node sits out; the pulse always plays
            if r == "pulse" or g.playing[r]:
                g.nodes[r].module.step(g.views[r])

    def status_text(p):
        g = getattr(p.state, "group", None)
        return g.status() if g else ""

    m.setup, m.step, m.status_text = setup, step, status_text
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
    from ..evo.population import history
    lin = history(EVO)                                  # the fossils too: most donors' records are there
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
