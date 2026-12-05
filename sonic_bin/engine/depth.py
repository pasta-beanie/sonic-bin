"""Depth (phase 8): four layers with fixed roles around whatever is playing.

  bed      a continuous pad on the current chord: never silent, changes slowly
  pulse    a steady grid of short plucks on the playing organism's own beat, on the chord
           (the chord comes from harmony.py: a six-chord just-intonation cycle, 2-5 min a chord,
           the bed voice-leading smoothly into each new chord; the events ignore it)
  events   the playing organism (or piece) itself, untouched
  texture  grains of sonic-bin's own last 30 s, band-passed

Space (step 2): each layer sends some of itself to one tempo-synced feedback delay and one
reverb (an 8-line feedback delay network, dsp/reverb.py); their returns join the mix. The
master bus's lookahead limiter and hard -1 dBFS ceiling catch everything after that.

Drifting set points (step 4): one slow "energy" curve (periods of 2-5 min) plus a little of
each dimension's own swells and ebbs. It shifts the playing organism's density and brightness
targets (as the TouchDesigner loop does), and moves the layers with them: the pulse gets
busier and louder, the texture denser, bed and texture brighter, and the bed's voicing climbs.
So the music builds and releases by itself.

Each layer has its own level. The mixer keeps the bed audible: it rides the bed a fixed
distance under the events' loudness and never lets it fall below a floor. A hard silence
cut drops everything except the bed.

Evolution and homeostasis do not change: only the live session switches depth on
(config.toml [depth]). The organism's own sensors still hear the organism alone, and
offline renders (breeder, Ears --offline, tests) play it alone, exactly as before.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal

from ..dsp.fx import FeedbackDelay
from ..dsp.oscillators import pan_gains
from ..dsp.reverb import FDNReverb
from .harmony import HOME_HZ, Harmony, voice_lead

TWO_PI = 2.0 * math.pi
DEFAULTS = {
    "enabled": True,
    "bed_floor_db": -36.0,      # the bed's quietest level (RMS dBFS): never below this while playing
    "bed_under_db": -9.0,       # ... and it rides this far under the events' loudness
    "bed_max_db": -20.0,        # ... but never above this
    "pulse_db": -24.0,          # peak level of a downbeat pluck
    "events_db": 0.0,           # the organism, as it is
    "texture_db": 0.0,          # grain level relative to the sound they are taken from
    "texture_grains_per_s": 5.0,
    # space: how much of each layer goes to the delay and to the reverb (0-1)
    "delay_send": {"bed": 0.0, "pulse": 0.5, "events": 0.18, "texture": 0.3},
    "reverb_send": {"bed": 0.45, "pulse": 0.35, "events": 0.22, "texture": 0.7},
    "delay_beats": 0.75,        # delay time in beats of the playing organism (0.75 = a dotted eighth)
    "delay_feedback": 0.4,
    "reverb_seconds": 3.0,      # decay time (T60)
    "delay_db": 0.0,            # return levels
    "reverb_db": 0.0,
    "chord_min_s": 120.0,       # harmony: each chord holds this long at least ...
    "chord_max_s": 300.0,       # ... and at most
    "drift_min_s": 120.0,       # drifting set points: the slowest swells take this long ...
    "drift_max_s": 300.0,       # ... to this long
    "drift_density": 0.12,      # how far the organism's density target swings either way (0-1 scale)
    "drift_brightness": 0.10,   # ... and its brightness target
    "drift_register": 5.0,      # how far the bed's voicing and the pulse climb or sink (semitones)
}
VOICING = (1.0, 1.5, 2.0, 2.5)  # the bed's first voicing: root, fifth, octave, major tenth
BED_RANGE = (80.0, 440.0)       # voices are kept within this range (Hz) when they move
METER_EVERY_S = 0.035          # per-layer levels go out as a "depth" event this often (OSC: max 30/s)
BRIGHT_HZ = (60.0, 6000.0)     # measured brightness: 0 = this low (Hz), 1 = this high, log scale


def db(x: float) -> float:
    return 10.0 ** (x / 20.0)


class Bed:
    """Four sine voices with a few harmonics each. Every voice breathes on its own slow
    cycle (23-47 s), so the pad keeps changing without ever stopping."""

    H = 4                                   # harmonics per voice
    GLIDE_S = 2.5                           # voice-leading glide time constant (settled in ~8 s)

    def __init__(self, sr: int, rng):
        self.sr = sr
        self.n = len(VOICING)
        self.home = np.array([HOME_HZ * r for r in VOICING])
        self.hz = self.home.copy()
        self.target = self.hz.copy()
        self.register = 0.0                 # semitones: where the voicing is pulled (step 4 drifts it)
        self.phase = np.zeros((self.n, self.H))
        self.period = rng.uniform(23.0, 47.0, self.n)
        self.offset = rng.uniform(0, TWO_PI, self.n)
        pans = np.linspace(-0.6, 0.6, self.n)
        g = np.array([pan_gains(p) for p in pans])
        self.gl, self.gr = g[:, 0], g[:, 1]
        self.bright = 0.25                  # 0 = pure sines, 1 = strong upper harmonics
        self.harm = np.arange(1, self.H + 1, dtype=float)

    def retarget(self, tones) -> None:
        """A new chord: each voice glides to its nearest chord tone (least total movement)."""
        lo, hi = BED_RANGE
        new = []
        for f in voice_lead(list(self.target), list(tones), anchor=list(self.home * 2.0 ** (self.register / 12.0))):
            while f > hi:
                f /= 2
            while f < lo:
                f *= 2
            new.append(f)
        self.target = np.array(new)

    def amps(self, t: float) -> np.ndarray:
        return 0.55 + 0.45 * np.sin(TWO_PI * t / self.period + self.offset)

    def render(self, n: int, t0: float, out: np.ndarray) -> None:
        """Unit-RMS bed (before its level) into out (n, 2)."""
        sr = self.sr
        f0 = self.hz
        f1 = f0 * (self.target / f0) ** (1.0 - math.exp(-n / (self.GLIDE_S * sr)))   # glide in pitch
        self.hz = f1
        F0 = f0[:, None] * self.harm[None, :]                           # (V, H) at the block start
        F1 = f1[:, None] * self.harm[None, :]                           # ... and end (linear in between)
        w = np.where(F1 < 0.45 * sr, self.bright ** (self.harm - 1), 0.0)  # (V, H) harmonic weights
        k = np.arange(n)
        ph = self.phase[:, :, None] + (TWO_PI / sr) * (F0[:, :, None] * k
                                                      + (F1 - F0)[:, :, None] * (k * k / (2.0 * n)))
        voice = (np.sin(ph) * w[:, :, None]).sum(axis=1)                # (V, n)
        self.phase = (self.phase + (TWO_PI / sr) * (F0 * n + (F1 - F0) * n / 2.0)) % TWO_PI
        a0, a1 = self.amps(t0), self.amps(t0 + n / sr)
        ramp = a0[:, None] + (a1 - a0)[:, None] * (k / max(1, n))[None, :]
        voice *= ramp
        # unit RMS: each voice's mean power is a^2 * sum(w^2) / 2
        pw = float(((0.5 * (a0 + a1)) ** 2 * (w ** 2).sum(axis=1)).sum() / 2.0)
        norm = 1.0 / math.sqrt(max(pw, 1e-9))
        out[:, 0] = (voice * self.gl[:, None]).sum(axis=0) * norm
        out[:, 1] = (voice * self.gr[:, None]).sum(axis=0) * norm


class Pulse:
    """A steady grid of short plucks locked to the playing piece's own bar: 2-16 per bar,
    whichever lands closest to four a second. The downbeat plays the root, the other hits
    walk up the chord. Accents follow the metre."""

    DECAY_S = 0.09

    def __init__(self, sr: int):
        self.sr = sr
        self.notes: list = []               # [start sample, hz, amp, gl, gr]
        self.k = 0
        self.c = None                       # plucks per bar, chosen at each bar line

    @staticmethod
    def hits_per_bar(steps_per_bar: int, bar_s: float, rate: float = 4.0) -> int:
        best, best_d = 1, 1e9
        for c in (2, 4, 8, 16):
            if steps_per_bar % c == 0:
                d = abs(math.log(c / bar_s / rate))
                if d < best_d:
                    best, best_d = c, d
        return best if best_d < 1e9 else steps_per_bar

    def on_step(self, s: int, step_in_bar: int, steps_per_bar: int, bar_s: float, chord_hz, amp: float,
                rate: float = 4.0, register: float = 0.0):
        """rate: plucks per second wanted (the grid is chosen at each bar line); register: semitones."""
        if step_in_bar == 0 or self.c is None or steps_per_bar % self.c:
            self.c = self.hits_per_bar(steps_per_bar, bar_s, rate)
        c = self.c
        every = steps_per_bar // c
        if step_in_bar % every:
            return
        i = step_in_bar // every
        strength = 1.0 if i == 0 else 0.7 if (c >= 4 and i % (c // 4) == 0) else 0.45
        if i == 0:
            hz = chord_hz[0]
            while hz < 110.0 * 2 ** (register / 12):
                hz *= 2
            pan = 0.0
        else:
            self.k += 1
            hz = chord_hz[1 + (self.k % (len(chord_hz) - 1))]
            while hz < 220.0 * 2 ** (register / 12):
                hz *= 2
            pan = 0.35 if self.k % 2 else -0.35
        gl, gr = pan_gains(pan)
        self.notes.append([int(s), float(hz), amp * strength, gl, gr])

    def render(self, bstart: int, n: int, out: np.ndarray) -> None:
        out.fill(0.0)
        if not self.notes:
            return
        sr = self.sr
        keep = []
        k = np.arange(n)
        for note in self.notes:
            s, hz, a, gl, gr = note
            t = (bstart - s + k) / sr
            if t[0] > 8 * self.DECAY_S:
                continue                    # finished
            keep.append(note)
            if t[-1] < 0:
                continue                    # not started yet
            tt = np.maximum(t, 0.0)
            env = (t >= 0) * (1.0 - np.exp(-tt / 0.002)) * np.exp(-tt / self.DECAY_S)
            y = a * env * (np.sin(TWO_PI * hz * tt) + 0.3 * np.sin(TWO_PI * 2 * hz * tt))
            out[:, 0] += y * gl
            out[:, 1] += y * gr
        self.notes = keep


class Texture:
    """Grains of the last 30 s of sonic-bin's own sound (bed + pulse + events), band-passed.
    A grain is 80-300 ms of the past, Hann-windowed, at half, normal or double speed,
    placed anywhere in the stereo field."""

    SECONDS = 30
    MIN_AGE_S = 1.0                         # never read the last second (it is still being written)

    def __init__(self, sr: int, rng, grains_per_s: float):
        self.sr = sr
        self.rng = rng
        self.cap = self.SECONDS * sr
        self.ring = np.zeros((self.cap, 2), np.float32)
        self.written = 0
        self.grains: list = []              # [start (engine sample), source frame, length, rate, gl, gr]
        self.rate = grains_per_s
        self.next_at = None
        self.bright = 0.4                   # band centre: 0 = 300 Hz .. 1 = 6 kHz
        self._centre = None
        self.sos = None
        self.zi = None
        self._set_band()

    def _set_band(self):
        c = 300.0 * 20.0 ** self.bright
        if self._centre is not None and abs(c / self._centre - 1) < 0.05:
            return
        self._centre = c
        self.sos = signal.butter(1, [c / 2.0, min(c * 2.0, 0.45 * self.sr)], btype="band", fs=self.sr, output="sos")
        if self.zi is None:
            self.zi = np.zeros((self.sos.shape[0], 2, 2))

    def record(self, x: np.ndarray) -> None:
        n = x.shape[0]
        w = self.written % self.cap
        a = min(n, self.cap - w)
        self.ring[w:w + a] = x[:a]
        if n > a:
            self.ring[:n - a] = x[a:]
        self.written += n

    def _spawn(self, bstart: int, n: int):
        sr = self.sr
        if self.next_at is None:
            self.next_at = bstart
        while self.next_at < bstart + n:
            at = self.next_at
            self.next_at += max(1, int(self.rng.exponential(sr / max(self.rate, 1e-3))))
            # the oldest second is left alone too: it is overwritten while a grain would play it
            avail = min(self.written, self.cap - sr) - int(self.MIN_AGE_S * sr)
            if avail < sr // 2:
                continue
            length = int(self.rng.uniform(0.08, 0.30) * sr)
            rate = float(self.rng.choice([0.5, 1.0, 1.0, 2.0]))
            if avail < length * rate + 1:
                continue
            back = int(self.MIN_AGE_S * sr) + int(self.rng.uniform(length * rate, avail))
            src = self.written - back                     # absolute frame index in the recording
            gl, gr = pan_gains(float(self.rng.uniform(-0.9, 0.9)))
            self.grains.append([at, src, length, rate, gl, gr])

    def render(self, bstart: int, n: int, out: np.ndarray) -> None:
        out.fill(0.0)
        self._spawn(bstart, n)
        keep = []
        k = np.arange(n)
        for gr_ in self.grains:
            at, src, length, rate, gl, gr = gr_
            i = bstart + k - at                           # position inside the grain
            if i[0] >= length:
                continue
            keep.append(gr_)
            m = (i >= 0) & (i < length)
            if not m.any():
                continue
            ii = i[m]
            win = 0.5 - 0.5 * np.cos(TWO_PI * ii / length)
            pos = (src + (ii * rate).astype(np.int64)) % self.cap
            mono = self.ring[pos].mean(axis=1) * win
            out[m, 0] += mono * gl
            out[m, 1] += mono * gr
        self.grains = keep
        self._set_band()
        y, self.zi = signal.sosfilt(self.sos, out[:n], axis=0, zi=self.zi)
        out[:n] = y


class Drift:
    """Very slow set points. One shared energy curve (two sines) plus a quarter of each
    dimension's own sine, so density, brightness and register build and release together
    without moving in lockstep. Each value is -1..1, a function of engine time only."""

    NAMES = ("density", "brightness", "register")

    def __init__(self, rng, lo: float, hi: float):
        self.energy = [(rng.uniform(lo, hi), rng.uniform(0, TWO_PI), a) for a in (0.6, 0.4)]
        self.own = {k: (rng.uniform(lo, hi), rng.uniform(0, TWO_PI)) for k in self.NAMES}

    def at(self, t: float) -> dict:
        e = sum(a * math.sin(TWO_PI * t / p + ph) for p, ph, a in self.energy)
        return {k: 0.75 * e + 0.25 * math.sin(TWO_PI * t / p + ph) for k, (p, ph) in self.own.items()}


class Depth:
    """The four-layer mixer. process() takes the events (the organism's mix) for one block
    and returns the whole mix; it is called from the audio thread, before the master bus."""

    LAYERS = ("bed", "pulse", "events", "texture")

    def __init__(self, sr: int, max_block: int, cfg: dict | None = None, seed: int = 0, events=None):
        c = {**DEFAULTS, **(cfg or {})}
        self.cfg = c
        self.sr = sr
        self.rng = np.random.default_rng(seed)
        self.bed = Bed(sr, self.rng)
        self.pulse = Pulse(sr)
        self.texture = Texture(sr, self.rng, float(c["texture_grains_per_s"]))
        self.events = events                      # the engine's event log (levels go out as "depth" events)
        self.buf = {name: np.zeros((max_block, 2)) for name in self.LAYERS}
        self.out = np.zeros((max_block, 2))
        self.ev_rms = 0.0                         # the events' loudness, smoothed (~3 s)
        self.bed_gain = db(c["bed_floor_db"])
        self.fade = 0.0                           # 0..1: follows play / stop over about a second
        self.level = {name: 0.0 for name in self.LAYERS}   # per-layer RMS, smoothed (~150 ms)
        self._ms = {"bed": 0.0, "texture": 0.0}  # mean square, and of its sample-to-sample change, smoothed:
        self._dms = {"bed": 0.0, "texture": 0.0}  # ... together they say how high the sound's energy sits
        self.brightness = {"bed": 0.0, "texture": 0.0}     # 0-1, measured from the sound (for /sb/.../bright)
        self._next_meter = 0
        self.harmony = Harmony(self.rng, float(c["chord_min_s"]), float(c["chord_max_s"]))
        self.chord_i = None
        self.chord_hz = self.harmony.tones(0)
        self.drift = Drift(self.rng, float(c["drift_min_s"]), float(c["drift_max_s"]))
        self.dv = self.drift.at(0.0)
        self._shift_for = None                    # the controller last told its target shifts
        self._next_shift = 0
        self.bar_at, self.beat_len = 0, 0.0       # where the playing piece's beat is (for /sb/pulse/phase)
        # space
        self.sends = {k: {**DEFAULTS[k], **(c.get(k) or {})} for k in ("delay_send", "reverb_send")}
        self.delay = FeedbackDelay(sr, max_s=2.0, damping_hz=3500.0)
        self.delay.set(time=0.375, feedback=float(c["delay_feedback"]), mix=1.0)
        self.reverb = FDNReverb(sr, float(c["reverb_seconds"]))
        self.dsend, self.rsend = np.zeros((max_block, 2)), np.zeros((max_block, 2))
        self.dwet, self.rwet = np.zeros((max_block, 2)), np.zeros((max_block, 2))
        self.layers_on = True                     # False: a piece that brings its own (DEPTH = "space"): events + space only
        self._base = (dict(c), {k: dict(v) for k, v in self.sends.items()})
        self._space_over = {}                     # a style's space (set_space): none

    def set_space(self, over: dict) -> None:
        """A style's room (sonic_bin/styles/base.py Space): these DEFAULTS keys over the configured
        ones, e.g. {"reverb_seconds": 8.0, "reverb_send": {"events": 0.5}}; {} puts the configured
        room back. Small (a few dicts and the reverb's decay table), so the audio thread may call it on
        a bar line; a no-op when nothing changes."""
        over = dict(over or {})
        if over == self._space_over:
            return
        self._space_over = over
        base, sends = self._base
        self.cfg = {**base, **{k: v for k, v in over.items() if k not in ("delay_send", "reverb_send")}}
        self.sends = {k: {**sends[k], **(over.get(k) or {})} for k in sends}
        self.delay.set(feedback=float(self.cfg["delay_feedback"]))
        self.reverb.set(float(self.cfg["reverb_seconds"]))

    # --- sequencing (audio thread, from the engine's main grid) ---------------------------
    def on_step(self, s: int, step_in_bar: int, transport) -> None:
        bar_s = transport.bar_len / self.sr
        if step_in_bar == 0:                       # the delay follows the organism's tempo, bar by bar
            self.delay.set(time=float(self.cfg["delay_beats"]) * bar_s / transport.beats_per_bar)
            self.bar_at, self.beat_len = s, transport.bar_len / transport.beats_per_bar
        if not self.layers_on:
            return                                 # no plucks are queued while the piece brings its own pulse
        dv = self.dv["density"]
        self.pulse.on_step(s, step_in_bar, transport.steps_per_bar, bar_s, self.chord_hz,
                           db(self.cfg["pulse_db"] + 4.0 * dv), rate=4.0 * 2.0 ** dv,
                           register=float(self.cfg["drift_register"]) * self.dv["register"])

    def target_shift(self, s: int, controller) -> dict | None:
        """Once a second (and at once for a new organism): how far the drifting set points move
        the organism's own density and brightness targets."""
        if controller is self._shift_for and s < self._next_shift:
            return None
        self._shift_for = controller
        self._next_shift = s + self.sr
        c = self.cfg
        return {"density": round(float(c["drift_density"]) * self.dv["density"], 4),
                "brightness": round(float(c["drift_brightness"]) * self.dv["brightness"], 4)}

    # --- audio --------------------------------------------------------------------------
    def process(self, events: np.ndarray, bstart: int, n: int, playing: bool, cut) -> np.ndarray:
        """events: (n, 2) the organism's block (already through its own effects and its silence
        cuts). cut: the bus's cut gain for this block (n,) or None. Returns the full mix (n, 2)."""
        sr = self.sr
        c = self.cfg
        b = {name: self.buf[name][:n] for name in self.LAYERS}
        t0 = bstart / sr
        i, _ = self.harmony.at(t0)
        if i != self.chord_i and self.layers_on:
            self._chord(i, bstart)
        dv = self.dv = self.drift.at(t0)
        self.bed.bright = 0.25 + 0.15 * dv["brightness"]
        self.bed.register = float(c["drift_register"]) * dv["register"]
        self.texture.bright = 0.4 + 0.3 * dv["brightness"]
        self.texture.rate = float(c["texture_grains_per_s"]) * 2.0 ** dv["density"]
        # play / stop: everything fades in or out over about a second
        target = 1.0 if playing else 0.0
        f0 = self.fade
        self.fade += (target - self.fade) * (1.0 - math.exp(-n / (0.4 * sr)))
        fade = np.linspace(f0, self.fade, n, endpoint=False)[:, None] if f0 != self.fade else self.fade

        ev = b["events"]
        np.multiply(events, db(c["events_db"]), out=ev)
        ev_rms = float(np.sqrt(np.mean(ev ** 2))) if n else 0.0
        self.ev_rms += (ev_rms - self.ev_rms) * (1.0 - math.exp(-n / (3.0 * sr)))
        # the bed rides under the events, never below its floor, never above its ceiling
        want = min(db(c["bed_max_db"]), max(db(c["bed_floor_db"]), self.ev_rms * db(c["bed_under_db"])))
        g0 = self.bed_gain
        self.bed_gain += (want - self.bed_gain) * (1.0 - math.exp(-n / (2.0 * sr)))
        if self.layers_on:
            self.bed.render(n, t0, b["bed"])
            b["bed"] *= np.linspace(g0, self.bed_gain, n, endpoint=False)[:, None]
            self.pulse.render(bstart, n, b["pulse"])
            self.texture.render(bstart, n, b["texture"])
            b["texture"] *= db(c["texture_db"])
        else:                                      # the piece plays its own bed, pulse and texture
            b["bed"].fill(0.0)
            b["pulse"].fill(0.0)
            b["texture"].fill(0.0)

        # hard cuts silence everything but the bed (the events arrive already cut)
        if cut is not None:
            b["pulse"] *= cut[:, None]
            b["texture"] *= cut[:, None]
        out = self.out[:n]
        np.add(b["bed"], b["pulse"], out=out)
        out += ev
        if playing or f0 > 0:
            self.texture.record(out)               # the texture's source: bed + pulse + events (dry)
        out += b["texture"]
        out += self._space(b, n, cut)
        out *= fade
        self._meter(b, bstart, n, fade)
        return out

    def _chord(self, i: int, s: int) -> None:
        """The harmony moves on: the pulse plays the new chord at once, the bed glides into it."""
        self.chord_i = i
        self.chord_hz = self.harmony.tones(i)
        self.bed.retarget(self.chord_hz)
        if self.events is not None:
            self.events.emit((s, "chord", i, self.harmony.name(i)))

    def _space(self, b: dict, n: int, cut) -> np.ndarray:
        """Sends -> delay and reverb -> their wet returns (a hard cut silences the returns too)."""
        ds, rs = self.dsend[:n], self.rsend[:n]
        ds.fill(0.0)
        rs.fill(0.0)
        for name in self.LAYERS:
            a, r = self.sends["delay_send"].get(name, 0.0), self.sends["reverb_send"].get(name, 0.0)
            if a:
                ds += a * b[name]
            if r:
                rs += r * b[name]
        dw, rw = self.dwet[:n], self.rwet[:n]
        dw[:] = ds
        self.delay.process(dw)                     # adds the echoes to its input in place
        dw -= ds                                   # ... so this leaves the echoes alone
        self.reverb.process(rs, rw)
        dw *= db(self.cfg["delay_db"])
        dw += rw * db(self.cfg["reverb_db"])
        if cut is not None:
            dw *= cut[:, None]
        return dw

    def _measure_brightness(self, b: dict, n: int) -> None:
        """How bright each layer actually sounds, 0-1. For a sine of frequency f the RMS of its
        sample-to-sample change is 2*sin(pi*f/sr) times its own RMS, so that ratio gives the
        frequency the layer's energy sits at (weighted towards the highs, like the ear). Smoothed
        over ~300 ms; held while the layer is silent; mapped on a log scale, BRIGHT_HZ -> 0..1."""
        if n < 2:
            return
        a = 1.0 - math.exp(-n / (0.3 * self.sr))
        lo, hi = BRIGHT_HZ
        for name in self._ms:
            x = b[name]
            self._ms[name] += (float(np.mean(x[1:] ** 2)) - self._ms[name]) * a
            self._dms[name] += (float(np.mean(np.diff(x, axis=0) ** 2)) - self._dms[name]) * a
            if self._ms[name] > 1e-10:                 # about -100 dBFS: below that, keep the last value
                ratio = math.sqrt(self._dms[name] / self._ms[name])
                hz = self.sr / math.pi * math.asin(min(1.0, ratio / 2.0))
                self.brightness[name] = min(1.0, max(0.0, math.log(max(hz, lo) / lo) / math.log(hi / lo)))

    def _meter(self, b: dict, bstart: int, n: int, fade) -> None:
        a = 1.0 - math.exp(-n / (0.15 * self.sr))
        f = float(np.mean(fade)) if isinstance(fade, np.ndarray) else float(fade)
        for name in self.LAYERS:
            r = float(np.sqrt(np.mean(b[name] ** 2))) * f if n else 0.0
            self.level[name] += (r - self.level[name]) * a
        self._measure_brightness(b, n)
        if self.events is not None and bstart >= self._next_meter:
            self._next_meter = bstart + int(METER_EVERY_S * self.sr)
            ev = {k: round(v, 6) for k, v in self.level.items()}
            ev.update({"drift_" + k: round(v, 4) for k, v in self.dv.items()})
            # for the TouchDesigner contract (osc/sender.py): everything 0-1
            ev["bed_bright"] = round(self.brightness["bed"], 4)
            ev["texture_bright"] = round(self.brightness["texture"], 4)
            ev["pulse_phase"] = round(((bstart - self.bar_at) / self.beat_len) % 1.0, 4) if self.beat_len else 0.0
            ev["harmony"] = round(self.harmony.position(bstart / self.sr), 5)
            self.events.emit((bstart, "depth", ev))
