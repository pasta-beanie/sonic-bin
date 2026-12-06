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
  The clock    one step a second, a bar of four: it schedules (bar lines are where swaps, worlds
               and saved combinations change), it is never heard. No pulse, no beat.

Evolution. Each organism has a lifespan in bars, set by the evolution rate (0 = most of a set,
1 = about 90 s). Once it has lived it out, the node wants a newcomer: sonic_bin/nodes/evolution.py
puts one in `offers` (from the world's population, bred by the Pi); it comes in on the next bar line,
crossfading over XFADE_S while the other three play on. A new drone brings its own root and mode:
every part follows it, voice-led. Offline, with no breeder, newcomers come from `candidates`.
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
from ..styles import ORDER, REGISTRY
from ..styles.base import db as base_db
from .beds import WorldBeds, prepare as prepare_washes
from .key import on_grid, related_root, with_root


ROLES = NODES = ("drone", "pad", "texture", "accents")
SLOTS = {r: LAYERS[r] for r in ROLES}                # the layers each node sounds on
STYLE_ORDER = ORDER
XFADE_S = 8.0               # a newcomer crossfades with the one it replaces over this long
OPEN_S = 6.0                # the opening parts rise over this long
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
    """A newcomer for one part, built on the main thread; the group takes it at a bar line once its
    part is due."""
    gid: str
    node: Node
    info: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Pending:
    """A saved combination to play from the next bar line (L): its world, and a built node for each
    part that changes (role -> (id, node))."""
    style: str
    nodes: dict
    name: str
    chord: int = 0
    info: dict = field(default_factory=dict)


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


class Group:
    """The running group: who plays, the soundscape, the world. It plays on the audio thread; the
    main thread (nodes/console.py) reads it and hands it things only through the methods under
    "the main thread's", and what they hand over is taken at the next bar line."""

    def __init__(self, p, spec):
        self.p, self.spec = p, spec
        self.rng = np.random.default_rng(spec.seed + 7)
        self.motion = {"picture": 0.5, "weight": 0.0, "blend": 0.0, "activity": 1.0}
        self.slot_index = {name: p._inst.layer(name).index for r in ROLES for name in SLOTS[r]}
        self.style_name = spec.style
        self.style = spec.styles[spec.style]
        self.next_style = None                      # asked for (Y): from the next bar line
        self.pending: Pending | None = None         # a saved combination (L), built by the main thread
        self.combo = None
        self.nodes = {r: spec.make_node(r, spec.donors[r]) for r in ROLES}
        d = self.nodes["drone"]
        d.genome = with_root(d.genome, on_grid(float(d.genome["tuning"]["root_hz"])))
        prepare_washes(spec.styles, d.genome, p.sr, spec.seed)     # its washes on that root, now
        self.sc = Soundscape(self._tuning(), self.style.weather.genome(), spec.seed)
        self.entered = {r: None for r in ROLES}     # the bar each came in on (None: not yet)
        self.age = {r: 0 for r in ROLES}
        self.life = {r: float(self.rng.uniform(*FIRST_LIFE)) for r in ROLES}   # the opening four leave early, apart
        self.rate = float(spec.rate)
        self.info = {r: {} for r in ROLES}
        self.want = {r: False for r in ROLES}
        self.offers: dict = {r: None for r in ROLES}    # role -> Offer
        self.breeder = False
        self.breeder_note, self.breeder_warn = "", False
        self.used = {r: [spec.donors[r]] for r in ROLES}
        self.swaps: list = []                       # of Swap
        self.chords: list = []
        self.beds = WorldBeds(p, spec.seed, XFADE_S)        # the world's field bed and washes
        self.started = False
        self.view: dict = {}

    # --- the harmony and the world -------------------------------------------------------
    def _tuning(self) -> dict:
        t = dict(self.nodes["drone"].genome["tuning"])
        if self.style.mode:
            t["mode"] = self.style.mode
        return t

    def _gains(self) -> None:
        for r in ROLES:
            self.nodes[r].part.world = self.style.for_part(r, self.spec.gains_db.get(r, 0.0))

    def _space(self) -> None:
        set_space(self.p, dict(self.style.space.depth))

    def _beds(self) -> None:
        """The world's field bed and washes, for the world, drone and texture playing now."""
        p = self.p

        def wait(r):                                # samples until r comes in (0 once it plays)
            return 0 if self.entered.get(r) is not None else self.enter(r) * STEPS_PER_BAR * p.sr * 60.0 / BPM
        self.beds.apply(self.style, self.nodes["drone"].genome, self.nodes["texture"].genome, wait)

    def _xfade(self) -> float:
        return min(12.0, max(4.0, self.nodes["pad"].genome["pad"]["attack_s"]))

    def _chord_change(self, xfade_s: float) -> None:
        p = self.p
        for r in ROLES:
            if self.entered[r] is not None:
                self.nodes[r].part.chord(p, self.sc, xfade_s)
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
        for r in ROLES:
            if self.entered[r] is not None:
                self.nodes[r].part.tick(p, self.sc)
        self.beds.tick(self.sc, t)
        self._picture()
        self.levels()

    def _picture(self) -> None:
        """Live, with the TD loop on: a busy picture brings the accents more often, a still one less
        (x0.5-x2 at full coupling), gliding over ~5 s. Offline there is no picture: 1."""
        pic = self.p.picture() if hasattr(self.p, "picture") else None
        m, w = (float(pic.get("motion", 0.5)), float(pic.get("weight", 0.0))) if pic else (0.5, 0.0)
        target = 2.0 ** (2.0 * (min(1.0, max(0.0, m)) - 0.5) * min(1.0, max(0.0, w)))
        self.sc.activity += 0.2 * (target - self.sc.activity)
        self.motion = {"picture": round(m, 3), "weight": round(w, 3), "blend": round(w, 3),
                       "activity": round(self.sc.activity, 3)}

    def levels(self) -> None:
        """For TouchDesigner (osc/sender.py), every step: the layers each node sounds on (none while
        it waits to come in). The pump reads their levels from the layer meter as they are heard."""
        p = self.p
        slots = {r: tuple(self.slot_index[n] for n in SLOTS[r]) if self.entered[r] is not None else () for r in ROLES}
        p._engine.events.emit((p.now, "nodestep", slots))

    # --- once a bar (4 s) ---------------------------------------------------------------
    def bar(self) -> None:
        p = self.p
        self._build(p.bar)
        if p.bar > 0 and self.pending is not None:
            self._load_combo(self.pending)
        elif p.bar > 0 and self.next_style:
            self._set_style(self.next_style)
        if p.bar > 0:
            self._lives()
        t = p.now / p.sr
        if p.bar > 0 and self.sc.due(t):
            self.sc.move(t)
            self._chord_change(self._xfade())
        sw = {r: round((self.sc.swell(t, r) + 1) / 2, 3) for r in ROLES}
        p._engine.events.emit((p.now, "nodes", {r: (round(20 * math.log10(max(1e-6, self.level(r))), 1), sw[r],
                                                     self.state(r), self.nodes[r].gid) for r in ROLES},
                               round(sum(sw.values()) / 4, 3)))
        self._publish()

    def level(self, r: str) -> float:
        """The node's level now (its world gain x the weather), 1 = as bred; 0 while it waits to come in."""
        if self.entered[r] is None:
            return 0.0
        return self.nodes[r].part.gain * self.sc.knob(self.p.now / self.p.sr, r)

    def state(self, r: str) -> str:
        return "waiting" if self.entered[r] is None else "playing"

    def _build(self, bar: int) -> None:
        """The opening: each component comes in on its bar (the world's enter), rising over fade_bars."""
        p = self.p
        for r in ROLES:
            if self.entered[r] is None and bar >= self.enter(r):
                self.entered[r] = bar
                fade = OPEN_S if bar == 0 else self.style.fade_bars * STEPS_PER_BAR
                self.nodes[r].part.begin(p, self.sc, fade)
                p._engine.events.emit((p.now, "enter", r, self.nodes[r].gid))

    def enter(self, r: str) -> int:
        """The bar this part comes in on: the world's opening build (judged: all at once)."""
        return 0 if self.spec.judge else self.style.enter.get(r, 0)

    def lifespan(self, r: str) -> float:
        slow, fast = LIFE_BARS
        return slow * (fast / slow) ** max(0.0, min(1.0, self.rate)) * self.life[r]

    def _lives(self) -> None:
        """Ages, and one newcomer a bar at most: the one longest past its span."""
        due = []
        for r in ROLES:
            if self.entered[r] is None:
                continue
            self.age[r] += 1
            over = self.age[r] - self.lifespan(r)
            self.want[r] = over >= 0
            if not self.want[r] and self.offers[r] is not None:
                self.offers[r] = None               # no longer due (the rate moved)
            if over >= 0:
                due.append((over, r))
        for _, r in sorted(due, reverse=True):
            if self._swap(r, "lifespan"):
                break

    def _swap(self, r: str, why: str) -> bool:
        """The newcomer the breeder offered (else, offline, the next on the fixed list) crossfades in."""
        old = self.nodes[r]
        offer, self.offers[r] = self.offers[r], None
        if offer is not None:
            gid, node, info = offer.gid, offer.node, offer.info
        else:
            pool = [g for g in self.spec.candidates.get(r, []) if g != old.gid]
            if not pool:
                return False
            fresh = [g for g in pool if g not in self.used[r]]
            if not fresh:                           # everyone has played: round again
                self.used[r] = [old.gid]
                fresh = pool
            gid, node, info = fresh[0], None, {}
            self.used[r].append(gid)
        self._arrive(r, gid, node, info)
        self.swaps.append(Swap(self.p.now, r, old.gid, gid, why, list(self.info[r].get("parents", []))))
        self.p._engine.events.emit((self.p.now, "swap", r, old.gid, gid, why))
        return True

    def _arrive(self, r: str, gid: str, node=None, info=None) -> None:
        p = self.p
        old = self.nodes[r]
        node = node or self.spec.make_node(r, gid)
        if node is old:
            node = self.spec.new_node(r, gid, old.genome)   # a fresh part: the old one is still fading
        self.nodes[r] = node
        self.age[r], self.want[r] = 0, False
        self.life[r] = float(self.rng.uniform(1 - LIFE_JITTER, 1 + LIFE_JITTER))
        self.info[r] = dict(info or {})
        self._gains()
        if self.entered[r] is None:
            return                                  # it comes in on its own bar
        old.part.end(p, XFADE_S)
        if r == "drone":                            # a new drone brings its mode, and a related root: everyone follows
            self.key_move(node)                     # live, the offer did this on the main thread already
            self.sc.retune(self._tuning())
            node.part.begin(p, self.sc, XFADE_S)
            for o in ROLES:
                if o != "drone" and self.entered[o] is not None:
                    self.nodes[o].part.chord(p, self.sc, XFADE_S)
        else:
            node.part.begin(p, self.sc, XFADE_S)
        if r in ("texture", "drone"):
            self._beds()

    def key_move(self, node) -> None:
        """A drone newcomer plays in the key nearest its own that is related to the current one (and
        its world's washes are built on it). Called on the main thread when the offer is made; again
        at arrival, where it then changes nothing (offline, with no offers, it does the work there)."""
        root = related_root(self.sc.root, float(node.genome["tuning"]["root_hz"]))
        if abs(root - float(node.genome["tuning"]["root_hz"])) > 1e-6:
            node.genome = with_root(node.genome, root)
            prepare_washes(self.spec.styles, node.genome, self.p.sr, self.spec.seed)

    # --- the world (Y), saved combinations (S / L) -------------------------------------
    def cycle_style(self) -> str:
        order = [s for s in self.spec.order if s in self.spec.styles] or list(self.spec.styles)
        cur = self.next_style or self.style_name
        self.next_style = order[(order.index(cur) + 1) % len(order)] if cur in order else order[0]
        if self.next_style == self.style_name:
            self.next_style = None
        return self.next_style or self.style_name

    def ask_style(self, name: str) -> str:
        """A world by name (the page's list), from the next bar line, as Y does; an unknown name changes nothing."""
        if name in self.spec.styles:
            self.next_style = None if name == self.style_name else name
        return self.next_style or self.style_name

    def _set_style(self, name: str) -> None:
        """Another world from this bar line: levels, weather, room, mode, bed. The organisms stay."""
        p = self.p
        self.next_style = None
        if name == self.style_name or name not in self.spec.styles:
            return
        old_mode = self._tuning()["mode"]
        self.style_name, self.style = name, self.spec.styles[name]
        self.sc.weather = self.style.weather.genome()
        self._gains()
        self._space()
        if self._tuning()["mode"] != old_mode:
            self.sc.retune(self._tuning())
            self._chord_change(XFADE_S)
        self._beds()
        p._engine.events.emit((p.now, "style", name))

    def _load_combo(self, c: Pending) -> None:
        p = self.p
        self.pending = None
        for r, (gid, node) in c.nodes.items():
            old = self.nodes[r]
            if gid == old.gid or node is None:
                continue
            self._arrive(r, gid, node, c.info.get(r))
            self.offers[r] = None
            self.swaps.append(Swap(p.now, r, old.gid, gid, "loaded", list(self.info[r].get("parents", []))))
            p._engine.events.emit((p.now, "swap", r, old.gid, gid, "loaded"))
        if c.style in self.spec.styles and c.style != self.style_name:
            self._set_style(c.style)
        self.next_style = None
        self.combo = c.name
        p._engine.events.emit((p.now, "combo", c.name, self.style_name))

    # --- the main thread's: what it reads, and what it hands over ----------------------
    def playing(self) -> dict:
        """Who plays each part now (part -> id)."""
        return {r: self.nodes[r].gid for r in ROLES}

    def due(self) -> list:
        """The parts whose organism has lived its span and that have no newcomer on offer yet."""
        return [r for r in ROLES if self.want[r] and self.offers[r] is None]

    def here(self) -> set:
        """Everyone playing or on offer: one organism, one place."""
        return {n.gid for n in self.nodes.values()} | {o.gid for o in self.offers.values() if o is not None}

    def world(self) -> str:
        """The world playing, or the one asked for next."""
        return self.next_style or self.style_name

    def snapshot(self) -> Snapshot:
        return Snapshot(self.style_name, int(self.sc.degree), self.sc.name(), self.playing())

    def build(self, r: str, gid: str, genome: dict) -> Node:
        """A node for part r, built now (on the main thread, never the audio thread's)."""
        return self.spec.new_node(r, gid, copy.deepcopy(genome))

    def offer(self, r: str, gid: str, genome: dict, info: dict | None = None) -> None:
        """A newcomer for part r: built now (a drone moves the key and builds its washes here too);
        the group takes it once the old one is due, at a bar line. Raises if it can't be built."""
        node = self.build(r, gid, genome)
        if r == "drone":
            self.key_move(node)
        self.offers[r] = Offer(gid, node, dict(info or {}))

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
        for r in ROLES:
            if not self.info[r]:
                self.info[r] = info(self.nodes[r].gid)

    # --- what the window and TouchDesigner see ----------------------------------------
    def _publish(self) -> None:
        p = self.p
        sr = p.sr
        t = p.now / sr
        sp = self.style.space.depth
        self.view = {
            "t": t, "bar": p.bar, "steps": STEPS_PER_BAR,
            "nodes": {r: {"id": self.nodes[r].gid, "state": self.state(r),
                          "level_db": round(20 * math.log10(max(1e-6, self.level(r))), 1),
                          "energy": round((self.sc.swell(t, r) + 1) / 2, 3),
                          "busy": round(self.nodes[r].part.busy(), 3),
                          "age": self.age[r], "life": round(self.lifespan(r)),
                          "gen": self.info[r].get("generation"), "parents": self.info[r].get("parents", []),
                          "ready": self.offers[r] is not None}
                      for r in ROLES},
            "swell": round(sum((self.sc.swell(t, r) + 1) / 2 for r in ROLES) / 4, 3),
            "motion": dict(self.motion),
            "rate": round(self.rate, 3), "life_range": list(LIFE_BARS), "breeder": self.breeder,
            "breeder_note": self.breeder_note, "breeder_warn": self.breeder_warn,
            "style": self.style_name, "styles": list(self.spec.order), "next_style": self.next_style,
            "about": self.style.about, "weather": self.style.weather.genome(),
            "rooms": {n: s.space.depth.get("reverb_seconds") for n, s in self.spec.styles.items()},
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
        on = sum(1 for r in ROLES if self.entered[r] is not None)
        return (f"{self.style_name}  chord {self.sc.name()} of {self._tuning()['mode']} on {self.sc.root:.0f} Hz  "
                f"playing {on}/4  swaps {len(self.swaps)}")


class Spec(types.SimpleNamespace):
    """What build_group decided, shared by every instance of the piece."""


def build_group(donors: dict, style: str = "ambient", gains_db: dict | None = None, seed: int = 1,
                candidates: dict | None = None, rate: float = 0.5, styles: dict | None = None, order=None,
                genomes: dict | None = None, sr: int | None = None, judge: bool = False, **_retired):
    """donors: component -> organism id, for all four. candidates: component -> ids that may be swapped
    in when no breeder offers a newcomer (None or {}: none). rate: the evolution rate, 0-1. styles:
    config.toml's [nodes.styles]. order: the worlds Y moves between. genomes: id -> genome for organisms
    not (or not yet) on disk. sr: the sample rate it will play at (default config.toml's). judge: the
    pre-listen's way (evo/audition.py): this world only, all four from the first bar.
    Returns a playable piece module."""
    missing = [r for r in ROLES if not donors.get(r)]
    if missing:
        raise ValueError(f"no organism chosen for {', '.join(missing)}")
    blocks = style_objects(styles)
    if style not in blocks:
        raise ValueError(f"no style {style!r} (styles: {', '.join(blocks)})")
    if judge:
        blocks = {style: blocks[style]}
    cands = {r: [g for g in (candidates or {}).get(r, []) if g != donors[r]] for r in ROLES}
    spec = Spec(donors=dict(donors), style=style, seed=int(seed), styles=blocks, gains_db=dict(gains_db or {}),
                order=tuple(o for o in (order or STYLE_ORDER) if o in blocks) or tuple(blocks),
                rate=float(rate), candidates={r: ([donors[r]] + cands[r]) if cands[r] else [] for r in ROLES},
                judge=bool(judge))
    built = {}
    given = dict(genomes or {})
    if sr is None:
        from ..config import load as load_cfg
        sr = int(load_cfg()["audio"]["samplerate"])

    def new_node(r, gid, g):
        n = Node(r, gid, g)
        if r == "drone":                            # its root: every world's stretched beds, now
            prepare_washes(spec.styles, n.genome, sr, spec.seed)
        return n

    def make_node(r, gid):
        if (r, gid) not in built:
            built[(r, gid)] = new_node(r, gid, given[gid] if gid in given else load_genome(gid))
        return built[(r, gid)]
    spec.make_node = make_node
    spec.new_node = new_node
    for r in ROLES:                                 # every one is built now, off the audio thread
        for gid in [donors[r], *spec.candidates[r]]:
            make_node(r, gid)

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
