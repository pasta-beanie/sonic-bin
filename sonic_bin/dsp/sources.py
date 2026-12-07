"""New ways for a pad to make sound (7 Dec day session, IDEAS 50): soft FM and noise through tuned
resonators. Each is a held voice like dsp/pad.py's Wash (one chord tone, held until released, its
level and brightness on Lines), so PadPart's voice-leading plays them unchanged.

  FMTone         a sine carrier on the chord tone and one sine modulator at `ratio` times it. ratio
                 near a whole number is warm (harmonic sidebands); between them (1.41, 2.76) it is
                 glass or worn metal. The modulation index wanders slowly on its own (drift_s), apart
                 from the level, and `bloom` adds extra index at the start that settles over
                 bloom_s: a brighter spectrum that fades back. A pure function of local time, so the
                 phase is continuous at any block size. The index is capped so the highest
                 significant sideband (Carson: carrier + (index + 2) x modulator) stays under TOP_HZ:
                 nothing aliases, the top stays soft.
  ResonatorTone  white noise (left and right independent) exciting a small bank of damped
                 two-pole resonances on the chord tone's partials (1, 2, 3 ..., each k^spacing: 1
                 harmonic, above 1 stretched like a stiff bar). ring_s is each resonance's ring time
                 (T60): short is breath, long is a hollow ringing body. colour tilts the partials (0
                 dark .. 1 bright), air mixes in a broad band of the same noise (the unpitched part).
                 Each resonance's gain is scaled by 1/sqrt(its bandwidth), so a long ring is not
                 louder than a short one. The filters keep their state across blocks; the noise is
                 faded in and out at the INPUT, so after release the body rings out on its own over
                 at most ring_s (the voice ends when that tail has decayed by 60 dB).

Both build their coefficients with plain math at construction (no scipy design, no file access),
like Wash, so a chord change on the audio thread costs no more than it did.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal

from .automation import HOLD, Held, Line, rise
from .envelopes import IDX
from .field import noise as noise_buffer

TOP_HZ = 4000.0                 # the highest sideband or resonance a source may reach
FM_GAIN = 0.32                  # an FM tone's level against a Wash tone at the same amp (measured solo, 7 Dec)
LOW_MONO_HZ, WIDE_HZ = 120.0, 400.0
FAMILIES = ("wash", "fm", "resonator")


def _narrow(hz: float) -> float:
    """0 at 120 Hz (the low end stays mono), 1 from 400 Hz up (as dsp/pad.Wash)."""
    return min(1.0, max(0.0, (hz - LOW_MONO_HZ) / (WIDE_HZ - LOW_MONO_HZ)))


class FMTone(Held):
    kind = "fm"
    stereo = True

    def __init__(self, start, layer, gl, gr, hz, sr, amp, attack=0, ratio=1.0, index=0.5, drift_s=40.0,
                 bloom=0.0, bloom_s=8.0, width=0.6, bright=0.5, rng=None, level=1.0):
        self.start, self.length, self.layer = start, HOLD, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, 0, 0
        self.amp, self.hz, self.sr = float(amp), float(hz), int(sr)
        self.attack, self.rel = float(max(1, attack)), 1.0
        self.lv, self.br = Line(level), Line(min(1.0, max(0.0, float(bright))))
        rng = rng or np.random.default_rng(0)
        self.ratio = float(ratio)
        fm = self.hz * self.ratio
        self.imax = max(0.0, (min(TOP_HZ, 0.4 * sr) - self.hz) / max(1e-9, fm) - 2.0)   # Carson: the top under TOP_HZ
        self.index, self.bloom = float(index), float(bloom)
        self.bloom_n = max(1.0, float(bloom_s) * sr)
        self.dw = 2 * math.pi / max(1.0, float(drift_s) * sr)
        self.dph = float(rng.uniform(0, 2 * math.pi))
        w = float(width) * _narrow(self.hz)
        self.off = 0.15 * w                                   # Hz: left a little flat, right a little sharp
        self.wc = 2 * math.pi * self.hz / sr
        self.wm = 2 * math.pi * fm / sr
        self.pc = rng.uniform(0, 2 * math.pi, 2)
        self.pm = rng.uniform(0, 2 * math.pi, 2)
        self.pan = 0.5 * w

    def bright_to(self, at: int, value: float, samples: int) -> None:
        self.br.set(int(at) - self.start, min(1.0, max(0.0, float(value))), samples)

    def index_at(self, t: np.ndarray) -> np.ndarray:
        """The modulation index at local samples t: its own slow drift and the bloom, x the brightness
        (the weather's), capped for the sidebands."""
        i = self.index * (1.0 + 0.35 * np.sin(self.dw * t + self.dph))
        if self.bloom > 0:
            i = i + 2.5 * self.bloom * np.exp(-t / self.bloom_n)
        i = i * (0.5 + self.br.values(t))
        return np.clip(i, 0.0, self.imax)

    def render_stereo(self, out, t0, n, gain, tmp1, tmp2):
        t = IDX[:n] + float(t0)
        idx = self.index_at(t)
        e = self.env(t) * (self.amp * gain)
        for c, sgn in ((0, -1.0), (1, 1.0)):
            dw = 2 * math.pi * sgn * self.off / self.sr
            y = np.sin((self.wc + dw) * t + self.pc[c] + idx * np.sin(self.wm * t + self.pm[c]))
            g = (self.gl, self.gr)[c] * (1.0 + sgn * self.pan) * math.sqrt(0.5)
            out[:, c] += y * e * (g * FM_GAIN)


def _resonance(f: float, bw: float, sr: int) -> np.ndarray:
    """One two-pole band-pass (constant 0 dB peak) as an SOS row: centre f, bandwidth bw (Hz)."""
    w0 = 2 * math.pi * f / sr
    q = max(0.5, f / max(1e-3, bw))
    alpha = math.sin(w0) / (2 * q)
    a0 = 1 + alpha
    return np.array([alpha / a0, 0.0, -alpha / a0, 1.0, -2 * math.cos(w0) / a0, (1 - alpha) / a0])


RES_PARTIALS = 4
RES_GAIN = 4.4                  # the resonances' level against a Wash tone at the same amp (measured solo, 7 Dec)
AIR_GAIN = 0.42                 # the air band's, at its bandwidth for a 660 Hz tone (AIR_REF_HZ)
AIR_REF_HZ = 2772.0


class ResonatorTone(Held):
    kind = "resonator"
    stereo = True

    def __init__(self, start, layer, gl, gr, hz, sr, amp, attack=0, ring_s=1.5, spacing=1.0, colour=0.5,
                 air=0.15, width=0.6, bright=0.5, rng=None, level=1.0):
        self.start, self.length, self.layer = start, HOLD, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, 0, 0
        self.amp, self.hz, self.sr = float(amp), float(hz), int(sr)
        self.attack, self.rel = float(max(1, attack)), 1.0
        self.lv, self.br = Line(level), Line(min(1.0, max(0.0, float(bright))))
        rng = rng or np.random.default_rng(0)
        ring = min(8.0, max(0.1, float(ring_s)))
        self.tail = int(ring * sr)                            # how long it rings on after the noise stops
        bw = 6.91 / (math.pi * ring)                          # a two-pole resonance's bandwidth for this T60
        rows, gains = [], []
        k = np.arange(1, RES_PARTIALS + 1, dtype=np.float64)
        fs = self.hz * k ** max(1.0, float(spacing))
        tilt = 2.2 - 1.8 * min(1.0, max(0.0, float(colour)))   # dark: the upper partials fall fast
        for f, kk in zip(fs, k):
            if f >= min(TOP_HZ, 0.45 * sr):
                break
            rows.append(_resonance(float(f), bw, sr))
            gains.append(kk ** -tilt)
        self.sos = np.array(rows) if rows else np.array([_resonance(self.hz, bw, sr)])
        g = np.array(gains or [1.0])
        # the partials' tilt at unit power, x 1/sqrt(bandwidth): a long ring is about as loud as a short one
        self.g = g / math.sqrt(float((g ** 2).sum())) * RES_GAIN * math.sqrt(30.0 / bw)
        self.zi = np.zeros((len(self.sos), 2, 2))              # each resonance's state, left and right
        lo, hi = max(40.0, self.hz * 0.8), min(TOP_HZ, self.hz * 5.0)
        self.air_sos = np.array([_resonance(math.sqrt(lo * hi), hi - lo, sr)])
        self.air_zi = np.zeros((1, 2, 2))
        air = min(1.0, max(0.0, float(air)))         # an equal-power balance: the level stays put as air moves
        self.wet = math.sqrt(1.0 - air)
        self.air = math.sqrt(air) * AIR_GAIN * math.sqrt(AIR_REF_HZ / max(1.0, hi - lo))
        self.buf = noise_buffer(sr)
        self.off = int(rng.integers(0, len(self.buf)))
        w = float(width) * _narrow(self.hz)
        self.pan = 0.5 * w

    def bright_to(self, at: int, value: float, samples: int) -> None:
        self.br.set(int(at) - self.start, min(1.0, max(0.0, float(value))), samples)

    def release(self, at: int, samples: int) -> None:
        """The noise fades over `samples`; the body then rings on for its tail."""
        t = max(0, int(at) - self.start)
        end = t + max(1, int(samples))
        if end + self.tail < self.length:
            self.rel = float(max(1, int(samples)))
            self.stop = end
            self.length = end + self.tail

    def _drive(self, t: np.ndarray) -> np.ndarray:
        """The noise's envelope (the input): the attack, and the release once released."""
        e = rise(t + 0.5, self.attack)
        stop = getattr(self, "stop", None)
        if stop is not None:
            e *= rise(stop - t - 0.5, self.rel)
        return e

    def render_stereo(self, out, t0, n, gain, tmp1, tmp2):
        t = IDX[:n] + float(t0)
        L = len(self.buf)
        p = (np.arange(t0, t0 + n, dtype=np.int64) + self.off) % L
        x = self.buf[p].astype(np.float64) * self._drive(t)[:, None]
        y = np.zeros((n, 2))
        for i in range(len(self.sos)):
            r, zf = signal.sosfilt(self.sos[i:i + 1], x, axis=0, zi=self.zi[i:i + 1])
            self.zi[i] = zf[0]
            y += r * (self.g[i] * self.wet)
        if self.air > 0:
            a, self.air_zi = signal.sosfilt(self.air_sos, x, axis=0, zi=self.air_zi)
            y += a * self.air
        # brightness (the weather) leans the balance a little towards the upper partials' air
        lv = self.lv.values(t) if not self.lv.flat else self.lv.segs[0][1]
        stop = getattr(self, "stop", None)
        fade = np.clip((self.length - t - 0.5) / 256.0, 0.0, 1.0) if stop is not None else 1.0   # the very end: no click
        e = lv * fade * (self.amp * gain)
        out[:, 0] += y[:, 0] * e * self.gl * (1.0 - self.pan)
        out[:, 1] += y[:, 1] * e * self.gr * (1.0 + self.pan)


def mono(voice, n: int) -> np.ndarray:
    """A held source voice rendered offline as mono (paulstretch.py's wash from a pad's own voice)."""
    from .envelopes import MAX_BLOCK
    buf = np.zeros(n)
    blk = np.zeros((MAX_BLOCK, 2))
    for t0 in range(0, n, 2048):
        m = min(2048, n - t0)
        blk[:m] = 0.0
        voice.render_stereo(blk[:m], t0, m, 1.0, None, None)
        buf[t0:t0 + m] = blk[:m].mean(axis=1)
    return buf
