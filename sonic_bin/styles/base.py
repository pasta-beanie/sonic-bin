"""What a style is: how the four-node group plays its organisms, never a change to an organism.

A Style is five parts. The nodes ask the playing style how to behave; nothing about chip (or any
other style) is built into them (sonic_bin/nodes/group.py):

  Palette   which wave each node's notes are played on (or a voice of the style's own: pads,
            bells, a noise bed), its level, how many notes and how long they ring, the bass's bounce
  Harmony   how long a chord holds before a good melodic score earns the change, what that score
            leans on, and the colour of each chord (the roots: the engine's six-chord cycle)
  Rhythm    the tempo range and where a switch to the style starts, how busy the group stays,
            and how the pulse plays (a kind from PULSES: the donor's own, four on the floor, ...)
  Arc       a slow energy curve over minutes that shapes density, brightness and register
            (Arc() with no curve: none, the group's own ecosystem alone, as chip plays today)
  Space     the room around the group: overrides for phase 8's delay, reverb and width
            (Space() with nothing set: the [depth] settings as they are)

One file per style in this package (chip.py, idm.py, ambient.py ...), each defining STYLE; the
registry (__init__.py) finds them. A new style is a new file, plus voices in dsp/ if it needs
new sounds, plus a pulse kind below if none fits.

config.toml can still change any part of a style, with the keys it always had (IDEAS 41-43):

    [nodes.styles.chip]
    bpm = [120.0, 160.0]
    gains_db = { harmony = -4.0 }

`block()` and `from_block()` translate between a Style and that flat table (FLAT says which part
each key lives in); a table named after a part (e.g. [nodes.styles.ambient.space]) changes that part.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from types import MappingProxyType
from typing import Callable


def _freeze(obj) -> None:
    """A frozen part's tables become read-only views, so no one changes a registered style by
    accident (block() hands out fresh, writable copies)."""
    for f in fields(obj):
        v = getattr(obj, f.name)
        if isinstance(v, dict):
            object.__setattr__(obj, f.name, MappingProxyType(dict(v)))


@dataclass(frozen=True)
class Palette:
    waves: dict = field(default_factory=dict)       # role -> the wave pitched notes play on (else the organism's)
    gains_db: dict = field(default_factory=dict)    # role -> level, dB
    activity: dict = field(default_factory=dict)    # role -> how many notes (x)
    length: dict = field(default_factory=dict)      # role -> how long they ring (x)
    bounce: bool = False                            # bass notes alternate octaves
    voices: dict = field(default_factory=dict)      # role -> a voice that plays its notes instead (below)

    def __post_init__(self):
        _freeze(self)

    def blip(self, role: str, k: dict) -> None:
        """A blip's wave, as this style plays the role (k: the call's keywords, changed in place)."""
        w = self.waves.get(role)
        if w in ("sine", "square", "pulse"):
            k["wave"], k["duty"] = w, 0.25 if w == "pulse" else 0.5

    def voice(self, role: str, kind: str) -> dict | None:
        """The voice this style plays a role's `kind` of note on (blip, chip, noise), or None: as
        the organism plays it. A spec: {"voice": "pad"|"bell"|"bed"|"granular", "on": [kinds], "min_ms": the
        shortest it holds, "stretch": x its length, ...the voice's own settings}. The organism's
        pitch, timing and level stay its own; only the instrument changes."""
        v = self.voices.get(role)
        if v is None or v.get("voice") not in ("pad", "bell", "bed", "granular") and "gain" not in v:
            return None                                 # unknown or incomplete: the organism's own voice
        return v if kind in v.get("on", ("blip", "chip")) else None

    def chip(self, role: str, hz: float, k: dict, state) -> float:
        """A chip note's wave (k, in place) and pitch, as this style plays the role."""
        w = self.waves.get(role)
        if w and w != "sine":
            k["wave"] = w
        if self.bounce and role == "bass":
            state.bounce = not getattr(state, "bounce", True)
            hz *= 2.0 if state.bounce else 1.0
        return hz


@dataclass(frozen=True)
class Harmony:
    chord_s: float | None = None                    # a chord holds this long before a GOOD score earns the change
                                                    # (None: [nodes] chord_s)
    colours: dict = field(default_factory=dict)     # chord quality -> the quality this style plays it as
                                                    # (same root; e.g. major -> maj7). Empty: as written
    weights: dict = field(default_factory=lambda: {"fit": 1.0, "motion": 1.0, "figures": 1.0, "pulse": 1.0})

    def __post_init__(self):
        _freeze(self)


@dataclass(frozen=True)
class Rhythm:
    bpm: tuple = (120.0, 160.0)                     # the range the tempo rule keeps to
    start_bpm: float | None = None                  # where a switch to the style starts (None: the pulse donor's)
    busy: tuple = (8.0, 16.0)                       # notes a second the whole group stays between
    pulse: str = "own"                              # a kind from PULSES


@dataclass(frozen=True)
class Arc:
    """A slow energy curve over minutes. This one is none: the group's own ecosystem alone.
    A style with a curve subclasses it: at(t, seed) gives -1..1 at t seconds (seed: the group's,
    so each seed has its own curve, the same every time), and the group adds depth x that to every
    playing node's knob (its level and how many notes it plays); the pulse and the style's voices
    may follow it too (pulse, bright)."""
    depth: float = 0.0
    pulse: float = 0.0              # the pulse's knob is pulse_bias + pulse x the curve (0: the pulse
    pulse_bias: float = 0.0         # follows its own energy, as without an arc)
    bright: float = 0.0             # how far the curve moves the style's voices' brightness
    enter: dict = field(default_factory=dict)   # the build-up: role -> the bar it comes in on (the group
    fade_bars: int = 0              # starts with the pulse alone); it fades in over fade_bars. A role
                                    # not named plays from the first bar, as without a build.

    def __post_init__(self):
        _freeze(self)

    def at(self, t: float, seed: int) -> float | None:
        return None


@dataclass(frozen=True)
class Space:
    """Overrides for phase 8's space (engine/depth.py DEFAULTS keys: delay and reverb sends,
    times, feedback, return levels); empty: as configured."""
    depth: dict = field(default_factory=dict)

    def __post_init__(self):
        _freeze(self)


PARTS = {"palette": Palette, "harmony": Harmony, "rhythm": Rhythm, "arc": Arc, "space": Space}
# the flat keys config.toml and the old STYLES blocks used, and the part each lives in
FLAT = {"waves": "palette", "gains_db": "palette", "activity": "palette", "length": "palette", "bounce": "palette",
        "voices": "palette",
        "chord_s": "harmony", "colours": "harmony", "weights": "harmony",
        "bpm": "rhythm", "start_bpm": "rhythm", "busy": "rhythm", "pulse": "rhythm"}


@dataclass(frozen=True)
class Style:
    name: str
    palette: Palette = field(default_factory=Palette)
    harmony: Harmony = field(default_factory=Harmony)
    rhythm: Rhythm = field(default_factory=Rhythm)
    arc: Arc = field(default_factory=Arc)
    space: Space = field(default_factory=Space)
    about: str = ""
    fit: Callable | None = None     # fit(role, measure) -> may this organism's part play here?
                                    # (nodes/styles.py measures it); None: every part may
    hidden: bool = False            # kept for comparison only: not offered by --style or Y

    def fits(self, role: str, m: dict) -> bool:
        return True if self.fit is None else bool(self.fit(role, m))

    def block(self) -> dict:
        """The style as the flat table config.toml (and the old STYLES) used: fresh copies."""
        out = {}
        for key, part in FLAT.items():
            v = getattr(getattr(self, part), key)
            out[key] = dict(v) if isinstance(v, (dict, MappingProxyType)) else v
        return out

    def from_block(self, block: dict) -> "Style":
        """This style with a flat table's values laid over it (per-role tables merged, lists as
        tuples, as style_blocks always did); a table named after a part changes that part."""
        parts = {p: {} for p in PARTS}
        for key, v in block.items():
            if key in FLAT:
                parts[FLAT[key]][key] = tuple(v) if isinstance(v, list) else v
            elif key in PARTS and isinstance(v, dict):
                names = {f.name for f in fields(PARTS[key])}
                for k2, v2 in v.items():
                    if k2 in names:
                        parts[key][k2] = tuple(v2) if isinstance(v2, list) else v2
        new = {}
        for p, ch in parts.items():
            if ch:
                cur = getattr(self, p)
                merged = {}
                for k, v in ch.items():
                    old = getattr(cur, k)
                    if k == "voices" and isinstance(v, dict):   # one role's voice: its own keys over the style's
                        v = {r: ({**old[r], **sv} if r in old and isinstance(sv, dict) else sv) for r, sv in v.items()}
                    merged[k] = ({**old, **v} if isinstance(old, (dict, MappingProxyType)) and isinstance(v, dict)
                                 else v)
                new[p] = replace(cur, **merged)
        return replace(self, **new) if new else self


# --- how the pulse plays ------------------------------------------------------------------
def _pulse_own(layers, beat, level):
    return layers


def _pulse_four(layers, beat, level):
    """Kick on every beat, a snare (filtered noise) on 2 and 4."""
    layers[0]["pattern"] = {"kind": "every", "n": beat, "offset": 0}
    layers.append({"name": "pulse2", "voice": "noise", "level": level(0.16),
                   "length_ms": 70.0, "band": [1800, 7000], "pan": 0.0,
                   "pattern": {"kind": "every", "n": 2 * beat, "offset": beat}})
    return layers


def _pulse_heartbeat(layers, beat, level):
    """A soft kick on 1 and 3."""
    layers[0]["pattern"] = {"kind": "every", "n": 2 * beat, "offset": 0}
    return layers


# kind -> f(layers, beat steps, level(x) -> x at the pulse's gain): the pulse node's layers (at most
# two: SLOTS["pulse"]). A style file may add its own kind here (PULSES["name"] = f); unknown: own.
def _pulse_silent(layers, beat, level):
    """No sound at all: the clock still keeps time (bars, chords, the build) but nothing plays."""
    for L in layers:
        L["level"] = 0.0
    return layers


PULSES = {"own": _pulse_own, "four": _pulse_four, "heartbeat": _pulse_heartbeat, "silent": _pulse_silent}
