"""What a style is (5 Dec: ambient worlds; chip, idm and ambient_v0 retired, git tag before-retire-chip):
the world the four components play in, never a change to an organism.

The four nodes (drone, pad, texture, accents: sonic_bin/nodes/group.py) each play one organism's
component; a World says how loud each component sits, how the weather moves, how often the chord
drifts, what room they share, and how the set opens:

  gains_db   component -> level, dB
  weather    Weather: two slow swells (swell_s, seconds), how deep they go (depth 0-1), and how long
             a chord holds before it drifts on (chord_s: a range, seconds)
  space      the room: engine/depth.py keys (reverb_seconds, delay_beats as (left, right) seconds at
             the clock's 60 bpm, feedback, delay_to_reverb, reverb_hpf_hz, and each component's
             sends: drone almost dry, pad deep, texture wide, accents into the echo)
  mode       None: the drone organism's mode; or one the world insists on (dark_void: aeolian)
  bright     added to every pad's brightness (-0.5..0.5)
  bed        None, or {"name": "forest", "level": 0.2}: a field-recording bed under the world
             (for texture organisms that bring none of their own)
  stretch    a tuple of Paulstretched beds (dsp/paulstretch.py), each a dict: source "pad" or "bell"
             (our own voices on the drone's root, fifth and octave), level, factor, window_s, band
             (Hz), octave (above the drone), copies (of each tone in the source: 1, the stretch moves enough), spread (how far left and right's phases
             differ: 0 mono .. 1 independent), drift (0: centred; the forest's is 0.35), with "drone" or "pad" (whose layer, weather and entry
             it shares); played whatever the texture brings (goal loop iter13-14)
  bell       None, or a softer bell for accents that strike one (5 Dec): attack_ms (a slower strike),
             top_hz (its partials above this left out), db (its level)
  ceiling    None, or the world's top for the high parts (5 Dec live session): texture_hz (a cloud's highest
             grain), accent_hz (an accent's note), shimmer (the most a cloud's shimmer may be); pitches fold down by octaves
  throb      None, or the drone's pulse (6 Dec, from the liked songs): rate_hz (swells a second), depth
             (0-1: how far each dip goes); the drone's root and fifth only, the rumble under it stays steady
  enter      component -> the bar (4 s) it comes in on; fade_bars: how long it fades in

One file per world in this package, each defining STYLE; the registry (__init__.py) finds them.
config.toml can change any of it:

    [nodes.styles.ambient]
    gains_db = { accents = -3.0 }
    chord_s = [40.0, 80.0]
    [nodes.styles.ambient.space]
    reverb_seconds = 12.0
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from types import MappingProxyType

COMPONENTS = ("drone", "pad", "texture", "accents")


def _freeze(obj) -> None:
    for f in fields(obj):
        v = getattr(obj, f.name)
        if isinstance(v, dict):
            object.__setattr__(obj, f.name, MappingProxyType(dict(v)))


@dataclass(frozen=True)
class Weather:
    swell_s: tuple = (180.0, 300.0)
    depth: float = 0.6
    chord_s: tuple = (30.0, 70.0)

    def genome(self) -> dict:
        """As organism.Soundscape takes it."""
        return {"swell_s": list(self.swell_s), "depth": float(self.depth), "chord_s": list(self.chord_s)}


def room(reverb_s=9.0, delay=(0.32, 0.48), feedback=0.5, to_reverb=0.5, hpf=220.0, wet=0.6,
         accents_delay=0.5, accents_reverb=0.7) -> dict:
    """A room as engine/depth.py takes it, each component at its own distance."""
    return {"reverb_seconds": float(reverb_s), "delay_beats": tuple(delay), "delay_feedback": float(feedback),
            "delay_pingpong": False, "delay_to_reverb": float(to_reverb), "reverb_hpf_hz": float(hpf),
            "delay_db": -3.0, "reverb_db": 0.0,
            "delay_send": {"events": 0.2 * wet, "drone": 0.0, "pad": 0.15 * wet, "texture": 0.35 * wet,
                           "accents": float(accents_delay)},
            "reverb_send": {"events": 0.5 * wet, "drone": 0.12, "pad": 0.75 * wet, "texture": 0.7 * wet,
                            "accents": float(accents_reverb)}}


@dataclass(frozen=True)
class Space:
    depth: dict = field(default_factory=room)

    def __post_init__(self):
        _freeze(self)


@dataclass(frozen=True)
class Style:
    name: str
    about: str = ""
    gains_db: dict = field(default_factory=dict)
    weather: Weather = field(default_factory=Weather)
    space: Space = field(default_factory=Space)
    mode: str | None = None
    bright: float = 0.0
    bed: dict | None = None
    stretch: tuple = ()
    bell: dict | None = None
    ceiling: dict | None = None
    throb: dict | None = None
    enter: dict = field(default_factory=dict)
    fade_bars: int = 3
    hidden: bool = False

    def __post_init__(self):
        _freeze(self)

    def from_block(self, block: dict) -> "Style":
        """This world with config.toml's [nodes.styles.<name>] laid over it: gains_db, mode, bright,
        bed, enter, fade_bars; swell_s, depth, chord_s (the weather); a [space] table (the room's keys)."""
        if not block:
            return self
        ch, wx = {}, {}
        for k, v in block.items():
            if k in ("swell_s", "chord_s"):
                wx[k] = tuple(v)
            elif k == "depth" and not isinstance(v, dict):
                wx[k] = float(v)
            elif k == "weather" and isinstance(v, dict):
                wx.update({a: (tuple(b) if isinstance(b, list) else b) for a, b in v.items()
                           if a in ("swell_s", "depth", "chord_s")})
            elif k == "space" and isinstance(v, dict):
                d = v.get("depth", v) if isinstance(v.get("depth"), dict) else v
                cur = dict(self.space.depth)
                for a, b in d.items():
                    cur[a] = ({**cur.get(a, {}), **b} if isinstance(b, dict) and isinstance(cur.get(a), (dict, MappingProxyType))
                              else tuple(b) if isinstance(b, list) else b)
                ch["space"] = Space(cur)
            elif k in ("gains_db", "enter") and isinstance(v, dict):
                ch[k] = {**getattr(self, k), **v}
            elif k in ("mode", "bright", "bed", "stretch", "bell", "ceiling", "throb", "fade_bars", "about"):
                ch[k] = v
        if wx:
            ch["weather"] = replace(self.weather, **wx)
        return replace(self, **ch) if ch else self
