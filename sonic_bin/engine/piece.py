"""Pieces: loading, instances, and the context API that piece code calls.

A piece is a plain .py file in sonic_bin/pieces/ with tweakable constants at
the top and a `step(p)` function called on every step of the main grid. See
pieces/test_pattern.py for the template.

Optional module attributes:
    NAME, BPM, STEPS_PER_BAR, BEATS_PER_BAR, SEED, LAYERS (list of names)
    GRIDS = {"five": 5}          extra grids (ticks per bar) -> on_<name>(p)
    SECTIONS = [("name", bars)]   section structure
    NOISE_BANDS = [(lo, hi)]      band-passed noise tables to precompute
    setup(p)                      called once when the instance is built
"""
from __future__ import annotations

import importlib.util
import itertools
import math
import types
from pathlib import Path

import numpy as np

from ..dsp.chip import Chip
from ..dsp.granular import PITCH_RATIOS, GranularCloud
from ..dsp.impulses import Click, Train
from ..dsp.noise import NoiseBurst, NoiseTables
from ..dsp.oscillators import Blip, Tone, pan_gains
from ..dsp.drone import Drone
from ..dsp.field import FieldBed
from ..dsp.field import load as load_field
from ..dsp.field import noise as field_noise
from ..dsp.pad import Bell, Pad, Pluck, Wash
from ..dsp.sources import FMTone, ResonatorTone

PIECES_DIR = Path(__file__).resolve().parent.parent / "pieces"
_load_counter = itertools.count()


class Layer:
    __slots__ = ("index", "name", "gain", "muted", "soloed", "trim")

    def __init__(self, index: int, name: str):
        self.index, self.name = index, name
        self.gain = 1.0
        self.trim = 1.0        # the homeostat's level for this layer's part (engine: Engine.wire); 1 = untouched
        self.muted = False
        self.soloed = True     # engine sets False for non-solo layers when a solo is active

    @property
    def eff(self) -> float:
        return 0.0 if (self.muted or not self.soloed) else self.gain * self.trim


def list_pieces() -> list[str]:
    return sorted(p.stem for p in PIECES_DIR.glob("*.py") if not p.stem.startswith("_"))


def load_module(name_or_path) -> types.ModuleType:
    """Load a piece file fresh (never cached), so edits are always picked up."""
    if isinstance(name_or_path, types.ModuleType):
        return name_or_path
    p = Path(name_or_path)
    if p.suffix != ".py":
        p = PIECES_DIR / f"{name_or_path}.py"
    spec = importlib.util.spec_from_file_location(f"sonic_bin_piece_{p.stem}_{next(_load_counter)}", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.__piece_path__ = str(p)
    return mod


class PieceInstance:
    """One playable run of a piece with a given seed. Built off the audio thread."""

    def __init__(self, module, seed: int | None, sr: int, safety: dict):
        m = load_module(module)
        self.module = m
        self.name = getattr(m, "NAME", Path(getattr(m, "__piece_path__", "piece.py")).stem)
        self.seed = int(seed if seed is not None else getattr(m, "SEED", 0))
        self.sr = sr
        self.bpm = float(getattr(m, "BPM", 120))
        self.steps_per_bar = int(getattr(m, "STEPS_PER_BAR", 16))
        self.bandlimit = bool(getattr(m, "BANDLIMIT", False))     # band-limited square and pulse waves
        self.beats_per_bar = int(getattr(m, "BEATS_PER_BAR", 4))
        self.grids = dict(getattr(m, "GRIDS", {}))
        self.sections = list(getattr(m, "SECTIONS", []))
        names = list(getattr(m, "LAYERS", []))
        self.layers = [Layer(i, n) for i, n in enumerate(names)]
        self.layer_by_name = {l.name: l for l in self.layers}
        self.rng = np.random.default_rng(self.seed)
        self.noise = NoiseTables(self.seed, sr)
        for band in getattr(m, "NOISE_BANDS", []):
            self.noise.get(band)
        hi = safety["high_freq_limit"]
        lo = safety["low_freq_limit"]
        self.freq_limits = (lo, hi)
        self.extreme_gain = 10.0 ** (safety["extreme_freq_gain_db"] / 20.0)
        from ..cyber.regulator import CyberSpec
        self.cyber_spec = CyberSpec.from_module(m)
        if self.cyber_spec is not None and self.cyber_spec.disturbance_rate > 0 and "burst" in self.cyber_spec.disturbances:
            self.layer("disturbance")           # declared now so layer numbers stay stable
        if self.cyber_spec is not None:
            self.layer("adapt")                 # the settle tone: recovery after a rewiring
        self.handlers = {"step": getattr(m, "step", None)}
        for g in self.grids:
            self.handlers[g] = getattr(m, f"on_{g}", None)
        self.ctx = Context(self)
        setup = getattr(m, "setup", None)
        if setup:
            setup(self.ctx)

    def layer(self, name) -> Layer:
        if isinstance(name, Layer):
            return name
        if isinstance(name, int):
            return self.layers[name]
        l = self.layer_by_name.get(name)
        if l is None:   # auto-declare unknown layers so typos don't crash a live set
            l = Layer(len(self.layers), name)
            self.layers.append(l)
            self.layer_by_name[name] = l
        return l

    def level_for(self, hz: float, amp: float) -> float:
        lo, hi = self.freq_limits
        if hz > hi or hz < lo:
            return amp * self.extreme_gain
        return amp


class Context:
    """The object a piece receives as `p`. Times default to 'now' = the current
    tick; `delay` is extra samples after that (use p.ms() to convert)."""

    def __init__(self, inst: PieceInstance):
        self._inst = inst
        self._engine = None
        self.state = types.SimpleNamespace()   # free storage for the piece
        self.rng = inst.rng
        self.seed = inst.seed
        self.sr = inst.sr
        self.now = 0           # engine sample of the current tick
        self.step = 0          # absolute step index since the piece started
        self.bar = 0
        self.step_in_bar = 0
        self.tick = 0          # tick index of the grid being handled
        self.grid = "step"
        self.section = 0
        self.section_name = ""
        self.bar_in_section = 0

    # --- helpers -------------------------------------------------------------
    def ms(self, x: float) -> int:
        return int(round(x * self.sr / 1000.0))

    @property
    def step_samples(self) -> float:
        return self._engine.transport.step_len

    def steps(self, k: float) -> int:
        return int(round(k * self._engine.transport.step_len))

    def _dur(self, ms, samples, steps, default_ms):
        if samples is not None:
            return max(1, int(samples))
        if steps is not None:
            return max(1, self.steps(steps))
        return max(1, self.ms(default_ms if ms is None else ms))

    @staticmethod
    def _offsets(offset: int):
        o = int(offset)
        return (0, o) if o >= 0 else (-o, 0)

    def _add(self, v, velocity):
        e = self._engine
        e.voices.append(v)
        if v.layer.eff != 0.0:      # muted layers stay silent on OSC too
            # the sound is heard when its first audible channel starts (channel offsets)
            offs = [o for o, g in ((v.off_l, v.gl), (v.off_r, v.gr)) if g] or [0]
            e.events.emit((v.start + min(offs), "onset", v.layer.index, float(velocity), v.layer.name, v.kind,
                           v.length))

    # --- sound events ----------------------------------------------------------
    def click(self, layer, amp=1.0, pan=0.0, delay=0, offset=0):
        """Single-sample impulse. offset = samples the right channel lags the left (negative: left lags)."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        ol, orr = self._offsets(offset)
        self._add(Click(self.now + int(delay), L, gl, gr, ol, orr, float(amp)), amp)

    def train(self, layer, hz, ms=None, samples=None, steps=None, amp=0.5, pan=0.0, delay=0, offset=0):
        """Impulse train at `hz` impulses per second, lasting the given duration."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        ol, orr = self._offsets(offset)
        n = self._dur(ms, samples, steps, 50)
        self._add(Train(self.now + int(delay), n, L, gl, gr, ol, orr, hz, self.sr, float(amp)), amp)

    def noise(self, layer, ms=None, samples=None, steps=None, amp=0.3, pan=0.0, delay=0, offset=0,
              band=None, ramp=0):
        """Gated noise burst of an exact length. band=(lo_hz, hi_hz) for band-passed noise."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        ol, orr = self._offsets(offset)
        n = self._dur(ms, samples, steps, 4)
        table = self._inst.noise.get(band)
        v = NoiseBurst(self.now + int(delay), n, L, gl, gr, ol, orr, float(amp), float(ramp),
                       table, self._inst.noise.offset())
        self._add(v, amp)

    def blip(self, layer, hz, ms=None, samples=None, steps=None, amp=0.3, pan=0.0, delay=0, offset=0,
             ramp=24, wave="sine", duty=0.5):
        """Gated tone of exact length. ramp = edge length in samples (0 = hard cut)."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        ol, orr = self._offsets(offset)
        n = self._dur(ms, samples, steps, 30)
        a = self._inst.level_for(hz, float(amp))
        v = Blip(self.now + int(delay), n, L, gl, gr, ol, orr, float(hz), self.sr, a, float(ramp), wave, duty,
                 self._inst.bandlimit)
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))

    def chip(self, layer, hz, ms=None, samples=None, steps=None, amp=0.3, pan=0.0, delay=0, offset=0,
             wave="pulse", duty=0.5, partials=16, sweep=1.0, sweep_ms=30.0, decay_ms=0.0):
        """Additive chip note (see dsp/chip.py): wave = pulse|square|saw|triangle|noise built from
        `partials` sines; pitch glides from hz*sweep down to hz; level decays with decay_ms."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        ol, orr = self._offsets(offset)
        n = self._dur(ms, samples, steps, 100)
        a = self._inst.level_for(hz, float(amp))
        v = Chip(self.now + int(delay), n, L, gl, gr, ol, orr, float(hz), self.sr, a, wave, duty, partials,
                 sweep, sweep_ms, self.ms(decay_ms) if decay_ms else 0.0, self.rng if wave == "noise" else None)
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))

    def pad(self, layer, hz, ms=None, samples=None, steps=None, amp=0.3, pan=0.0, delay=0, offset=0,
            wave="saw", attack_ms=1500.0, release_ms=2500.0, detune_cents=7.0, copies=3, bright=0.5):
        """A soft held note (dsp/pad.py): detuned copies, slow attack, the release inside the length."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        ol, orr = self._offsets(offset)
        n = self._dur(ms, samples, steps, 4000)
        a = self._inst.level_for(hz, float(amp))
        start = self.now + int(delay)
        rng = np.random.default_rng((int(hz * 100) * 7919 + start) & 0xFFFFFFFF)   # its own: the piece's rng untouched
        v = Pad(start, n, L, gl, gr, ol, orr, float(hz), self.sr, a, wave, self.ms(attack_ms), self.ms(release_ms),
                detune_cents, copies, bright, rng)
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))

    def bell(self, layer, hz, ms=None, samples=None, steps=None, amp=0.3, pan=0.0, delay=0, offset=0,
             decay_ms=0.0, attack_ms=0.0, top_hz=None):
        """A glassy struck note (dsp/pad.py): inharmonic partials, the high ones dying first; attack_ms
        and top_hz soften it (a slower strike, the partials above top_hz left out)."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        ol, orr = self._offsets(offset)
        n = self._dur(ms, samples, steps, 3000)
        a = self._inst.level_for(hz, float(amp))
        start = self.now + int(delay)
        rng = np.random.default_rng((int(hz * 100) * 7919 + start) & 0xFFFFFFFF)
        v = Bell(start, n, L, gl, gr, ol, orr, float(hz), self.sr, a, self.ms(decay_ms) if decay_ms else 0, rng,
                 self.ms(attack_ms) if attack_ms else 0, top_hz)
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))

    def granular(self, layer, hz, ms=None, samples=None, steps=None, amp=0.3, pan=0.0, delay=0, offset=0,
                 grain_ms=140.0, density_hz=28.0, scan_jitter=0.15, src_s=4.0, reverse=True, shimmer=0.6,
                 pitch_ratios=PITCH_RATIOS, source=None):
        """A cloud of short grains of a bell-like tone at hz (dsp/granular.py), spread across the stereo
        field; reverse=True swells up into its end. source: a 1-D array (an external sample) to granulate
        instead. pan tilts the whole cloud; offset is accepted for symmetry but the cloud makes its own width."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        n = self._dur(ms, samples, steps, 8000)
        a = self._inst.level_for(hz, float(amp))
        start = self.now + int(delay)
        rng = np.random.default_rng((int(hz * 100) * 7919 + start) & 0xFFFFFFFF)   # its own: the piece's rng untouched
        v = GranularCloud(start, n, L, gl, gr, float(hz), self.sr, a, grain_ms, density_hz, scan_jitter, src_s,
                          reverse, shimmer, pitch_ratios, source, rng)
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))

    # --- held voices (5 Dec, ambient): they sound until v.release(at, samples); v.level_to() swells them
    def _rng(self, hz, start):
        return np.random.default_rng((int(hz * 100) * 7919 + start) & 0xFFFFFFFF)   # its own: the piece's rng untouched

    def drone(self, layer, hz, amp=0.3, attack_ms=8000.0, warmth=0.3, drift_cents=5.0, drift_s=60.0, delay=0,
              level=1.0, throb=None):
        """A held low drone (dsp/drone.py), mono and centred; throb=(rate_hz, depth) pulses it. Returns the voice."""
        L = self._inst.layer(layer)
        start = self.now + int(delay)
        a = self._inst.level_for(hz, float(amp))
        v = Drone(start, L, 1.0, 1.0, float(hz), self.sr, a * math.sqrt(0.5), self.ms(attack_ms), warmth,
                  drift_cents, drift_s, self._rng(hz, start), level, throb)
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))
        return v

    def wash(self, layer, hz, amp=0.3, pan=0.0, attack_ms=6000.0, wave="saw", detune_cents=8.0, copies=3,
             bright=0.4, lfo_s=40.0, lfo_depth=0.5, width=0.7, delay=0, level=1.0):
        """A held, slowly evolving pad tone (dsp/pad.py Wash), wide. Returns the voice."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        start = self.now + int(delay)
        a = self._inst.level_for(hz, float(amp))
        v = Wash(start, L, gl, gr, float(hz), self.sr, a, wave, self.ms(attack_ms), detune_cents, copies, bright,
                 lfo_s, lfo_depth, width, self._rng(hz, start), level)
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))
        return v

    def source_tone(self, layer, family, hz, params, amp=0.3, pan=0.0, attack_ms=6000.0, bright=0.4, width=0.7,
                    delay=0, level=1.0):
        """A held pad tone in one of the new sound sources (dsp/sources.py: "fm" or "resonator", 7 Dec),
        played like wash(). params: that family's genes (evo/sources.py). Returns the voice."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        start = self.now + int(delay)
        a = self._inst.level_for(hz, float(amp))
        k = {x: v for x, v in params.items() if x != "family"}
        cls = FMTone if family == "fm" else ResonatorTone
        v = cls(start, L, gl, gr, float(hz), self.sr, a, attack=self.ms(attack_ms), width=width, bright=bright,
                rng=self._rng(hz, start), level=level, **k)
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))
        return v

    def field(self, layer, name, amp=0.3, band=(200.0, 5000.0), attack_ms=8000.0, warmth=0.3, delay=0, level=1.0):
        """A held field-recording bed (dsp/field.py) from media/externals/ (loaded and cached off the
        audio thread: call field_load(name) while building the piece). Returns the voice; silent if
        there is no such recording."""
        L = self._inst.layer(layer)
        start = self.now + int(delay)
        v = FieldBed(start, L, math.sqrt(0.5), math.sqrt(0.5), load_field(name, self.sr), self.sr, float(amp),
                     band, self.ms(attack_ms), warmth, rng=self._rng(len(name) + 1.0, start), level=level)
        self._add(v, amp)
        return v

    def rumble(self, layer, amp=0.3, band=(32.0, 70.0), attack_ms=8000.0, delay=0, level=1.0):
        """A held low rumble: band-passed noise, left and right independent (dsp/field.py's FieldBed
        playing field.noise()), drifting slowly; its level moves from moment to moment like air, not a
        tone. Returns the voice."""
        L = self._inst.layer(layer)
        start = self.now + int(delay)
        v = FieldBed(start, L, math.sqrt(0.5), math.sqrt(0.5), field_noise(self.sr), self.sr, float(amp),
                     band, self.ms(attack_ms), 0.0, rng=self._rng(band[0], start), level=level)
        self._add(v, min(1.0, float(amp)))         # its amp is large (noise this narrow keeps little power): a velocity is 0-1
        return v

    def held_buffer(self, layer, buf, amp=0.3, band=(40.0, 250.0), attack_ms=8000.0, delay=0, level=1.0, drift=0.0):
        """A held bed from a prepared stereo buffer (e.g. dsp/paulstretch.py bed()), played like a
        field recording (FieldBed: looped, band-passed), centred unless `drift`, no saturation. Returns the voice."""
        L = self._inst.layer(layer)
        start = self.now + int(delay)
        v = FieldBed(start, L, math.sqrt(0.5), math.sqrt(0.5), buf, self.sr, float(amp),
                     band, self.ms(attack_ms), 0.0, rng=self._rng(band[1], start), level=level, drift=drift)
        self._add(v, min(1.0, float(amp)))
        return v

    @staticmethod
    def field_load(name: str, sr: int = 48000):
        return load_field(name, sr)

    def pluck(self, layer, hz, ms=None, samples=None, steps=None, amp=0.3, pan=0.0, delay=0, offset=0, decay_ms=0.0):
        """A soft plucked string (dsp/pad.py Pluck)."""
        L = self._inst.layer(layer)
        gl, gr = pan_gains(pan)
        ol, orr = self._offsets(offset)
        n = self._dur(ms, samples, steps, 2500)
        a = self._inst.level_for(hz, float(amp))
        start = self.now + int(delay)
        v = Pluck(start, n, L, gl, gr, ol, orr, float(hz), self.sr, a, self.ms(decay_ms) if decay_ms else 0,
                  self._rng(hz, start))
        self._add(v, amp)
        self._engine.events.emit((v.start, "freq", L.index, float(hz)))

    def tone(self, layer, hz=None, amp=None, pan=None, ramp=96, delay=0, voice=0, phase_r=None,
             wave="sine", duty=0.5):
        """Set a persistent, phase-continuous tone. Anything left as None keeps its value.
        ramp = samples to slide the level (frequency always changes instantly, phase-continuously)."""
        e = self._engine
        L = self._inst.layer(layer)
        key = (L.index, voice)
        t = e.tones.get(key)
        if t is None:
            t = Tone(L, self.sr, wave, duty, self._inst.bandlimit)
            t.exact = e.cyber is not None or e.layer_meter is not None   # pieces that listen to themselves: exact at any block size
            e.tones[key] = t
        at = self.now + int(delay)
        # remember the requested (pre-safety) values so the high/low level rule
        # always follows the tone's current frequency
        if hz is not None:
            t.req_hz = float(hz)
        if amp is not None:
            t.req_amp = float(amp)
        if hz is not None or amp is not None:
            amp = self._inst.level_for(t.req_hz, t.req_amp)
        t.schedule(at, hz, amp, pan, ramp, phase_r)
        if hz is not None:
            e.events.emit((at, "freq", L.index, float(hz)))
        if amp is not None and amp > 0 and L.eff != 0.0:
            e.events.emit((at, "onset", L.index, float(amp), L.name, "tone", 0))

    def cut(self, ms=None, samples=None, steps=None, delay=0):
        """Full-mix silence: everything is hard-gated to digital zero for the duration."""
        e = self._engine
        n = self._dur(ms, samples, steps, 125)
        a = self.now + int(delay)
        e.bus.add_cut(a, a + n)
        e.events.emit((a, "cut", 1))
        e.events.emit((a + n, "cut", 0))

    @property
    def fx(self):
        """Current effector values (read-only). Set by the regulators, never by the piece."""
        import types as _t
        return _t.MappingProxyType(self._engine.fx)

    @property
    def disturbance(self) -> dict:
        """Current disturbance values, e.g. {'register': +12.0} semitones, decaying to 0."""
        return dict(self._engine.disturb)

    def retarget(self, shifts: dict):
        """Shift the self-regulation targets (from the piece's own) from now on: a section's goals."""
        cy = self._engine.cyber
        if cy is not None:
            cy.cmds.append((self.now, ("retarget", dict(shifts or {}))))

    def sensor(self, name: str, default: float = 0.0) -> float:
        """Sensor value (0-1) as the controller heard it, arriving with its control result
        (tick time + the 200 ms control delay), so live and offline read the same value at the
        same sample. Before the first result: `default`."""
        cy = self._engine.cyber
        return default if cy is None else float(getattr(cy, "heard", {}).get(name, default))

    def layer_energy(self):
        """For pieces with METER_LAYERS = True: each layer's K-weighted energy, indexed like the
        piece's layers, from the call before last to the last call, to the sample (called on
        every bar line: the bar before this one, which has fully sounded). None before there is
        a whole reading, and for other pieces."""
        m = self._engine.layer_meter
        if m is None:
            return None
        m.mark(self.now)
        return m.take()

    def picture(self):
        """Live, with the TD loop: {"motion": the picture's motion (0.5 = as usual), "weight": how
        far it counts (the loop's coupling while TD is linked, else 0)}. None offline."""
        return self._engine.picture

    def bits(self, s: str):
        """Publish the current binary pattern (shown in the GUI, sent over OSC)."""
        self._engine.bits = str(s)
        self._engine.events.emit((self.now, "bits", str(s)))

    def set_bpm(self, bpm: float):
        """Change tempo; takes effect exactly on the next bar line."""
        self._engine.pending_bpm = float(bpm)
