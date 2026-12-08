"""The four-node group (5 Dec: the ambient instrument; the chip group, with its pulse, beat grid
and melodic score, retired: git tag before-retire-chip).

Four nodes, one per component of an ambient soundscape: drone, pad, texture, accents. Each node is
one organism (an ambient genome, sonic_bin/evo/genome.py) playing only its component, all on one
Soundscape (sonic_bin/evo/organism.py): one harmony and one weather.

  The harmony  the drone organism's root and mode (or the world's mode), a chord on one of its
               degrees that drifts every chord_s seconds (the world's range) by voice-leading:
               shared tones hold, the rest crossfade.
  The weather  two slow swells (the world's), each component a little after the other: levels,
               the pad's brightness, how often clouds and accents come.
  The world    the style (sonic_bin/styles/): component levels, weather, room, mode, a field bed,
               the opening build (drone and texture first, the pad, then the accents).
  The clock    one step a second, a bar of four: it schedules (bar lines are where swaps
               and saved combinations change), it is never heard. No pulse, no beat.

Evolution. Each organism has a lifespan in bars, set by the evolution rate (0 = most of a set,
1 = about 90 s). Once it has lived it out, the node wants a newcomer: sonic_bin/nodes/evolution.py
offers one (Group.offer: from the world's population, bred by the Pi); it comes in on the next bar line,
crossfading over XFADE_S while the other three play on. A new drone brings its own root and mode:
every part follows it, voice-led. Offline, with no breeder, the group offers itself the next of its
`candidates` (Candidates) the same way: one path for every newcomer.
"""
from __future__ import annotations

import copy
import math
import types
from dataclasses import dataclass, field
from typing import NamedTuple

import numpy as np

from ..evo.genome import validate
from ..evo.population import EVO  # noqa: F401  (nodes/combos.py's)
from ..evo.view import find_genome
from ..evo.organism import BPM, LAYERS, PARTS, STEPS_PER_BAR, Soundscape, set_space
from ..styles import REGISTRY
from ..styles.base import SILENT_DB, db as base_db  # noqa: F401  (SILENT_DB: tests')
from .beds import WorldBeds, prepare as prepare_washes
from .key import on_grid, related_root, with_root


ROLES = NODES = ("drone", "pad", "texture", "accents")
SLOTS = {r: LAYERS[r] for r in ROLES}                # the layers each node sounds on
XFADE_S = 8.0               # a newcomer crossfades with the one it replaces over this long
OPEN_S = 6.0                # the opening parts rise over this long
# Quorum sensing (8 Dec, the world's quorum = true): how a part's loudness over a bar (K-weighted, dB, its own
# layers) reads as activity 0-1, how much of it is its own busyness, and how fast things move
QUORUM_DB = (-48.0, -30.0)  # this quiet reads 0, this loud 1
QUORUM_BUSY = 0.25          # the share of a part's activity that is how busy it is (Part.busy), the rest its loudness
QUORUM_HEAR_S = 8.0         # activity is the last few seconds: smoothed over about this long
QUORUM_IN_S, QUORUM_OUT_S = 8.0, 12.0   # a part comes in, and backs off, over about this long
# What a part hears as "the room": the others now, and its own signal lingering (as a cell senses its own
# autoinducer too). Without its own, a part that is in has no reason ever to leave: the first 10-minute
# run (8 Dec) lost the pad at 2:08 for good. With it, a part that has played a while hears the room fill,
# backs off, and comes back once its own signal has faded: its two genes set how long it plays and rests.
QUORUM_OTHERS, QUORUM_SELF = 0.5, 0.6
QUORUM_LINGER_S = 60.0      # a part's own signal builds and fades over about this long
LIFE_BARS = (675, 60)       # an organism's lifespan (bars of 4 s) at evolution rate 0 and 1: ~45 min, ~4 min (6 Dec: at ~90 s
                            # the live session swapped every 25 s; nothing settled long enough to become itself)
LIFE_JITTER = 0.25          # each arrival lives +-this share longer or shorter, so the four don't leave together
FIRST_LIFE = (0.25, 1.0)    # the opening four live this share of a span (6 Dec: all born together, nothing changed for
                            # the first ~8 min of a set; Ben: "getting static")


db = base_db                                       # (tests')


def style_objects(overrides: dict | None = None) -> dict:
    """{name: Style}: the registered worlds with config.toml's [nodes.styles.<name>] laid over them."""
    return {name: st.from_block((overrides or {}).get(name) or {}) for name, st in REGISTRY.items()}


def load_genome(gid: str) -> dict:
    """An organism by id: in the home population (living, bookmarked, archived, founders), or evo/'s."""
    return find_genome(gid)


class Node:
    """One organism playing one component."""

    def __init__(self, role: str, gid: str, g: dict):
        self.role, self.gid = role, gid
        self.genome = validate(g)[0]
        self.part = PARTS[role](self.genome)        # (a texture's recording is loaded now: off the audio thread)


@dataclass(frozen=True)
class Offer:
    """A newcomer for one part, built (Group.build); the group takes it at a bar line once its part
    is due."""
    gid: str
    node: Node
    info: dict = field(default_factory=dict)


class Candidates:
    """Offline, with no breeder: the fixed list of newcomers for each part, taken in turn (those not
    yet played first, then round again)."""

    def __init__(self, ids: dict, donors: dict):
        self.ids = {r: list(ids.get(r, [])) for r in ROLES}
        self.used = {r: [donors[r]] for r in ROLES}

    def next(self, r: str, playing: str) -> str | None:
        pool = [g for g in self.ids[r] if g != playing]
        if not pool:
            return None
        fresh = [g for g in pool if g not in self.used[r]]
        if not fresh:                               # everyone has played: round again
            self.used[r] = [playing]
            fresh = pool
        self.used[r].append(fresh[0])
        return fresh[0]


@dataclass(frozen=True)
class Pending:
    """A saved combination to play from the next bar line (L), or four newcomers at once (the page's
    "new sound" button, N): its world, and a built node for each part that changes (role -> (id, node)).
    why: what the swaps say (loaded / new sound)."""
    style: str
    nodes: dict
    name: str
    chord: int = 0
    info: dict = field(default_factory=dict)
    why: str = "loaded"


class Swap(NamedTuple):
    at: int                     # sample
    role: str
    old: str
    new: str
    why: str                    # lifespan, loaded
    parents: list


class Snapshot(NamedTuple):
    """What plays now, as a saved combination records it (nodes/combos.py)."""
    style: str
    chord: int
    chord_name: str
    nodes: dict                 # role -> id


@dataclass(eq=False)
class Seat:
    """One part of the group: the node playing it, when it came in, how long it lives, where it comes
    from, and the newcomer on offer for it. A node is due a newcomer once its age reaches its lifespan
    (Group.lifespan)."""
    node: Node
    life: float                                 # its share of a lifespan (the opening four: less, apart)
    entered: int | None = None                  # the bar it came in on (None: it waits to come in)
    age: int = 0                                # bars since it came in or arrived
    info: dict = field(default_factory=dict)    # where it comes from: parents, generation
    offer: Offer | None = None                  # a newcomer, taken once this one is due
    kicked: bool = False                        # Ben kicked it out on the habitat page: due now

    @property
    def playing(self) -> bool:
        return self.entered is not None


class Group:
    """The running group: who plays (a Seat for each part), the soundscape, the world. It plays on
    the audio thread; the main thread (nodes/console.py) reads it and hands it things only through
    the methods under "the main thread's", and what they hand over is taken at the next bar line."""

    def __init__(self, p, spec):
        self.p, self.spec = p, spec
        self.rng = np.random.default_rng(spec.seed + 7)
        self.motion = {"picture": 0.5, "weight": 0.0, "blend": 0.0, "activity": 1.0}
        self.slot_index = {name: p._inst.layer(name).index for r in ROLES for name in SLOTS[r]}
        self.style_name = spec.style
        self.style = spec.styles[spec.style]
        self.pending: Pending | None = None         # a saved combination (L), built by the main thread
        self.combo = None
        self.seats = {r: Seat(Node(r, spec.donors[r], copy.deepcopy(spec.genomes[spec.donors[r]])),
                              life=float(self.rng.uniform(*FIRST_LIFE))) for r in ROLES}   # the opening four leave early, apart
        d = self.seats["drone"].node
        d.genome = with_root(d.genome, on_grid(float(d.genome["tuning"]["root_hz"])))
        prepare_washes(spec.styles, d.genome, p.sr, spec.seed, self.seats["pad"].node.genome)   # its washes, now
        self.sc = Soundscape(self._tuning(), self.style.weather.genome(), spec.seed)
        self.rate = float(spec.rate)
        self.breeder = False
        self.breeder_note, self.breeder_warn = "", False
        self.candidates = Candidates(spec.candidates, spec.donors)
        self.swaps: list = []                       # of Swap
        self.chords: list = []
        self.beds = WorldBeds(p, spec.seed, XFADE_S)        # the world's field bed and washes
        self.started = False
        self.view: dict = {}
        self.couple = {"strength": 0.0, "scale": 1.0}   # the drone making room in the texture (Couple)
        self.couple_log: list = []                       # (t, drone dB, wanted 0-1, smoothed, density scale)
        self.wires: dict = {}                            # the homeostat's wiring: part -> (level dB, room send x); {}: untouched
        self.quorum = {r: 1.0 for r in ROLES}            # quorum sensing: each part's gain now (1: in, 0: backed off)
        self.q_want = {r: 1.0 for r in ROLES}            # ... and where it is heading
        self.activity = {r: 0.0 for r in ROLES}          # each part's activity over the last few seconds, 0-1
        self.linger = {r: 0.0 for r in ROLES}            # ... and its own signal, lingering (QUORUM_LINGER_S)
        self.q_log: list = []                            # (t, part, "in" or "out", the others' activity, its threshold)
        self._pushed: dict = {}                          # what the engine was last told (part -> (gain, send))

    def _in(self) -> list:
        """The parts playing now, as (part, seat)."""
        return [(r, s) for r, s in self.seats.items() if s.playing]

    # --- the harmony and the world -------------------------------------------------------
    def _tuning(self) -> dict:
        t = dict(self.seats["drone"].node.genome["tuning"])
        if self.style.mode:
            t["mode"] = self.style.mode
        return t

    def _gains(self) -> None:
        for r, s in self.seats.items():
            s.node.part.world = self.style.for_part(r, self.spec.gains_db.get(r, 0.0))

    def _space(self) -> None:
        set_space(self.p, dict(self.style.space.depth))

    def _beds(self) -> None:
        """The world's field bed and washes, for the world, drone and texture playing now."""
        p = self.p

        def wait(r):                                # samples until r comes in (0 once it plays)
            return 0 if self.seats[r].playing else self.enter(r) * STEPS_PER_BAR * p.sr * 60.0 / BPM
        self.beds.apply(self.style, self.seats["drone"].node.genome, self.seats["texture"].node.genome, wait,
                        self.seats["pad"].node.genome)

    def _xfade(self) -> float:
        return min(12.0, max(4.0, self.seats["pad"].node.genome["pad"]["attack_s"]))

    def _chord_change(self, xfade_s: float) -> None:
        p = self.p
        for _, s in self._in():
            s.node.part.chord(p, self.sc, xfade_s)
        self.chords = (self.chords + [(p.now, self.sc.degree)])[-12:]
        p._engine.events.emit((p.now, "chord", self.sc.degree, self.sc.name()))

    # --- every step (a second) ----------------------------------------------------------
    def step(self) -> None:
        p = self.p
        t = p.now / p.sr
        if not self.started:
            self.started = True
            self._gains()
            self._space()
            self.sc.move(t)
            p._engine.events.emit((p.now, "style", self.style_name))
            p._engine.events.emit((p.now, "chord", self.sc.degree, self.sc.name()))
            self.chords.append((p.now, self.sc.degree))
            self._beds()
        if p.step_in_bar == 0:
            self.bar()
        elif self.sc.due(t):
            self.sc.move(t)
            self._chord_change(self._xfade())
        for _, s in self._in():
            s.node.part.tick(p, self.sc)
        self.beds.tick(self.sc, t)
        self._picture()
        self._wire_engine()
        self.levels()

    def _picture(self) -> None:
        """Live, with the TD loop on, all four hear the picture (each value 0.5 = as usual for it,
        weighted by the coupling). Motion: the accents come more often when it is busy (x0.5-x2,
        gliding over ~5 s) and the drone lifts a little, slowly (-2..+2 dB over ~20 s). Edges: a
        detailed picture brings the texture's clouds more often (x0.5-x2, ~5 s). Brightness: a bright
        picture opens the pad (-0.2..+0.2 of its brightness, ~10 s). Offline there is no picture:
        everything stays as bred."""
        pic = self.p.picture() if hasattr(self.p, "picture") else None
        unit = lambda x: min(1.0, max(0.0, float(x)))      # noqa: E731  (nan lands on 0)
        m, e, b, w = ((unit(pic.get("motion", 0.5)), unit(pic.get("edges", 0.5)), unit(pic.get("brightness", 0.5)),
                       unit(pic.get("weight", 0.0))) if pic else (0.5, 0.5, 0.5, 0.0))
        sc = self.sc
        sc.activity += 0.2 * (2.0 ** (2.0 * (m - 0.5) * w) - sc.activity)
        sc.clouds = getattr(sc, "clouds", 1.0) + 0.2 * (2.0 ** (2.0 * (e - 0.5) * w) - getattr(sc, "clouds", 1.0))
        sc.glow = getattr(sc, "glow", 0.0) + 0.1 * (0.4 * (b - 0.5) * w - getattr(sc, "glow", 0.0))
        sc.lift = getattr(sc, "lift", 1.0) + 0.05 * (10.0 ** (4.0 * (m - 0.5) * w / 20.0) - getattr(sc, "lift", 1.0))
        self.motion = {"picture": round(m, 3), "weight": round(w, 3), "blend": round(w, 3),
                       "activity": round(sc.activity, 3), "edges": round(e, 3), "brightness": round(b, 3),
                       "clouds": round(sc.clouds, 3), "glow": round(sc.glow, 3),
                       "lift_db": round(20.0 * math.log10(sc.lift), 2)}

    def levels(self) -> None:
        """For TouchDesigner (osc/sender.py), every step: the layers each node sounds on (none while
        it waits to come in). The pump reads their levels from the layer meter as they are heard."""
        p = self.p
        slots = {r: tuple(self.slot_index[n] for n in SLOTS[r]) if s.playing else () for r, s in self.seats.items()}
        p._engine.events.emit((p.now, "nodestep", slots))

    # --- once a bar (4 s) ---------------------------------------------------------------
    def _quorum(self, e) -> None:
        """Every bar, with the world's quorum on: nobody conducts. Each part's activity is its loudness
        over the bar just played (its own layers, before the room) and how busy it is, smoothed over
        the last few seconds. A part hears the room: the others' mean activity now, and its own
        signal lingering from the last minute. Under its organism's quorum gene less half its
        hysteresis gene it comes in; over the gene plus half the hysteresis it backs off; in between
        it stays as it is. The world's exempt parts (the drone) are always in.
        Off: nothing is read and everything is exactly as before."""
        if not self.style.quorum:
            return
        p = self.p
        n = STEPS_PER_BAR * p.sr * 60.0 / BPM
        dt = n / p.sr
        lo, hi = QUORUM_DB
        k = 1.0 - math.exp(-dt / QUORUM_HEAR_S)
        for r, s in self.seats.items():
            if e is None or not s.playing:
                now = 0.0
            else:
                power = sum(float(e[self.slot_index[name]]) for name in SLOTS[r]) / max(1.0, n)
                loud = min(1.0, max(0.0, (10 * math.log10(max(1e-12, power)) - lo) / (hi - lo)))
                now = (1.0 - QUORUM_BUSY) * loud + QUORUM_BUSY * s.node.part.busy() * self.quorum[r]
            self.activity[r] += (now - self.activity[r]) * k
            self.linger[r] += (self.activity[r] - self.linger[r]) * (1.0 - math.exp(-dt / QUORUM_LINGER_S))
        t = p.now / p.sr
        for r, s in self.seats.items():
            if r in self.style.quorum_exempt or not s.playing:
                self.q_want[r] = 1.0
            else:
                g = s.node.genome[r]
                others = [self.activity[o] for o in ROLES if o != r]
                crowd = QUORUM_OTHERS * sum(others) / len(others) + QUORUM_SELF * self.linger[r]
                thr, half = float(g["quorum"]), 0.5 * float(g["quorum_hyst"])
                want = 1.0 if crowd < thr - half else 0.0 if crowd > thr + half else self.q_want[r]
                if want != self.q_want[r]:
                    self.q_want[r] = want
                    self.q_log = (self.q_log + [(round(t, 1), r, "in" if want else "out", round(crowd, 3), round(thr, 3))])[-500:]
                    p._engine.events.emit((p.now, "quorum", r, "in" if want else "out", round(crowd, 3), round(thr, 3)))
            want = self.q_want[r]
            tau = QUORUM_IN_S if want > self.quorum[r] else QUORUM_OUT_S
            q = self.quorum[r] + (want - self.quorum[r]) * (1.0 - math.exp(-dt / tau))
            self.quorum[r] = want if abs(want - q) < 0.01 else q

    def _wire_engine(self) -> None:
        """Every step: each part's level (the homeostat's wiring x its quorum gain) and room send, to
        the engine when they changed. Neither in use: the engine is never told anything."""
        if not self.wires and not self.style.quorum:
            return
        for r in ROLES:
            level_db, send = self.wires.get(r, (0.0, 1.0))
            want = (round(10.0 ** (level_db / 20.0) * self.quorum[r], 5), send)
            if self._pushed.get(r, (1.0, 1.0)) != want:
                self.p._engine.wire(r, *want)
                self._pushed[r] = want

    def _couple(self, e=None) -> None:
        """Every bar: the drone's loudness over the bar just played (its own layer, before the room),
        mapped to 0..1 by the world's Couple, smoothed (faster up than down, by elapsed time), thins the
        texture's clouds: density x max(floor, 1 - amount x strength), from the bred density each time.
        amount 0 (or no Couple): nothing is read and the texture is exactly as before."""
        c = self.style.couple
        tex = self.seats["texture"].node.part
        if c is None or c.amount <= 0.0:
            tex.density_scale = 1.0
            return
        p = self.p
        n = STEPS_PER_BAR * p.sr * 60.0 / BPM
        if e is None or not self.seats["drone"].playing:
            dbv = None                                  # no reading yet, or the drone not in: no pressure
        else:
            idx = [self.slot_index[name] for name in SLOTS["drone"]]
            power = sum(float(e[i]) for i in idx) / max(1.0, n)
            dbv = 10 * math.log10(max(1e-12, power))
        want, cur, scale = c.step(self.couple["strength"], dbv, n / p.sr)
        tex.density_scale = scale
        self.couple = {"strength": round(cur, 4), "scale": round(scale, 4)}
        self.couple_log = (self.couple_log + [(round(p.now / p.sr, 2), None if dbv is None else round(dbv, 2),
                                               round(want, 3), round(cur, 3), round(scale, 3))])[-2000:]

    def bar(self) -> None:
        p = self.p
        c = self.style.couple
        e = (p.layer_energy() if hasattr(p, "layer_energy") and (self.style.quorum or (c is not None and c.amount > 0.0))
             else None)                             # the bar just played, each layer (read once, for both)
        self._couple(e)
        self._quorum(e)
        self._build(p.bar)
        if p.bar > 0 and self.pending is not None:
            self._load_combo(self.pending)
        if p.bar > 0:
            self._lives()
        t = p.now / p.sr
        if p.bar > 0 and self.sc.due(t):
            self.sc.move(t)
            self._chord_change(self._xfade())
        sw = {r: round((self.sc.swell(t, r) + 1) / 2, 3) for r in ROLES}
        p._engine.events.emit((p.now, "nodes", {r: (round(20 * math.log10(max(1e-6, self.level(r))), 1), sw[r],
                                                     self.state(r), s.node.gid) for r, s in self.seats.items()},
                               round(sum(sw.values()) / 4, 3)))
        self._publish()

    def silent(self, r: str) -> str | None:
        """None while part r's organism is heard; else what plays in its place (the world says:
        Style.silent). A vote there would judge something nobody hears (goal loop, 6-7 Dec)."""
        return self.style.silent(r, self.seats[r].node.genome, self.spec.gains_db.get(r, 0.0))

    def influence(self, r: str) -> str:
        """direct, indirect or none (Style.influence): only "direct" earns votes."""
        return self.style.influence(r, self.seats[r].node.genome, self.spec.gains_db.get(r, 0.0))

    def level(self, r: str) -> float:
        """The node's level now (its world gain x the weather), 1 = as bred; 0 while it waits to come in."""
        s = self.seats[r]
        return s.node.part.gain * self.sc.knob(self.p.now / self.p.sr, r) if s.playing else 0.0

    def state(self, r: str) -> str:
        return "playing" if self.seats[r].playing else "waiting"

    def _build(self, bar: int) -> None:
        """The opening: each component comes in on its bar (the world's enter), rising over fade_bars."""
        p = self.p
        for r, s in self.seats.items():
            if not s.playing and bar >= self.enter(r):
                s.entered = bar
                fade = OPEN_S if bar == 0 else self.style.fade_bars * STEPS_PER_BAR
                s.node.part.begin(p, self.sc, fade)
                p._engine.events.emit((p.now, "enter", r, s.node.gid))

    def enter(self, r: str) -> int:
        """The bar this part comes in on: the world's opening build (judged: all at once)."""
        return 0 if self.spec.judge else self.style.enter.get(r, 0)

    def lifespan(self, r: str) -> float:
        slow, fast = LIFE_BARS
        return slow * (fast / slow) ** max(0.0, min(1.0, self.rate)) * self.seats[r].life

    def _is_due(self, r: str) -> bool:
        s = self.seats[r]
        return s.playing and (s.kicked or s.age >= self.lifespan(r))

    def _lives(self) -> None:
        """Ages, and one newcomer a bar at most: the one longest past its span."""
        due = []
        for r, s in self._in():
            s.age += 1
            over = s.age - self.lifespan(r)
            if s.kicked:
                over = float("inf")                 # kicked out: first in line
            if over >= 0:
                due.append((over, r))
            else:
                s.offer = None                      # no longer due (the rate moved)
        for _, r in sorted(due, reverse=True):
            s = self.seats[r]
            if s.offer is None and (gid := self.candidates.next(r, s.node.gid)):
                self.offer(r, gid, self.spec.genomes[gid])      # offline: the next on the fixed list
            if s.offer is not None:
                self._arrive(r, s.offer, "kicked out" if s.kicked else "lifespan")
                break

    def _arrive(self, r: str, offer: Offer, why: str) -> None:
        """The newcomer takes part r over (why: lifespan, loaded): a fresh seat, crossfading in if r
        plays."""
        p = self.p
        s = self.seats[r]
        old = s.node
        s.node, s.age, s.offer, s.info = offer.node, 0, None, dict(offer.info)
        s.kicked = False
        s.life = float(self.rng.uniform(1 - LIFE_JITTER, 1 + LIFE_JITTER))
        self._gains()
        if s.playing:                               # (else it comes in on its own bar)
            self._crossfade(r, old, offer.node)
        self.swaps.append(Swap(p.now, r, old.gid, offer.gid, why, list(s.info.get("parents", []))))
        p._engine.events.emit((p.now, "swap", r, old.gid, offer.gid, why))

    def _crossfade(self, r: str, old: Node, node: Node) -> None:
        p = self.p
        old.part.end(p, node.part.fade(XFADE_S))   # it leaves as slowly as the newcomer comes in (a drone's attack
                                                    # is up to 20 s; leaving in 8 s left a hole, smooth swaps 6 Dec)
        if r == "drone":                            # a new drone brings its mode, and a related root: everyone follows
            self.key_move(node)                     # built in key; this only matters if the key moved since
            self.sc.retune(self._tuning())
            node.part.begin(p, self.sc, XFADE_S)
            for o, s in self._in():
                if o != "drone":
                    s.node.part.chord(p, self.sc, XFADE_S)
        else:
            node.part.begin(p, self.sc, XFADE_S)
        if r in ("texture", "drone") or (r == "pad" and self.style.wash_by_pad):
            self._beds()

    def key_move(self, node) -> None:
        """A drone newcomer plays in the key nearest its own that is related to the current one. Done
        when it is built (Group.build, which builds its washes there); again as it arrives, which
        changes nothing unless another drone moved the key in between (its washes are then built in
        the background: nodes/beds.py)."""
        root = related_root(self.sc.root, float(node.genome["tuning"]["root_hz"]))
        if abs(root - float(node.genome["tuning"]["root_hz"])) > 1e-6:
            node.genome = with_root(node.genome, root)

    # --- saved combinations (S / L) ----------------------------------------------------
    def _load_combo(self, c: Pending) -> None:
        p = self.p
        self.pending = None
        for r, (gid, node) in c.nodes.items():
            if gid != self.seats[r].node.gid and node is not None:
                self._arrive(r, Offer(gid, node, dict(c.info.get(r) or {})), c.why)
        self.combo = c.name
        p._engine.events.emit((p.now, "combo", c.name, self.style_name))

    # --- the main thread's: what it reads, and what it hands over ----------------------
    def playing(self) -> dict:
        """Who plays each part now (part -> id)."""
        return {r: s.node.gid for r, s in self.seats.items()}

    def due(self) -> list:
        """The parts whose organism has lived its span and that have no newcomer on offer yet."""
        return [r for r, s in self.seats.items() if s.offer is None and self._is_due(r)]

    def here(self) -> set:
        """Everyone playing or on offer: one organism, one place."""
        return {s.node.gid for s in self.seats.values()} | {s.offer.gid for s in self.seats.values() if s.offer}

    def world(self) -> str:
        """The world playing (one since 6 Dec evening: ambient)."""
        return self.style_name

    def snapshot(self) -> Snapshot:
        return Snapshot(self.style_name, int(self.sc.degree), self.sc.name(), self.playing())

    def build(self, r: str, gid: str, genome: dict) -> Node:
        """A node for part r, built now (live: on the main thread, never the audio thread's). A drone
        is moved to the related key and its washes are built. Raises if it can't be built."""
        node = Node(r, gid, copy.deepcopy(genome))
        if r == "drone":
            self.key_move(node)
            prepare_washes(self.spec.styles, node.genome, self.p.sr, self.spec.seed)
        elif r == "pad" and self.style.wash_by_pad:    # the wash stretched from its voice, built now (main thread)
            prepare_washes(self.spec.styles, self.seats["drone"].node.genome, self.p.sr, self.spec.seed, node.genome)
        elif r == "texture":                        # its bed's filter, designed now and not at the bar line
            node.part.world = self.style.for_part(r, self.spec.gains_db.get(r, 0.0))
            node.part.prepare(self.p.sr)
        return node

    def kick(self, r: str, gid: str) -> bool:
        """Ben kicked part r's organism out: it is due a newcomer now (it leaves at the next bar line
        once one is offered, crossfading as usual). False if gid no longer plays r. An offer already
        made for r stays (it is someone else)."""
        s = self.seats[r]
        if s.node.gid != gid:
            return False
        s.kicked = True
        return True

    def offer(self, r: str, gid: str, genome: dict, info: dict | None = None) -> None:
        """A newcomer for part r, built now; the group takes it once the old one is due, at a bar line."""
        self.seats[r].offer = Offer(gid, self.build(r, gid, genome), dict(info or {}))

    def wire(self, r: str, level_db: float, send: float) -> None:
        """The homeostat's (nodes/homeostat.py): part r's level and its send to the shared room glide
        to these over a few seconds (the group tells the engine at its next step: _wire_engine)."""
        self.wires = {**self.wires, r: (round(float(level_db), 2), round(float(send), 3))}

    def queue(self, combo: Pending) -> None:
        """A saved combination, from the next bar line."""
        self.pending = combo

    def saved_as(self, name: str) -> None:
        """The four playing were saved as this combination (the page shows it)."""
        self.combo = name

    def set_rate(self, rate: float) -> None:
        self.rate = float(rate)

    def set_breeder(self, alive: bool, note: str = "", warn: bool = False) -> None:
        """What the page says about the breeder."""
        self.breeder, self.breeder_note, self.breeder_warn = bool(alive), note, bool(warn)

    def fill_info(self, info) -> None:
        """Where each organism playing comes from (info(id): parents, generation), for those not told
        yet (the opening four)."""
        for s in self.seats.values():
            if not s.info:
                s.info = info(s.node.gid)

    # --- what the window and TouchDesigner see ----------------------------------------
    def _publish(self) -> None:
        p = self.p
        sr = p.sr
        t = p.now / sr
        sp = self.style.space.depth
        self.view = {
            "t": t, "bar": p.bar, "steps": STEPS_PER_BAR,
            "nodes": {r: {"id": s.node.gid, "state": self.state(r),
                          "level_db": round(20 * math.log10(max(1e-6, self.level(r))), 1),
                          "energy": round((self.sc.swell(t, r) + 1) / 2, 3),
                          "busy": round(s.node.part.busy(), 3),
                          "age": s.age, "life": round(self.lifespan(r)),
                          "gen": s.info.get("generation"), "parents": s.info.get("parents", []),
                          "ready": s.offer is not None, "silent": self.silent(r), "influence": self.influence(r)}
                      for r, s in self.seats.items()},
            "swell": round(sum((self.sc.swell(t, r) + 1) / 2 for r in ROLES) / 4, 3),
            "motion": dict(self.motion), "couple": dict(self.couple), "wires": dict(self.wires),
            "quorum": {r: {"gain": round(self.quorum[r], 3), "want": self.q_want[r], "activity": round(self.activity[r], 3)}
                       for r in ROLES} if self.style.quorum else None,
            "rate": round(self.rate, 3), "life_range": list(LIFE_BARS), "breeder": self.breeder,
            "breeder_note": self.breeder_note, "breeder_warn": self.breeder_warn,
            "style": self.style_name,
            "about": self.style.about, "weather": self.style.weather.genome(),
            "combo": self.combo, "pending": self.pending.name if self.pending else None,
            "chord": [self.sc.degree, self.sc.name(), self._tuning()["mode"]],
            "root_hz": round(self.sc.root, 2),
            "next_chord_s": round(max(0.0, self.sc.next_at - t), 1),
            "space": {"reverb_s": sp.get("reverb_seconds"), "delay_s": list(sp.get("delay_beats", ())),
                      "to_reverb": sp.get("delay_to_reverb")},
            "swaps": [(w.at / sr, w.role, w.old, w.new, w.why, w.parents) for w in self.swaps[-12:]],
            "n_swaps": len(self.swaps),
            "chords": [(a / sr, i) for a, i in self.chords],
            "layers": {name: r for r in ROLES for name in SLOTS[r]},
        }

    def status(self) -> str:
        return (f"{self.style_name}  chord {self.sc.name()} of {self._tuning()['mode']} on {self.sc.root:.0f} Hz  "
                f"playing {len(self._in())}/4  swaps {len(self.swaps)}")


@dataclass(frozen=True)
class Spec:
    """What build_group decided, shared by every instance of the piece (each Group builds its own
    nodes from it)."""
    donors: dict                # part -> id
    style: str
    seed: int
    styles: dict                # name -> Style
    gains_db: dict
    rate: float
    candidates: dict            # part -> ids, offline (Candidates)
    judge: bool
    genomes: dict               # id -> validated genome, for the donors and candidates


def build_group(donors: dict, style: str = "ambient", gains_db: dict | None = None, seed: int = 1,
                candidates: dict | None = None, rate: float = 0.5, styles: dict | None = None,
                genomes: dict | None = None, judge: bool = False, **_retired):
    """donors: component -> organism id, for all four. candidates: component -> ids that may be swapped
    in when no breeder offers a newcomer (None or {}: none). rate: the evolution rate, 0-1. styles:
    config.toml's [nodes.styles]. genomes: id -> genome for organisms
    not (or not yet) on disk. judge: the pre-listen's way (evo/audition.py): this world only, all four from the first bar.
    Returns a playable piece module. Raises if an organism can't be found or isn't a genome."""
    missing = [r for r in ROLES if not donors.get(r)]
    if missing:
        raise ValueError(f"no organism chosen for {', '.join(missing)}")
    blocks = style_objects(styles)
    if style not in blocks:
        raise ValueError(f"no style {style!r} (styles: {', '.join(blocks)})")
    if judge:
        blocks = {style: blocks[style]}
    cands = {r: [g for g in (candidates or {}).get(r, []) if g != donors[r]] for r in ROLES}
    cands = {r: ([donors[r]] + cands[r]) if cands[r] else [] for r in ROLES}
    given = dict(genomes or {})
    found = {gid: validate(given[gid] if gid in given else load_genome(gid))[0]   # read now, off the audio thread
             for gid in {*donors.values(), *(g for ids in cands.values() for g in ids)}}
    spec = Spec(donors=dict(donors), style=style, seed=int(seed), styles=blocks, gains_db=dict(gains_db or {}),
                rate=float(rate), candidates=cands, judge=bool(judge), genomes=found)

    m = types.ModuleType("nodes")
    m.NAME = "nodes"
    m.BPM = BPM
    m.SEED = spec.seed
    m.STEPS_PER_BAR = STEPS_PER_BAR
    m.BEATS_PER_BAR = STEPS_PER_BAR
    m.LAYERS = [name for r in ROLES for name in SLOTS[r]]
    m.DEPTH_PARTS = {name: r for r in ROLES for name in SLOTS[r]}
    m.STYLE = style
    m.SPEC = spec
    m.NODE_OF_LAYER = {name: r for r in ROLES for name in SLOTS[r]}
    m.METER_LAYERS = True                               # each node's loudness is measured on its own

    def setup(p):
        p.state.group = Group(p, spec)

    def step(p):
        p.state.group.step()

    def status_text(p):
        g = getattr(p.state, "group", None)
        return g.status() if g else ""

    m.setup, m.step, m.status_text = setup, step, status_text
    return m
