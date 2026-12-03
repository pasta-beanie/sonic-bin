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
Stage 3, the balance (Ashby's homeostat). Each node must keep its share of the whole (half
  loudness, half busyness) inside SHARE_BOUNDS. Each node has one intensity knob (more or fewer
  notes, louder or softer), and every bar every node's distance from an even share pushes on
  every knob through random weights. A node that stays out of bounds too long is swapped for the
  next organism of its role and arrives with new random weights (Ashby's stepping switch); the
  melodic score buys the pitched nodes patience. If the whole group stays too busy or too sparse,
  the pulse eases the tempo, TEMPO_STEP bpm at a time.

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

ROOT = Path(__file__).resolve().parents[2]
EVO = ROOT / "evo"

ROLES = ("pulse", "bass", "harmony", "melody", "texture")
NODES = ("bass", "harmony", "melody", "texture")       # the four around the pulse: they keep the balance
PITCHED = ("bass", "harmony", "melody")
ROLE_OF_VOICE = {"kick": "pulse", "bass": "bass", "drone": "harmony", "blip": "melody", "arp": "melody",
                 "click": "texture", "noise": "texture", "train": "texture"}
SLOTS = {"pulse": ("pulse",), "bass": ("bass",), "harmony": ("harm", "harm2"), "melody": ("mel", "mel2"),
         "texture": ("tex", "tex2")}                  # 8 layers in all, whoever plays them
STYLES = {"idm": {"bpm": (120.0, 170.0),
                  "weights": {"fit": 1.0, "motion": 1.0, "figures": 1.5, "pulse": 1.5},  # leans on rhythm and figures
                  "busy": (12.0, 21.0)}}              # notes per second the whole group stays between
                                                      # (3 Dec: 16 random groups played 14-21)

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
SHARE_BOUNDS = (0.1, 0.45)  # each node's share of the whole must stay inside these (the plan's 10-45 %)
SELF_WEIGHT = (-1.0, 0.5)  # how a knob answers its own node's share: mostly it corrects itself, but
                          # wired at random like Ashby's, a third of the time it feeds itself
CROSS_WEIGHT = 0.6        # how far the other nodes push it, either way
KNOB_RATE = 0.08          # how far one bar of pushing can move a knob (knobs run -1..1)
KNOB_DB = 6.0             # a knob at +-1: this many dB louder or softer ...
KNOB_ACTIVITY = 2.0       # ... and this many times more or fewer notes
PATIENCE_BARS = 16        # out of bounds this long: swapped (pitched nodes: x 0.5-1.5 by the score)
GRACE_BARS = 8            # a node that just arrived can't be swapped yet
TEMPO_EVERY = 8           # bars between tempo checks
TEMPO_STEP = 2.0          # bpm


def load_genome(gid: str) -> dict:
    """A living, bookmarked, archived or founding organism by id."""
    for folder in ("genomes", "bookmarks", "archive", "founders"):
        p = EVO / folder / f"{gid}.toml"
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
def node_genome(g: dict, role: str, bpm: float, steps: int, gain_db: float) -> dict:
    """The donor's layers of one role, renamed to the role's slots, as a genome of their own."""
    mine = role_layers(g, role)
    if not mine:
        raise ValueError(f"{g.get('id', '?')} has no {role} layer")
    layers = []
    for k, L in enumerate(mine):
        L = copy.deepcopy(L)
        L["name"] = SLOTS[role][k]
        L["level"] = min(0.6, float(L.get("level", 0.2)) * 10.0 ** (gain_db / 20.0))
        if role == "harmony":                           # voice v sounds chord tone v (root, third, fifth ...)
            L["degrees"] = list(range(len(L.get("degrees") or [0])))
        layers.append(L)
    return {"id": str(g.get("id", "node")), "seed": int(g.get("seed", 1)), "bpm": bpm, "steps": steps,
            "tuning": {"system": "just", "root_hz": 110.0, "ratios": [1.0]},
            "structure": {"cut_per_bar": 0.0, "cut_steps": [1, 2], "drift_cents": 0.0,
                          "breath_bars": int(g.get("structure", {}).get("breath_bars", 0))},
            "cyber": {}, "form": {}, "layer": layers}


class Node:
    """One organism in one role: its own module, the home register of each of its layers, and
    its knob (which scales its layers' levels and its activity)."""

    def __init__(self, role: str, gid: str, g: dict, bpm: float, steps: int, gain_db: float, tune):
        self.role, self.gid = role, gid
        self.genome = node_genome(g, role, bpm, steps, gain_db)
        root = float(g["tuning"]["root_hz"])
        self.base = {L["name"]: root * 2.0 ** int(L.get("octave", 0)) for L in self.genome["layer"]}
        self.module = build_module(self.genome, tune=tune)
        self.layers = self.module.GENOME["layer"]
        self.level0 = [float(L["level"]) for L in self.layers]

    def set_knob(self, view, k: float) -> None:
        for L, lv in zip(self.layers, self.level0):
            L["level"] = lv * 10.0 ** (KNOB_DB * k / 20.0)
        view.fx["activity"] = KNOB_ACTIVITY ** k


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
        self.group.note(self, layer, hz, k.get("delay", 0))
        return self._p.blip(layer, hz, *a, **k)

    def chip(self, layer, hz, *a, **k):
        self.group.note(self, layer, hz, k.get("delay", 0))
        return self._p.chip(layer, hz, *a, **k)

    def tone(self, layer, hz=None, amp=None, **k):
        if hz is not None and amp:
            self.group.note(self, layer, hz, k.get("delay", 0))
        return self._p.tone(layer, hz=hz, amp=amp, **k)


class Group:
    """The running group (one per playing instance): who plays, the chord, the score, the knobs."""

    def __init__(self, p, spec):
        self.p, self.spec = p, spec
        self.rng = np.random.default_rng(spec.seed + 7)
        self.style = STYLES[spec.style]
        self.chord_i, self.chord_at = 0, 0
        self.score, self.parts, self.thr = 0.0, {}, 1.0
        self.notes: list = []
        self.busy = {r: 0 for r in ROLES}               # notes this bar, per role
        self.busy_last = None                           # ... and last bar
        self.busy_window: list = []                     # notes per bar, the whole group
        self.nodes, self.views = {}, {}
        self.knob = {r: 0.0 for r in NODES}
        self.share = {r: 1.0 / len(NODES) for r in NODES}
        self.out = {r: 0 for r in NODES}
        self.age = {r: 0 for r in NODES}
        self.W = {r: self._weights(r) for r in NODES}
        self.pending_swap = None
        self.swaps: list = []
        self.used = {r: [spec.donors[r]] for r in ROLES}
        self.slot_index = {name: p._inst.layer(name).index for r in ROLES for name in SLOTS[r]}
        self.bpm = float(spec.bpm)
        for r in ROLES:
            self._arrive(r, spec.donors[r])

    # --- who plays -------------------------------------------------------------------
    def _weights(self, r: str) -> dict:
        """How node r's knob answers every node's distance from an even share, wired at random:
        it mostly corrects itself, and the others push it either way (some make room, some follow)."""
        return {o: float(self.rng.uniform(*SELF_WEIGHT)) if o == r else float(self.rng.uniform(-CROSS_WEIGHT, CROSS_WEIGHT))
                for o in NODES}

    def _arrive(self, r: str, gid: str) -> None:
        node = self.spec.make_node(r, gid)
        view = NodeView(self.p, node, self)
        node.module.setup(view)
        self.nodes[r], self.views[r] = node, view
        if r in NODES:
            self.knob[r] = 0.0
            node.set_knob(view, 0.0)
            self.out[r], self.age[r] = 0, 0

    def _swap(self, r: str) -> None:
        old = self.nodes[r]
        pool = [g for g in self.spec.candidates[r] if g != old.gid]
        if not pool:
            return                                      # nobody else plays this role
        fresh = [g for g in pool if g not in self.used[r]]
        if not fresh:                                   # everyone has played: start the round again
            self.used[r] = [old.gid]
            fresh = pool
        gid = fresh[0]
        self.used[r].append(gid)
        e = self.p._engine
        for name in SLOTS[r]:                           # the old node's held notes fade out
            idx = self.slot_index[name]
            for (li, v) in list(e.tones):
                if li == idx:
                    self.p.tone(name, amp=0.0, voice=v, ramp=self.p.ms(1500))
        self._arrive(r, gid)
        self.W[r] = self._weights(r)
        self.swaps.append((self.p.now, r, old.gid, gid))
        e.events.emit((self.p.now, "swap", r, old.gid, gid))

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
            self._balance()
            start = p.step - SCORE_BARS * steps
            self.notes = [n for n in self.notes if n[0] >= start]
            self.score, self.parts = melodic_score([n for n in self.notes if n[0] < p.step], steps, start,
                                                   self.style["weights"])
        self.thr = threshold((p.now - self.chord_at) / p.sr, self.spec.chord_s)
        if p.bar % 4 == 0:                              # a 4-bar line: the chord, a swap, the tempo
            if p.bar == 0:
                p._engine.events.emit((p.now, "chord", self.chord_i, self.spec.harmony.name(self.chord_i)))
            elif self.score >= self.thr:
                self.chord_i = (self.chord_i + 1) % CYCLE
                self.chord_at = p.now
                self.thr = 1.0
                p._engine.events.emit((p.now, "chord", self.chord_i, self.spec.harmony.name(self.chord_i)))
            if self.spec.balance and self.pending_swap:
                self._swap(self.pending_swap)
                self.pending_swap = None
            if self.spec.balance and p.bar % TEMPO_EVERY == 0 and len(self.busy_window) >= TEMPO_EVERY:
                self._tempo()
        p._engine.events.emit((p.now, "score", round(self.score, 3), round(self.thr, 3),
                               {k: round(v, 3) for k, v in self.parts.items()}))
        if p.bar > 0:
            p._engine.events.emit((p.now, "nodes", {r: (round(self.share[r], 3), round(self.knob[r], 3),
                                                       self.nodes[r].gid) for r in NODES},
                                   self.busy_window[-1] if self.busy_window else 0))

    def _balance(self) -> None:
        """Shares, pushes on the knobs, and who has been out of bounds too long."""
        p = self.p
        energy = p.layer_energy()                       # the bar before last, measured to the sample ...
        busy, self.busy_last = self.busy_last, self.busy  # ... and the notes of that same bar
        self.busy_window = (self.busy_window + [sum(self.busy.values())])[-TEMPO_EVERY:]
        self.busy = {r: 0 for r in ROLES}
        if energy is None or busy is None:
            return
        loud = {r: float(sum(energy[self.slot_index[n]] for n in SLOTS[r])) for r in NODES}
        tl, tb = sum(loud.values()), sum(busy[r] for r in NODES)
        if tl <= 0.0 and tb <= 0:
            return
        for r in NODES:
            s = 0.5 * (loud[r] / tl if tl > 0 else 0.0) + 0.5 * (busy[r] / tb if tb > 0 else 0.0)
            self.share[r] += 0.25 * (s - self.share[r])         # about four bars of memory
        if not self.spec.balance:
            return
        even = 1.0 / len(NODES)
        dev = {r: (self.share[r] - even) / even for r in NODES}
        lo, hi = SHARE_BOUNDS
        for r in NODES:
            push = sum(self.W[r][o] * dev[o] for o in NODES)
            self.knob[r] = max(-1.0, min(1.0, self.knob[r] + KNOB_RATE * push))
            self.nodes[r].set_knob(self.views[r], self.knob[r])
            self.age[r] += 1
            self.out[r] = self.out[r] + 1 if not lo <= self.share[r] <= hi else 0
        found = None if self.pending_swap else self.too_much()
        if found:
            self.pending_swap = found[0]
            self.out[found[1]] = 0                      # the new group gets its own time

    def too_much(self):
        """Once a node has been out of bounds too long: (who goes, whose bounds they were), else
        None. A node above its bounds goes; a node drowned out with its knob all the way up means
        the loudest is too much for the group; a node that fades otherwise goes itself. Pitched
        nodes get more patience the higher the melodic score; a newcomer gets GRACE_BARS."""
        lo = SHARE_BOUNDS[0]
        loudest = max(NODES, key=lambda o: self.share[o])
        best = None
        for r in NODES:
            who = loudest if (self.share[r] < lo and self.knob[r] >= 0.9) else r
            patience = PATIENCE_BARS * ((0.5 + self.score) if who in PITCHED else 1.0)
            x = self.out[r] / patience
            if x >= 1.0 and self.age[who] >= GRACE_BARS and (best is None or x > best[2]):
                best = (who, r, x)
        return best[:2] if best else None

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

    def status(self) -> str:
        centre, q = self.spec.harmony.chords[self.chord_i % CYCLE]
        return (f"chord {self.chord_i + 1}/{CYCLE} {q}  score {self.score:.2f}/{min(1.0, self.thr):.2f}  "
                f"swaps {len(self.swaps)}")


class Spec(types.SimpleNamespace):
    """What build_group decided, shared by every instance of the piece."""


def build_group(donors: dict, style: str = "idm", gains_db: dict | None = None, chord_s: float = 300.0,
                seed: int = 1, candidates: dict | None = None, balance: bool = True):
    """donors: role -> organism id, for all five roles. candidates: role -> ids that may be
    swapped in (default: the role pools). Returns a playable piece module."""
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
    lo, hi = STYLES[style]["bpm"]
    clock = genomes[("pulse", donors["pulse"])]
    spec = Spec(donors=dict(donors), style=style, chord_s=float(chord_s), seed=int(seed), balance=balance,
                bpm=min(hi, max(lo, float(clock["bpm"]))), steps=int(clock.get("steps", 16)),
                harmony=Harmony(np.random.default_rng(int(seed)), float(chord_s), float(chord_s)),
                candidates={r: [donors[r]] + [g for g in candidates.get(r, []) if g != donors[r]] for r in ROLES})

    def tune(view, L, degree):
        return view.group.tune(view, L, degree)

    built = {}

    def make_node(r, gid):
        if (r, gid) not in built:
            built[(r, gid)] = Node(r, gid, genomes[(r, gid)], spec.bpm, spec.steps, float(gains_db.get(r, 0.0)), tune)
        return built[(r, gid)]
    spec.make_node = make_node
    for r in ROLES:                                     # every candidate is built now, off the audio thread
        for gid in spec.candidates[r]:
            make_node(r, gid)

    m = types.ModuleType("nodes")
    m.NAME = "nodes"
    m.BPM = spec.bpm
    m.SEED = spec.seed
    m.STEPS_PER_BAR = spec.steps
    m.LAYERS = [name for r in ROLES for name in SLOTS[r]]
    m.NOISE_BANDS = sorted({tuple(L["band"]) for n in built.values() for L in n.layers
                            if L["voice"] == "noise" and L.get("band")})
    m.METER_LAYERS = True                               # each node's loudness is measured on its own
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
        for r in ROLES:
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
    try:
        lin = json.loads((EVO / "lineage.json").read_text())
    except (OSError, ValueError):
        lin = {}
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
