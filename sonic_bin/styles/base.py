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
  mode       None: the drone organism's mode; or one the world insists on (e.g. "aeolian")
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
             grain), accent_hz (an accent's note), shimmer (the most a cloud's shimmer may be); pitches fold down by octaves;
             grain_ms (a cloud's shortest grain: shorter grains smear each note into side tones, heard as out of tune)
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

import math
from dataclasses import asdict, dataclass, field, fields, replace
from types import MappingProxyType
from typing import get_args, get_type_hints

COMPONENTS = ("drone", "pad", "texture", "accents")


SILENT_DB = -50.0           # a part the world turns this far down is not heard (the ambient pad: -60)


def _freeze(obj) -> None:
    for f in fields(obj):
        v = getattr(obj, f.name)
        if isinstance(v, dict):
            object.__setattr__(obj, f.name, MappingProxyType(dict(v)))


def db(x: float) -> float:
    return 10.0 ** (x / 20.0)


# --- a world's settings for its parts (6 Dec: typed, checked when the world is made) ----------
@dataclass(frozen=True)
class Bell:
    """A softer bell for accents (and every accent's level): a slower strike, partials above top_hz
    left out, db its level."""
    attack_ms: float = 0.0
    top_hz: float | None = None
    db: float = 0.0


@dataclass(frozen=True)
class Ceiling:
    """The world's top for the high parts (None: no top): a cloud's highest grain, an accent's note,
    the most shimmer a cloud may have, a field bed's top; and a cloud's shortest grain (ms)."""
    texture_hz: float | None = None
    accent_hz: float | None = None
    shimmer: float | None = None
    field_hz: float | None = None
    grain_ms: float | None = None


@dataclass(frozen=True)
class Throb:
    """The drone's pulse: swells a second, how far each dip goes (0-1)."""
    rate_hz: float
    depth: float


@dataclass(frozen=True)
class Bed:
    """A field recording under the world (dsp/field.py's name), for textures that bring none."""
    name: str
    level: float = 0.2


@dataclass(frozen=True)
class Wash:
    """A Paulstretched bed (dsp/paulstretch.py) on the drone's root: source "pad" or "bell", its level,
    stretch factor and window, band (Hz), octave above the drone, copies of each tone, spread (0 mono ..
    1 independent), drift; with_: whose layer, weather and entry it shares ("drone" or "pad";
    written "with" in a world's file or config.toml)."""
    source: str = "pad"
    level: float = 0.2
    factor: float = 12.0
    window_s: float = 0.35
    band: tuple = (40.0, 250.0)
    octave: float = 0.0
    copies: int = 1
    spread: float = 1.0
    drift: float = 0.0
    with_: str = "drone"
    voice: str = "world"        # "world": the fixed voice (beds.STRETCH_VOICE); "pad": stretched from the pad
                                # organism's own voice, its family included (7 Dec: the pad shapes the wash)


@dataclass(frozen=True)
class Couple:
    """One organism making room for another (7 Dec day session): as the drone gets louder (its own
    layer, before the room, read every bar), the texture's clouds thin, by at most `amount` (0: off,
    exactly as before), never under `floor` of their bred density. lo_db/hi_db: the drone's usual
    quiet and loud (K-weighted energy per bar, dB), mapped to 0..1; attack_s/release_s: how fast the
    response follows it up and lets go."""
    amount: float = 0.0
    floor: float = 0.5
    lo_db: float = -45.0
    hi_db: float = -30.0
    attack_s: float = 6.0
    release_s: float = 16.0

    def step(self, cur: float, drone_db: float | None, dt: float) -> tuple:
        """One bar: (wanted 0-1, smoothed strength, the texture's density scale) from the strength so far
        and the drone's level over the bar just played (None: no reading, or the drone not in: no
        pressure), dt seconds later."""
        want = 0.0 if drone_db is None else min(1.0, max(0.0, (drone_db - self.lo_db) / max(1e-6, self.hi_db - self.lo_db)))
        tau = self.attack_s if want > cur else self.release_s
        cur += (want - cur) * (1.0 - math.exp(-dt / max(1e-3, tau)))
        return want, cur, max(self.floor, 1.0 - self.amount * cur)


@dataclass(frozen=True)
class PartWorld:
    """Everything one part hears of the world it plays in (Style.for_part)."""
    gain: float = 1.0                       # its level, linear (the world's and config.toml's dB)
    bright: float = 0.0                     # added to a pad's brightness
    ceiling: Ceiling = Ceiling()
    throb: Throb | None = None              # the drone's
    bell: Bell = Bell()                     # the accents'
    pad_source: dict | None = None          # the pad's: the voice of a pad that brings none (None: its own wash)


def _value(kind, x):
    """x as a record field's type says: float, int, str, a tuple of floats; None stays None."""
    if x is None:
        return None
    kind = next((a for a in get_args(kind) if a is not type(None)), kind)    # float | None -> float
    return tuple(float(b) for b in x) if kind is tuple else kind(x)


def _record(cls, v, world: str, what: str):
    """A setting as its record: None stays None, a record stays, a dict (a world's file, config.toml) is
    checked: a name the record doesn't have is an error, not a silent default."""
    if v is None or isinstance(v, cls):
        return v
    kinds = get_type_hints(cls)
    kw = {}
    for k, x in _table(v, world, what).items():
        a = "with_" if k == "with" else k
        _known(a, kinds, world, what)
        try:
            kw[a] = _value(kinds[a], x)
        except (TypeError, ValueError):
            raise ValueError(f"world {world!r}: {what} {k} can't be {x!r}") from None
    return cls(**kw)


def _table(v, world: str, what: str) -> dict:
    if not isinstance(v, (dict, MappingProxyType)):
        raise ValueError(f"world {world!r}: {what} must be a table, not {v!r}")
    return v


def _known(name: str, names, world: str, what: str) -> None:
    if name not in names:
        raise ValueError(f"world {world!r}: {what} has no setting {name!r} (it has: "
                         f"{', '.join(n.rstrip('_') for n in sorted(names))})")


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


ROOM_KEYS = frozenset(room()) | {"events_db"}         # what engine/depth.py reads
SEND_KEYS = frozenset(room()["delay_send"])           # events and the four components


@dataclass(frozen=True)
class Space:
    depth: dict = field(default_factory=room)

    def __post_init__(self):
        _freeze(self)

    def laid_over(self, block: dict, world: str) -> "Space":
        """This room with config.toml's [space] table laid over it (or its [space.depth]): the sends
        are merged, a name engine/depth.py doesn't read is an error."""
        d = block["depth"] if isinstance(block.get("depth"), (dict, MappingProxyType)) else block
        cur = dict(self.depth)
        for k, v in d.items():
            _known(k, ROOM_KEYS, world, "space")
            if k in ("delay_send", "reverb_send"):
                for part in _table(v, world, k):
                    _known(part, SEND_KEYS, world, k)
                cur[k] = {**cur.get(k, {}), **v}
            else:
                cur[k] = tuple(v) if isinstance(v, list) else v
        return Space(cur)


@dataclass(frozen=True)
class Style:
    name: str
    about: str = ""
    gains_db: dict = field(default_factory=dict)
    weather: Weather = field(default_factory=Weather)
    space: Space = field(default_factory=Space)
    mode: str | None = None
    bright: float = 0.0
    bed: Bed | None = None
    stretch: tuple = ()                     # of Wash
    bell: Bell | None = None
    ceiling: Ceiling = Ceiling()
    throb: Throb | None = None
    enter: dict = field(default_factory=dict)
    fade_bars: int = 3
    hidden: bool = False
    couple: Couple | None = None            # the drone makes room in the texture (7 Dec; None: off)
    quorum: bool = False                    # quorum sensing (8 Dec, nodes/group.py Group._quorum): each part comes in
                                            # or backs off by its own quorum genes and how busy the others are
    quorum_exempt: tuple = ("drone",)       # ... but these: always in (the drone is the floor)
    pad_source: dict | None = None          # the voice of a pad whose genome has no [source] (evo/sources.py
                                            # genes: an "fm" or "resonator" family); None: the pad's own wash
    loudness: float = -15.0                 # LUFS a finished render of this world is mastered to (GLOSSARY:
                                            # world loudness); a fixed number: a new reference never moves it

    def __post_init__(self):
        n, put = self.name, lambda k, v: object.__setattr__(self, k, v)
        put("bed", _record(Bed, self.bed, n, "bed"))
        put("bell", _record(Bell, self.bell, n, "bell"))
        put("throb", _record(Throb, self.throb, n, "throb"))
        put("ceiling", _record(Ceiling, self.ceiling, n, "ceiling") or Ceiling())
        put("stretch", tuple(_record(Wash, s, n, "stretch") for s in (self.stretch or ())))
        put("couple", _record(Couple, self.couple, n, "couple"))
        put("quorum", bool(self.quorum))
        put("quorum_exempt", tuple(str(r) for r in (self.quorum_exempt or ())))
        if self.pad_source is not None:
            from ..evo.sources import SourceError, validate_source
            try:
                put("pad_source", validate_source(dict(_table(self.pad_source, n, "pad_source")), []))
            except SourceError as e:
                raise ValueError(f"world {n!r}: pad_source: {e}") from None
        _freeze(self)

    @property
    def wash_by_pad(self) -> bool:
        """A wash of this world is stretched from the pad's own voice (Wash voice "pad")."""
        return any(getattr(w, "voice", "world") == "pad" for w in self.stretch or ())

    def silent(self, role: str, genome: dict, extra_db: float = 0.0) -> str | None:
        """None while this organism is heard playing part `role` here; when this world gives it no sound
        (its gain, with config.toml's extra_db, at SILENT_DB or under, or the organism's own level 0),
        what plays in its place, in plain words: a vote there would judge something nobody hears."""
        own = genome.get(role, {})
        world_db = self.gains_db.get(role, 0.0) + extra_db
        own_field = role == "texture" and bool(own.get("field")) and float(own.get("field_level", 0.0)) > 0.0
        if world_db > SILENT_DB and (float(own.get("level", 1.0)) > 0.0 or own_field):
            return None
        instead = []
        if role == "pad" and self.wash_by_pad:
            instead.append("the world's wash on the drone's note, stretched from this pad's voice (its colour, not its chords)")
        elif role == "pad" and any(w.with_ == "pad" for w in self.stretch or ()):
            instead.append("the world's wash on the drone's note")
        if role == "texture" and self.bed is not None and not own_field:
            instead.append(f"the world's {self.bed.name} recording")
        return " and ".join(instead) or "nothing"

    def influence(self, role: str, genome: dict, extra_db: float = 0.0) -> str:
        """How the organism playing `role` reaches what is heard: "direct" (its own sound plays),
        "indirect" (no sound of its own, but it shapes one that does: the pad colouring the world's
        wash) or "none". Only "direct" earns votes."""
        if self.silent(role, genome, extra_db) is None:
            return "direct"
        return "indirect" if role == "pad" and self.wash_by_pad else "none"

    def for_part(self, role: str, extra_db: float = 0.0) -> PartWorld:
        """What a part (drone, pad, texture, accents) hears of this world; extra_db: config.toml's
        [nodes] gains_db for it."""
        return PartWorld(gain=db(self.gains_db.get(role, 0.0) + float(extra_db)), bright=self.bright,
                         ceiling=self.ceiling, throb=self.throb, bell=self.bell or Bell(),
                         pad_source=self.pad_source if role == "pad" else None)

    def from_block(self, block: dict) -> "Style":
        """This world with config.toml's [nodes.styles.<name>] laid over it: gains_db and enter (merged),
        mode, bright, bed, stretch, bell, ceiling, throb, fade_bars, about, loudness, pad_source; swell_s, depth, chord_s (the
        weather, also as a [weather] table); a [space] table (the room's keys, merged). A name it
        doesn't know is an error."""
        if not block:
            return self
        n, ch, wx = self.name, {}, {}
        for k, v in block.items():
            if k == "weather":
                wx.update(_table(v, n, k))
            elif k in _WEATHER:
                wx[k] = v
            elif k == "space":
                ch[k] = self.space.laid_over(_table(v, n, k), n)
            elif k in ("gains_db", "enter"):
                ch[k] = {**getattr(self, k), **_table(v, n, k)}
            else:
                _known(k, _SET, n, "its table")
                ch[k] = float(v) if k == "loudness" else v
        if wx:
            ch["weather"] = _record(Weather, {**asdict(self.weather), **wx}, n, "weather")
        return replace(self, **ch)


_WEATHER = {f.name for f in fields(Weather)}
_SET = {"mode", "bright", "bed", "stretch", "bell", "ceiling", "throb", "fade_bars", "about", "loudness", "couple", "pad_source", "quorum", "quorum_exempt"} | _WEATHER | {
    "weather", "space", "gains_db", "enter"}
