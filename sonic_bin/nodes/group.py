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

ROOT = Path(__file__).resolve().parents[2]
EVO = ROOT / "evo"

ROLES = ("pulse", "bass", "harmony", "melody", "texture")
NODES = ("bass", "harmony", "melody", "texture")       # the four around the pulse: they keep the balance
PITCHED = ("bass", "harmony", "melody")
ROLE_OF_VOICE = {"kick": "pulse", **PART_OF_VOICE}
SLOTS = {"pulse": ("pulse", "pulse2"), "bass": ("bass",), "harmony": ("harm", "harm2"), "melody": ("mel", "mel2"),
         "texture": ("tex", "tex2")}                  # 9 layers in all, whoever plays them (pulse2: chip's snare)
# A style is how the group plays its organisms (docs/plan-four-nodes.md, stage 4), never a change
# to an organism. Every value can be changed in config.toml [nodes.styles.<name>] (open taste calls).
#   bpm, start_bpm   the tempo range the tempo rule keeps to, and where a switch to the style starts
#   busy             notes per second the whole group stays between (motion and the tempo rule)
#   chord_s          how long a chord holds before a GOOD score earns the change (None: [nodes] chord_s)
#   weights          what the melodic score leans on
#   pulse            "own" (the donor's pattern), "four" (kick on every beat, snare on 2 and 4),
#                    "heartbeat" (a soft kick on 1 and 3)
#   gains_db, activity, length   per role: level, how many notes (x), how long they ring (x)
#   waves            per role: the wave pitched notes are played on (else the organism's own)
#   bounce           bass notes alternate octaves
STYLES = {
    "idm": {"bpm": (120.0, 170.0), "start_bpm": None, "chord_s": None, "pulse": "own",
            "weights": {"fit": 1.0, "motion": 1.0, "figures": 1.5, "pulse": 1.5},   # leans on rhythm and figures
            "busy": (9.0, 16.0),       # (4 Dec, with 2-bar rests: 10 random groups, motion held neutral,
                                       # played 9-16 in the middle half of their bars)
            "gains_db": {}, "activity": {}, "length": {}, "waves": {}, "bounce": False},
    "ambient": {"bpm": (60.0, 84.0), "start_bpm": 72.0, "chord_s": 480.0, "pulse": "heartbeat",
                "weights": {"fit": 2.0, "motion": 1.5, "figures": 0.5, "pulse": 0.25},  # chord fit, long smooth lines
                "busy": (2.0, 6.0),
                "gains_db": {"pulse": -10.0, "harmony": 3.0, "texture": -4.0},
                "activity": {"bass": 0.5, "melody": 0.45, "texture": 0.3},
                "length": {"bass": 3.0, "melody": 4.0, "texture": 2.0},
                "waves": {"melody": "sine", "bass": "triangle"}, "bounce": False},
    "chip": {"bpm": (120.0, 160.0), "start_bpm": 140.0, "chord_s": 120.0, "pulse": "four",
             "weights": {"fit": 1.5, "motion": 0.5, "figures": 2.0, "pulse": 1.0},   # catchy figures, clear fit
             "busy": (10.0, 20.0),
             "gains_db": {"harmony": -4.0, "texture": -3.0},
             "activity": {"melody": 1.3, "texture": 0.7},
             "length": {"melody": 0.7, "bass": 0.8},
             "waves": {"melody": "pulse", "bass": "square"}, "bounce": True},
}
STYLE_ORDER = ("idm", "ambient", "chip")             # the habitat's Y key cycles them (config.toml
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

# the scale each chord quality implies (just intonation), for bass and melody
SCALES = {
    "major": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 15 / 8),
    "minor": (1.0, 9 / 8, 6 / 5, 4 / 3, 3 / 2, 8 / 5, 9 / 5),
    "sus4": (1.0, 9 / 8, 4 / 3, 3 / 2, 5 / 3, 16 / 9),
    "seventh": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 7 / 4),
    "minor7": (1.0, 9 / 8, 6 / 5, 4 / 3, 3 / 2, 5 / 3, 9 / 5),
    "add9": (1.0, 9 / 8, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 15 / 8),
}
# the chord's own tones within one octave, for harmony
CHORD_TONES = {q: tuple(sorted({r for r in rs if r < 2.0})) for q, rs in QUALITIES.items()}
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


def chord_hz(harmony: Harmony, i: int, role: str, base_hz: float, degree: int) -> float:
    """The pitch of `degree` on chord i, for a layer of `role` whose donor sat at base_hz."""
    centre, q = harmony.chords[i % CYCLE]
    rs = CHORD_TONES[q] if role == "harmony" else SCALES[q]
    k = round(math.log2(base_hz / centre))              # the donor's register, on this chord ...
    lo, hi = ROLE_RANGE.get(role, (20.0, 20000.0))
    while centre * 2.0 ** k < lo:                       # ... inside its role's window
        k += 1
    while centre * 2.0 ** k >= hi and centre * 2.0 ** (k - 1) >= lo:
        k -= 1
    return centre * 2.0 ** k * rs[degree % len(rs)] * 2.0 ** (degree // len(rs))


def is_chord_tone(hz: float, harmony: Harmony, i: int) -> bool:
    centre, q = harmony.chords[i % CYCLE]
    x = math.log2(hz / centre) % 1.0
    return any(min(abs(x - math.log2(r) % 1.0), 1.0 - abs(x - math.log2(r) % 1.0)) < 0.01 for r in QUALITIES[q])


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
    The pulse plays its loudest kick; pulse = "four" or "heartbeat" (a style) sets its pattern,
    and "four" adds a snare on 2 and 4."""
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
    beat = max(1, steps // 4)
    if role == "pulse" and pulse == "four":
        layers[0]["pattern"] = {"kind": "every", "n": beat, "offset": 0}
        layers.append({"name": SLOTS["pulse"][1], "voice": "noise", "level": min(0.6, 0.16 * 10.0 ** (gain_db / 20.0)),
                       "length_ms": 70.0, "band": [1800, 7000], "pan": 0.0,
                       "pattern": {"kind": "every", "n": 2 * beat, "offset": beat}})
    elif role == "pulse" and pulse == "heartbeat":
        layers[0]["pattern"] = {"kind": "every", "n": 2 * beat, "offset": 0}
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
        st = view.group.style
        db = KNOB_DB * k + st["gains_db"].get(self.role, 0.0)
        for L, lv in zip(self.layers, self.level0):
            L["level"] = lv * 10.0 ** (db / 20.0)
        view.fx["activity"] = KNOB_ACTIVITY ** k * st["activity"].get(self.role, 1.0)
        view.fx["length"] = st["length"].get(self.role, 1.0)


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

    def click(self, layer, *a, **k):
        self.group.busy[self.node.role] += 1
        return self._p.click(layer, *a, **k)

    def noise(self, layer, *a, **k):
        self.group.busy[self.node.role] += 1
        return self._p.noise(layer, *a, **k)

    def train(self, layer, *a, **k):
        self.group.busy[self.node.role] += 1
        return self._p.train(layer, *a, **k)

    def blip(self, layer, hz, *a, **k):
        w = self.group.style["waves"].get(self.node.role)
        if w in ("sine", "square", "pulse"):
            k["wave"], k["duty"] = w, 0.25 if w == "pulse" else 0.5
        self.group.note(self, layer, hz, k.get("delay", 0))
        return self._p.blip(layer, hz, *a, **k)

    def chip(self, layer, hz, *a, **k):
        st = self.group.style
        w = st["waves"].get(self.node.role)
        if w and w != "sine":
            k["wave"] = w
        if st["bounce"] and self.node.role == "bass":
            self.state.bounce = not getattr(self.state, "bounce", True)
            hz *= 2.0 if self.state.bounce else 1.0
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
        self.chord_s = self.style["chord_s"] or spec.chord_s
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
        for r in ROLES:
            self._arrive(r, spec.donors[r], spec.pulse_node(spec.donors[r], self.style["pulse"]) if r == "pulse" else None)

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
                               is_chord_tone(hz, self.spec.harmony, self.chord_i)))

    def tune(self, view, L, degree: int) -> float:
        return chord_hz(self.spec.harmony, self.chord_i, view.node.role, view.node.base[L["name"]], degree)

    # --- once a bar ---------------------------------------------------------------------
    def bar(self) -> None:
        p = self.p
        steps = p._inst.steps_per_bar
        if p.bar > 0:
            self._ecosystem()
            start = p.step - SCORE_BARS * steps
            self.notes = [n for n in self.notes if n[0] >= start]
            self.score, self.parts = melodic_score([n for n in self.notes if n[0] < p.step], steps, start,
                                                   self.style["weights"])
        if p.bar % 4 == 0 and p.bar > 0 and self.pending is not None:
            self._load_combo(self.pending)              # a 4-bar line: a saved combination ...
        elif p.bar % 4 == 0 and self.next_style and p.bar > 0:
            self._set_style(self.next_style)            # ... or the style ...
        self.thr = threshold((p.now - self.chord_at) / p.sr, self.chord_s)
        if p.bar % 4 == 0:                              # ... the chord, the tempo
            if p.bar == 0:
                p._engine.events.emit((p.now, "style", self.style_name))     # for TouchDesigner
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
        self.chord_s = self.style["chord_s"] or self.spec.chord_s
        lo, hi = self.style["bpm"]
        bpm = p._engine.transport.bpm
        p.set_bpm(self.style["start_bpm"] or min(hi, max(lo, bpm)))
        self._arrive("pulse", self.nodes["pulse"].gid, self.spec.pulse_node(self.nodes["pulse"].gid, self.style["pulse"]))
        for r in NODES:
            if self.playing[r]:
                self.nodes[r].set_knob(self.views[r], self.knob[r])
        self.busy_window = []                           # the tempo rule starts listening afresh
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
            self._arrive("pulse", pulse, self.spec.pulse_node(pulse, self.spec.styles[style]["pulse"]))
        if style != self.style_name:
            self._set_style(style)
        self.next_style = None
        if c.get("bpm"):
            lo, hi = self.style["bpm"]
            p.set_bpm(min(hi, max(lo, float(c["bpm"]))))
        self.chord_i, self.chord_at, self.thr = int(c.get("chord", 0)) % CYCLE, p.now, 1.0
        self._chord(p)
        self.combo = c.get("name")
        p._engine.events.emit((p.now, "combo", c.get("name"), style))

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
        lived = None                                    # lived its life out, and its rest is over
        for r in NODES:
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
                self.knob[r] = max(-1.0, min(1.0, (self.energy[r] - 0.5) + self.wiring[r] * (0.5 - m)))
                self.nodes[r].set_knob(self.views[r], self.knob[r])
            self.recent[r] = (self.recent[r] + [self.energy[r]])[-2 * DEPLETED_BARS:]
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
        lo, hi = self.style["busy"]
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
        lo, hi = self.style["busy"]
        blo, bhi = self.style["bpm"]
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
            "tempo_range": list(self.style["bpm"]),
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
    blocks = style_blocks(styles)
    if style not in blocks:
        raise ValueError(f"no style {style!r} (styles: {', '.join(blocks)})")
    lo, hi = blocks[style]["bpm"]
    clock = genomes[("pulse", donors["pulse"])]
    spec = Spec(donors=dict(donors), style=style, chord_s=float(chord_s), seed=int(seed), balance=balance,
                styles=blocks, order=tuple(order or STYLE_ORDER), bpm=blocks[style]["start_bpm"] or min(hi, max(lo, float(clock["bpm"]))),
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

    def pulse_node(gid, kind):
        """The pulse donor's node as a style plays it (its own pattern, four on the floor, a heartbeat)."""
        if (gid, kind) not in pulses:
            pulses[(gid, kind)] = Node("pulse", gid, genomes.get(("pulse", gid)) or load_genome(gid), spec.bpm, spec.steps,
                                       float(gains_db.get("pulse", 0.0)) + blocks_gain(kind), tune, kind)
        return pulses[(gid, kind)]

    def blocks_gain(kind):
        return next((st["gains_db"].get("pulse", 0.0) for st in blocks.values() if st["pulse"] == kind), 0.0)
    spec.pulse_node = pulse_node
    spec._pulse_cache = pulses                          # (id, kind) -> Node: built off the audio thread
    spec.new_node = lambda r, gid, g: Node(r, gid, g, spec.bpm, spec.steps, float(gains_db.get(r, 0.0)), tune)
    for r in ROLES:                                     # every candidate is built now, off the audio thread
        for gid in spec.candidates[r]:
            make_node(r, gid)
    for gid in {donors["pulse"], *spec.candidates["pulse"]}:  # and the pulse as every style plays it
        for st in blocks.values():
            pulse_node(gid, st["pulse"])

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
    m.DEPTH = "space"                                   # the nodes replace phase 8's bed, pulse and texture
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
