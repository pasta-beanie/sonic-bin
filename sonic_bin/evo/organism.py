"""organism: an ambient genome, played (5 Dec: the ambient instrument; the chip organism, with its
step patterns and kick, retired: git tag before-retire-chip).

A soundscape is four parts over one slow clock (one step a second, a "bar" of four: the clock
only schedules, nothing on it is a beat):

  DronePart    the root (and, softer, its fifth) in the low register, held, mono; it follows the
               chord's root with a slow crossfade (twice the pad's), never a retrigger
  PadPart      the chord, voice-led: each new chord's tones are placed as near as they can be to
               the old ones, a tone both chords share simply holds, the others crossfade (4-12 s)
  TexturePart  reversed (or not) granular clouds on chord tones, one at a time, and an optional
               field-recording bed underneath, held
  AccentPart   sparse foreground notes (bell, pluck or a short reversed swell) on high chord
               tones, washed into the echo and the reverb

The Soundscape (the conductor) holds the harmony (the genome's mode on its root; a chord on one of
the mode's degrees, stacked by the pad's colour) and moves it every chord_s seconds to a related
degree, and the weather: two slow waves (swell_s) that swell each part's level, the pad's
brightness and how often clouds and accents come, each part a little after the other.

build_module(genome) makes a playable piece of one genome (the pre-listen, the clips); the
four-node group (sonic_bin/nodes/group.py) plays four parts from four organisms on one Soundscape.
"""
from __future__ import annotations

import math
import types

import numpy as np

from .genome import COLOURS, MODES, validate

STEP_S = 1.0                    # the clock: one step a second ...
STEPS_PER_BAR = 4               # ... four to a "bar" (bar lines only schedule: swaps, style switches)
BPM = 60.0 * STEPS_PER_BAR / 4 / STEP_S
LAYERS = {"drone": ("drone",), "pad": ("pad",), "texture": ("tex", "field"), "accents": ("acc",)}
WEATHER_LAG_S = {"drone": 0.0, "pad": 25.0, "texture": 50.0, "accents": 75.0}   # each part swells a little after the last
SWELL_DB = 6.0                  # the weather's level swing at depth 1, either way
PROGRESSION = (0, 3, 4, 5, 1)   # degrees a chord may move to (I, IV, V, vi, ii of the mode)
# each part's loudness at the same genome level, balanced by ear and meter (5 Dec: solo renders at
# level 0.3 measured drone -17, pad -24, clouds -30, field -29, accents -31 LUFS, the drone 81 % of the
# energy below 60 Hz; the reference tracks have ~16 %): these bring them to about -26, -24, -25, -27, -28
CALIBRATE = {"drone": 0.35, "pad": 1.0, "texture": 1.8, "field": 1.25, "accents": 1.4}
REGISTER = {"drone": 1, "pad": 4, "texture": 8, "accents": 8}   # x root_hz: where each part's octave 0 sits


def db(x: float) -> float:
    return 10.0 ** (x / 20.0)


def fold_under(hz: float, top: float | None, reach: float = 1.0, floor: float = 110.0) -> float:
    """hz moved down by octaves until hz x reach (its highest grain or partial) is under top, never
    below floor: the world's ceiling (5 Dec live session: the same texture is lovely on a 37 Hz key and
    unlistenable on a 65 Hz one, because its pitch follows the key)."""
    if not top:
        return hz
    while hz * reach > top and hz / 2 >= floor:
        hz /= 2
    return hz


class Soundscape:
    """The harmony and the weather that the four parts share."""

    def __init__(self, tuning: dict, weather: dict, seed: int):
        self.rng = np.random.default_rng(int(seed) + 101)
        self.root = float(tuning["root_hz"])
        self.activity = 1.0          # how often accents come, x0.5-x2: the TD picture's motion (live only; 1 offline)
        self.mode = MODES[tuning["mode"]]
        self.weather = dict(weather)
        self.degree = 0
        self.next_at = 0.0                     # seconds: when the chord may move on
        self.changes = 0
        a, b = self.weather["swell_s"]
        self.ph = self.rng.uniform(0, 2 * math.pi, 2)

    def retune(self, tuning: dict) -> None:
        self.root, self.mode = float(tuning["root_hz"]), MODES[tuning["mode"]]

    def semis(self, step: int) -> float:
        """Semitones of the mode's scale step (any integer: octaves wrap)."""
        o, i = divmod(step, len(self.mode))
        return 12 * o + self.mode[i]

    def chord_steps(self, colour: str) -> list[int]:
        return [self.degree + s for s in COLOURS[colour]]

    def tones(self, colour: str, base_hz: float) -> list[float]:
        """The chord's tones (stacked by colour) as Hz, from its root's octave above base_hz."""
        r = self.root * 2 ** (self.semis(self.degree) / 12)
        while r < base_hz:
            r *= 2
        while r >= 2 * base_hz:
            r /= 2
        return [r * 2 ** ((self.semis(s) - self.semis(self.degree)) / 12) for s in self.chord_steps(colour)]

    def chord_root(self, base_hz: float) -> float:
        return self.tones("triad", base_hz)[0]

    def name(self) -> str:
        names = ("I", "II", "III", "IV", "V", "VI", "VII")
        return names[self.degree % 7]

    def due(self, t_s: float) -> bool:
        return t_s >= self.next_at

    def move(self, t_s: float) -> None:
        """The chord moves on to a related degree; the next move after chord_s (a pair: drawn between)."""
        if self.changes > 0:
            options = [d for d in PROGRESSION if d != self.degree]
            self.degree = int(self.rng.choice(options))
        lo, hi = self.weather["chord_s"]
        self.next_at = t_s + float(self.rng.uniform(lo, hi))
        self.changes += 1

    def swell(self, t_s: float, part: str) -> float:
        """The weather for this part now: -1 (low) .. 1 (high), two slow waves laid together."""
        a, b = self.weather["swell_s"]
        t = t_s - WEATHER_LAG_S.get(part, 0.0)
        x = 0.65 * -math.cos(2 * math.pi * t / a + self.ph[0]) + 0.35 * -math.cos(2 * math.pi * t / b + self.ph[1])
        return max(-1.0, min(1.0, x))

    def knob(self, t_s: float, part: str) -> float:
        """A part's level factor from the weather (1 = as bred)."""
        return db(SWELL_DB * self.weather["depth"] * self.swell(t_s, part))


class Part:
    """One component of one organism, played on the shared Soundscape. The group may scale its
    level (gain: the style's level for the part, the node's fade) and swap it for another's."""
    role = ""

    def __init__(self, g: dict, layer_names=None):
        self.g = g[self.role]
        self.genome = g
        self.layers = tuple(layer_names or LAYERS[self.role])
        self.gain = 1.0                         # the world's level for this part
        self.bright_add = 0.0                   # the world's brightness offset (the pad)
        self.ceiling: dict = {}                 # the world's ceiling (Style.ceiling): texture_hz, accent_hz, shimmer, field_hz
        self.held: list = []

    def level(self, p, sc) -> float:
        return self.gain * sc.knob(p.now / p.sr, self.role)

    def begin(self, p, sc, fade_s: float) -> None:
        pass

    def chord(self, p, sc, xfade_s: float) -> None:
        pass

    def tick(self, p, sc) -> None:
        """Every step (a second): the weather moves the held voices' levels."""
        lv = self.level(p, sc)
        for v in self.held:
            v.level_to(p.now, lv, p.sr)

    def end(self, p, release_s: float) -> None:
        for v in self.held:
            v.release(p.now, int(release_s * p.sr))
        self.held = []

    def busy(self) -> float:
        """How much this part is doing (0-1), for the window and the energy."""
        return 1.0 if self.held else 0.0


# the drone's floor (goal loop): ~16 % of the liked tracks' energy sits under 60 Hz, broad and noise-like
RUMBLE = 30.0                # the rumble's level, relative to the drone's root: noise band-passed to 30-55 Hz keeps
RUMBLE_BAND = (30.0, 55.0)   # ~0.1 % of its power; ~34 % of the energy under 60 Hz (iter08: 24, ~25 %; iter11: 30)


class DronePart(Part):
    role = "drone"

    def _start(self, p, sc, fade_s):
        d = self.g
        hz = self._tonic(sc)
        lv = self.level(p, sc)
        k = dict(warmth=d["warmth"], drift_cents=d["drift_cents"], drift_s=d["drift_s"], level=lv,
                 attack_ms=fade_s * 1000.0)
        a = d["level"] * CALIBRATE["drone"]
        self.held = [p.drone(self.layers[0], hz, amp=a, **k)]
        if d["fifth"] > 0.01:
            self.held.append(p.drone(self.layers[0], hz * 1.5, amp=a * d["fifth"] * 0.6, **k))
        # under it, a low rumble (goal loop iter08; iter01-07 had a pure sine an octave down): the liked
        # tracks' weight under 60 Hz is broad and noise-like, so their level moves from moment to moment
        self.held.append(p.rumble(self.layers[0], amp=a * RUMBLE, band=RUMBLE_BAND, attack_ms=fade_s * 1000.0, level=lv))
        self.hz = hz

    def _tonic(self, sc) -> float:
        """A pedal: the key's home note (with its fifth), whatever chord drifts above it. Following
        each chord's root crossfaded two low tones a step apart for 16 s: a rough beat in the bass
        (Ears, 5 Dec)."""
        return sc.root * 2 ** self.g["octave"]

    def begin(self, p, sc, fade_s):
        self._start(p, sc, max(fade_s, self.g["attack_s"]))

    def chord(self, p, sc, xfade_s):
        hz = self._tonic(sc)
        if abs(math.log2(hz / self.hz)) < 0.01:
            return                                  # the same key: the drone holds (a chord change)
        old = self.held
        self._start(p, sc, 2 * xfade_s)
        for v in old:
            v.release(p.now, int(2 * xfade_s * p.sr))


class PadPart(Part):
    role = "pad"
    RANGE = 2.2                                 # octaves the voicing may spread over
    FLOOR_HZ = 130.0                            # the low end is the drone's: below this the pad's detuned
                                                # copies throb slowly against each other (Ears, 5 Dec)

    @classmethod
    def _floor(cls, tones):
        return sorted(t * 2 ** max(0, math.ceil(math.log2(cls.FLOOR_HZ / t))) for t in tones)

    def _voicing(self, sc) -> list[float]:
        d = self.g
        base = sc.root * REGISTER["pad"] * 2 ** d["octave"]
        tones = sc.tones(d["colour"], base)
        if d["voicing"] == "open":                  # every other tone an octave up
            tones = [t * (2 if i % 2 else 1) for i, t in enumerate(tones)]
        elif d["voicing"] == "spread":
            tones = [t * 2 ** (i % 3 == 2) * (0.5 if i == 0 else 1) for i, t in enumerate(tones)]
        return self._floor(tones)

    def _led(self, sc) -> list[float]:
        """The new chord's tones, each placed in the octave nearest the old voice it takes over."""
        new = self._voicing(sc)
        if not getattr(self, "hz", None):
            return new
        out = []
        for i, t in enumerate(new):
            ref = self.hz[min(i, len(self.hz) - 1)]
            k = round(math.log2(ref / t))
            out.append(t * 2 ** k)
        return self._floor(out)

    def _play(self, p, sc, hz, fade_s):
        d = self.g
        n = len(hz)
        lv = self.level(p, sc)
        amp = d["level"] / math.sqrt(max(1, n))
        bright = self.bright(p, sc)
        return [p.wash(self.layers[0], f, amp=amp, pan=(i / max(1, n - 1) - 0.5) * 0.6 * d["width"] if n > 1 else 0.0,
                       attack_ms=fade_s * 1000.0, wave=d["wave"], detune_cents=d["detune_cents"], copies=d["copies"],
                       bright=bright, lfo_s=d["lfo_s"], lfo_depth=d["lfo_depth"], width=d["width"], level=lv)
                for i, f in enumerate(hz)]

    def bright(self, p, sc) -> float:
        return min(1.0, max(0.0, self.g["bright"] + self.bright_add
                            + 0.2 * sc.weather["depth"] * sc.swell(p.now / p.sr, "pad")))

    def begin(self, p, sc, fade_s):
        self.hz = self._voicing(sc)
        self.held = self._play(p, sc, self.hz, max(fade_s, self.g["attack_s"]))

    def chord(self, p, sc, xfade_s):
        new = self._led(sc)
        keep, go, add = [], [], []
        pool = list(zip(self.hz, self.held))
        for f in new:                               # a tone both chords share holds
            m = next((x for x in pool if abs(math.log2(x[0] / f)) < 0.005), None)
            if m is not None:
                pool.remove(m)
                keep.append(m)
            else:
                add.append(f)
        go = [v for _, v in pool]
        for v in go:
            v.release(p.now, int(xfade_s * p.sr))
        added = self._play(p, sc, add, xfade_s)
        self.hz = [f for f, _ in keep] + add
        self.held = [v for _, v in keep] + added

    def tick(self, p, sc):
        super().tick(p, sc)
        b = self.bright(p, sc)
        for v in self.held:
            v.bright_to(p.now, b, p.sr)


FIELD_TOP_HZ = 3500.0   # the field bed's top, whatever the genome asks (goal loop iter04b, Ben preferred it by ear
                        # 5 Dec: the forest's insects at 4.5-7 kHz made a thin, steady whistle over the soundscape)


class TexturePart(Part):
    role = "texture"

    def __init__(self, g, layer_names=None):
        super().__init__(g, layer_names)
        if self.g["field"] and self.g["field_level"] > 0:
            from ..dsp.field import load
            load(self.g["field"])                   # decoded and cached now, while the piece is built
        self.cloud_at = -1e9
        self.n = 0

    def begin(self, p, sc, fade_s):
        d = self.g
        self.held = []
        if d["field"] and d["field_level"] > 0:
            top = min(FIELD_TOP_HZ, self.ceiling.get("field_hz", FIELD_TOP_HZ))    # the world's ceiling for the bed
            lo, hi = d["field_band"]
            lo = min(lo, top / 2)
            self.held = [p.field(self.layers[1], d["field"], amp=d["field_level"] * CALIBRATE["field"], band=(lo, min(hi, top)),
                                 attack_ms=max(fade_s, 6.0) * 1000.0, level=self.level(p, sc))]
        self.cloud_at = p.now / p.sr - self.g["cloud_s"] * self.g["gap"] * 0.6      # the first cloud soon

    def tick(self, p, sc):
        super().tick(p, sc)
        d = self.g
        t = p.now / p.sr
        every = d["cloud_s"] * d["gap"] / max(0.3, sc.knob(t, "texture") ** 0.5)   # the weather: more often at its height
        if d["level"] <= 0 or t - self.cloud_at < every:
            return
        self.cloud_at = t
        self.n += 1
        tones = sc.tones(self.genome["pad"]["colour"], sc.root * REGISTER["texture"] * 2 ** d["octave"])
        hz = tones[int(sc.rng.integers(len(tones)))]
        hz = fold_under(hz, self.ceiling.get("texture_hz"), reach=max(d["pitch_ratios"]))
        shimmer = min(d["shimmer"], self.ceiling.get("shimmer", d["shimmer"]))
        p.granular(self.layers[0], hz, ms=d["cloud_s"] * 1000.0, amp=d["level"] * CALIBRATE["texture"] * self.level(p, sc),
                   pan=float(sc.rng.uniform(-0.3, 0.3)), grain_ms=d["grain_ms"], density_hz=d["density_hz"],
                   scan_jitter=d["scan_jitter"], reverse=d["reverse"], shimmer=shimmer,
                   pitch_ratios=tuple(d["pitch_ratios"]))

    def busy(self) -> float:
        return 1.0


class AccentPart(Part):
    role = "accents"
    bell_spec = None             # the world's softer bell (Style.bell), set by the group; None: as bred

    def tick(self, p, sc):
        d = self.g
        t = p.now / p.sr
        rate = d["per_min"] / 60.0 * STEP_S * sc.knob(t, "accents") ** 0.5 * sc.activity
        if d["level"] <= 0 or sc.rng.random() >= rate:
            return
        tones = sc.tones(self.genome["pad"]["colour"], sc.root * REGISTER["accents"] * 2 ** (d["octave"] - 1))
        hz = fold_under(tones[int(sc.rng.integers(len(tones)))], self.ceiling.get("accent_hz"))
        amp = d["level"] * CALIBRATE["accents"] * self.level(p, sc)
        pan = float(sc.rng.uniform(-0.6, 0.6))
        delay = int(sc.rng.integers(0, p.sr))       # anywhere in the second: no grid to be heard
        dec = d["decay_s"] * 1000.0
        if d["timbre"] == "bell":
            b = self.bell_spec or {}
            p.bell(self.layers[0], hz, ms=dec * 4, amp=amp * 0.8 * db(float(b.get("db", 0.0))), pan=pan, delay=delay,
                   decay_ms=dec, attack_ms=float(b.get("attack_ms", 0.0)), top_hz=b.get("top_hz"))
        elif d["timbre"] == "pluck":                # the world's bell level for every accent (5 Dec: plucks were 18 dB over)
            soft = db(float((self.bell_spec or {}).get("db", 0.0)))
            p.pluck(self.layers[0], hz, ms=dec * 4, amp=amp * soft, pan=pan, delay=delay, decay_ms=dec)
        else:                                       # a short reversed swell into its tone
            soft = db(float((self.bell_spec or {}).get("db", 0.0)))
            p.granular(self.layers[0], hz, ms=max(1500.0, dec * 1.5), amp=amp * 1.2 * soft, pan=pan, delay=delay,
                       grain_ms=90.0, density_hz=30.0, reverse=True, shimmer=0.3)

    def busy(self) -> float:
        return min(1.0, self.g["per_min"] / 6.0)


PARTS = {"drone": DronePart, "pad": PadPart, "texture": TexturePart, "accents": AccentPart}


def space_of(g: dict, accents: dict | None = None) -> dict:
    """The genome's room, as engine/depth.py takes it (each part sent on its own: the drone almost
    dry and high-passed out of the reverb, the pad deep, the texture wide, the accents into the echo)."""
    s = g["space"]
    a = accents or g["accents"]
    w = s["wet"]
    return {"reverb_seconds": s["reverb_s"], "delay_beats": (s["delay_l_ms"] / 1000.0, s["delay_r_ms"] / 1000.0),
            "delay_feedback": s["feedback"], "delay_pingpong": False, "delay_to_reverb": s["delay_to_reverb"],
            "reverb_hpf_hz": s["reverb_hpf_hz"], "delay_db": -3.0, "reverb_db": 0.0,
            "delay_send": {"events": 0.2 * w, "drone": 0.0, "pad": 0.15 * w, "texture": 0.35 * w,
                           "accents": a["delay_send"]},
            "reverb_send": {"events": 0.5 * w, "drone": 0.12, "pad": 0.75 * w, "texture": 0.7 * w,
                            "accents": a["reverb_send"]}}


def set_space(p, depth: dict) -> None:
    """The room, now (the delay times too, not from the next bar line). Live and offline alike."""
    d = getattr(p._engine, "depth", None)
    if d is not None and hasattr(d, "set_space"):
        d.set_space(depth)
        d.on_step(p.now, 0, p._engine.transport)


def xfade_of(g: dict) -> float:
    """How long a chord change crossfades, s (the pad's attack, inside 4-12 s)."""
    return min(12.0, max(4.0, g["pad"]["attack_s"]))


def build_module(genome: dict) -> types.ModuleType:
    """One genome as a playable piece: its four parts on its own soundscape, in its own room."""
    g, _ = validate(genome)
    m = types.ModuleType(f"organism_{g['id']}")
    m.GENOME = g
    m.NAME = g["id"]
    m.BPM = BPM
    m.SEED = g["seed"]
    m.STEPS_PER_BAR = STEPS_PER_BAR
    m.BEATS_PER_BAR = STEPS_PER_BAR
    m.LAYERS = [n for r in PARTS for n in LAYERS[r]]
    m.DEPTH_PARTS = {n: r for r in PARTS for n in LAYERS[r]}
    parts_proto = {r: PARTS[r](g) for r in PARTS}      # (the texture's recording is loaded now, off the audio thread)

    def setup(p):
        p.state.sc = Soundscape(g["tuning"], g["weather"], g["seed"])
        p.state.parts = {r: PARTS[r](g) for r in PARTS}
        p.state.on = False

    def step(p):
        sc, parts = p.state.sc, p.state.parts
        t = p.now / p.sr
        if not p.state.on:
            p.state.on = True
            set_space(p, space_of(g))
            sc.move(t)
            for part in parts.values():
                part.begin(p, sc, 6.0)
        elif sc.due(t):
            sc.move(t)
            p._engine.events.emit((p.now, "chord", sc.degree, sc.name()))
            for part in parts.values():
                part.chord(p, sc, xfade_of(g))
        for part in parts.values():
            part.tick(p, sc)

    del parts_proto
    m.setup, m.step = setup, step
    return m
