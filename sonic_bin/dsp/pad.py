"""Soft voices for slow styles (ambient, 5 Dec): a detuned pad and a glassy bell.

Both are additive and position-based like Chip (a pure function of local time, so identical at
any block size, and nothing aliases: partials above CEILING_HZ are left out).

  Pad   a few copies of a saw, triangle or sine, each a few cents apart (the slow beating that
        makes a pad wide and alive), with a slow raised-cosine attack and release. `bright`
        0..1 sets how many harmonics and how steeply they fall (0: nearly a sine; 1: a soft saw),
        so a style can sweep its brightness slowly from note to note.
  Bell  inharmonic partials (the ratios of a struck bar, softened), each dying away on its own
        time, the high ones first: a glassy, FM-bell-like ping with a long tail.
"""
from __future__ import annotations

import math

import numpy as np

from .chip import CEILING_HZ
from .automation import HOLD, Held, Line
from .envelopes import IDX

PAD_WAVES = ("saw", "triangle", "sine")
BELL_RATIOS = (1.0, 2.0, 2.76, 4.07, 5.4)        # a struck bar's modes, the second made harmonic
BELL_AMPS = (1.0, 0.3, 0.45, 0.18, 0.1)
MAX_PAD_PARTIALS = 12


def _rise(t, n):
    """0 -> 1 over n samples, raised cosine (no corner to click)."""
    x = np.clip(t / max(1.0, n), 0.0, 1.0)
    return 0.5 - 0.5 * np.cos(math.pi * x)


class Pad:
    kind = "pad"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp",
                 "attack", "release", "mult", "pamp", "phase", "f1")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, hz, sr, amp, wave="saw",
                 attack=0, release=0, detune_cents=7.0, copies=3, bright=0.5, rng=None):
        self.start, self.length, self.layer = start, int(length), layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp = float(amp)
        self.f1 = hz / sr
        self.attack = float(min(attack, self.length // 2))
        self.release = float(min(release, self.length - self.attack))
        bright = min(1.0, max(0.0, float(bright)))
        count = 1 if wave == "sine" else max(1, round(1 + bright * (MAX_PAD_PARTIALS - 1)))
        n = np.arange(1, count + 1, dtype=np.float64)
        if wave == "triangle":
            n = np.arange(1, 2 * count, 2, dtype=np.float64)
        tilt = 1.0 + 1.5 * (1.0 - bright)                   # dark: harmonics fall faster than a saw's
        a = n ** -tilt * (np.where(((n - 1) // 2) % 2 == 0, 1.0, -1.0) if wave == "triangle" else 1.0)
        copies = 1 if wave == "sine" else max(1, int(copies))
        cents = np.linspace(-detune_cents, detune_cents, copies) if copies > 1 else np.zeros(1)
        mult = np.concatenate([n * 2 ** (c / 1200.0) for c in cents])
        amp_all = np.tile(a, copies) / copies
        keep = mult * hz < CEILING_HZ
        self.mult, self.pamp = mult[keep], amp_all[keep]
        self.pamp = self.pamp / max(1e-9, float(np.abs(self.pamp).sum())) * min(1.0, float(np.abs(a).sum()))
        rng = rng or np.random.default_rng(0)
        self.phase = rng.uniform(0, 2 * math.pi, len(self.mult))   # copies start apart: no flam at the onset

    def render(self, out, t0, n, tmp):
        t = tmp[:n]
        np.add(IDX[:n], float(t0), out=t)
        ph = np.multiply.outer(self.mult * (2 * math.pi * self.f1), t)
        ph += self.phase[:, None]
        np.sin(ph, out=ph)
        o = out[:n]
        np.dot(self.pamp, ph, out=o)
        env = _rise(t + 0.5, self.attack) * _rise(self.length - t - 0.5, self.release)
        o *= env
        o *= self.amp


class Bell:
    kind = "bell"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp", "f1", "mult", "pamp",
                 "decay", "edge", "attack", "phase")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, hz, sr, amp, decay=0, rng=None, attack=0,
                 top_hz=None):
        """attack: samples to reach full level (0: struck, ~0.5 ms); top_hz: partials above it left out
        (None: up to the ceiling). Both soften the strike (the ambient world, 5 Dec)."""
        self.start, self.length, self.layer = start, int(length), layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp = float(amp)
        self.f1 = hz / sr
        r, a = np.asarray(BELL_RATIOS), np.asarray(BELL_AMPS)
        keep = r * hz < min(CEILING_HZ, top_hz or CEILING_HZ)
        keep[0] = True
        self.mult, self.pamp = r[keep], a[keep] / a[keep].sum()
        d = float(decay or self.length / 4)
        self.decay = d / self.mult ** 0.7                    # the high partials die first
        self.edge = 24.0
        self.attack = float(max(self.edge, attack))
        rng = rng or np.random.default_rng(0)
        self.phase = rng.uniform(0, 2 * math.pi, len(self.mult))

    def render(self, out, t0, n, tmp):
        t = tmp[:n]
        np.add(IDX[:n], float(t0), out=t)
        ph = np.multiply.outer(self.mult * (2 * math.pi * self.f1), t)
        ph += self.phase[:, None]
        np.sin(ph, out=ph)
        ph *= np.exp(-np.multiply.outer(1.0 / self.decay, t))   # each partial on its own time
        o = out[:n]
        np.dot(self.pamp, ph, out=o)
        attack = getattr(self, "attack", 0.0)               # Pluck shares this render and has none
        if attack > self.edge:                               # a soft strike: a raised-cosine rise
            up = np.clip((t + 0.5) / attack, 0.0, 1.0)
            env = (0.5 - 0.5 * np.cos(math.pi * up)) * np.clip((self.length - t - 0.5) / self.edge, 0.0, 1.0)
        else:
            env = np.minimum((t + 0.5) / self.edge, (self.length - t - 0.5) / self.edge)
            np.clip(env, 0.0, 1.0, out=env)
        o *= env
        o *= self.amp


class Pluck:
    """A soft plucked string for sparse accents: harmonic partials, the high ones dying first."""
    kind = "pluck"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp", "f1", "mult", "pamp",
                 "decay", "edge", "phase")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, hz, sr, amp, decay=0, rng=None):
        self.start, self.length, self.layer = start, int(length), layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp = float(amp)
        self.f1 = hz / sr
        n = np.arange(1.0, 9.0)
        keep = n * hz < CEILING_HZ
        self.mult = n[keep]
        a = self.mult ** -1.6
        self.pamp = a / a.sum()
        d = float(decay or self.length / 5)
        self.decay = d / self.mult ** 0.9
        self.edge = float(int(0.004 * sr))
        rng = rng or np.random.default_rng(0)
        self.phase = rng.uniform(0, 2 * math.pi, len(self.mult))

    render = Bell.render


LOW_MONO_HZ, WIDE_HZ = 120.0, 400.0     # a wash tone's spread: none at 120 Hz, all of `width` from 400 Hz up
                                        # (the low end stays mono: Ears s4, 5 Dec)


MAX_OFFSET_HZ = 0.6   # the outermost copies' offset: they beat against each other at most 1.2 times a second


class Wash(Held):
    """The evolving pad (5 Dec, ambient): one held chord tone, wide and slowly alive.

    Copies of a saw, triangle or sine a few cents apart, spread across the stereo field, each
    drifting slowly left and right; a soft low-pass whose cutoff breathes on a slow LFO (lfo_s,
    lfo_depth in octaves) and follows the brightness line (the weather); a raised-cosine attack;
    held until release() (a chord change: the old tones fall while the new ones rise, 4-12 s).
    Everything is a function of local time, so it is the same at any block size."""
    kind = "wash"
    stereo = True

    def __init__(self, start, layer, gl, gr, hz, sr, amp, wave="saw", attack=0, detune_cents=7.0, copies=3,
                 bright=0.5, lfo_s=40.0, lfo_depth=0.5, width=0.7, rng=None, level=1.0):
        self.start, self.length, self.layer = start, HOLD, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, 0, 0
        self.amp, self.hz, self.f1 = float(amp), float(hz), hz / sr
        self.attack, self.rel = float(max(1, attack)), 1.0
        self.lv, self.br = Line(level), Line(min(1.0, max(0.0, float(bright))))
        count = 1 if wave == "sine" else 10
        n = np.arange(1, count + 1, dtype=np.float64)
        if wave == "triangle":
            n = np.arange(1, 2 * count, 2, dtype=np.float64)
        a = 1.0 / n ** (2.0 if wave == "triangle" else 1.0)
        copies = max(1, int(copies))
        cents = np.linspace(-detune_cents, detune_cents, copies) if copies > 1 else np.zeros(1)
        # each copy is offset by the same number of Hz on every partial, the cents' offset at the tone itself
        # capped at MAX_OFFSET_HZ: every tone and harmonic beats at the same slow rate (goal loop iter07, Ben's
        # pick on 5 Dec; in cents, a 988 Hz tone's copies pulsed 8 times a second and its harmonics faster: a flutter)
        off = np.clip(hz * (2 ** (cents / 1200.0) - 1.0), -MAX_OFFSET_HZ, MAX_OFFSET_HZ) / hz
        mult = np.concatenate([n + o for o in off])
        keep = mult * hz < CEILING_HZ
        self.mult = mult[keep]
        self.copy = np.repeat(np.arange(copies), len(n))[keep]
        pa = np.tile(a, copies)[keep] / copies
        self.pamp = pa / max(1e-9, float(np.abs(pa).sum())) * min(1.0, float(a.sum()))
        rng = rng or np.random.default_rng(0)
        self.phase = rng.uniform(0, 2 * math.pi, len(self.mult))
        narrow = min(1.0, max(0.0, (hz - LOW_MONO_HZ) / (WIDE_HZ - LOW_MONO_HZ)))   # low tones stay near the centre
        width = float(width) * narrow
        self.pan0 = np.linspace(-width, width, copies) if copies > 1 else np.zeros(1)
        self.pw = 2 * math.pi / (sr * rng.uniform(25.0, 60.0, copies))      # each copy's own slow drift
        self.pph = rng.uniform(0, 2 * math.pi, copies)
        self.swing = 0.3 * float(width)
        self.lw = 2 * math.pi / max(1.0, lfo_s * sr)
        self.lph = float(rng.uniform(0, 2 * math.pi))
        self.ldep = float(lfo_depth)

    def bright_to(self, at: int, value: float, samples: int) -> None:
        self.br.set(int(at) - self.start, min(1.0, max(0.0, float(value))), samples)

    def render_stereo(self, out, t0, n, gain, tmp1, tmp2):
        t = IDX[:n] + float(t0)
        ph = np.multiply.outer(self.mult * (2 * math.pi * self.f1), t)
        ph += self.phase[:, None]
        np.sin(ph, out=ph)
        # the low-pass: cutoff = hz x (1.5 + 14 bright) x 2^(depth x lfo), gain (1 + (f/fc)^4)^-1/2 a partial
        fc = self.hz * (1.5 + 14.0 * self.br.values(t)) * 2.0 ** (self.ldep * np.sin(self.lw * t + self.lph))
        x = np.multiply.outer(self.mult * self.hz, 1.0 / fc)
        x *= x
        x *= x
        x += 1.0
        np.sqrt(x, out=x)
        ph /= x
        ph *= self.pamp[:, None]
        pan = np.clip(self.pan0[:, None] + self.swing * np.sin(np.multiply.outer(self.pw, t) + self.pph[:, None]),
                      -1.0, 1.0)
        a = (pan + 1.0) * (math.pi / 4)
        e = self.env(t) * (self.amp * gain)
        for c in range(len(self.pan0)):
            rows = self.copy == c
            if not rows.any():
                continue
            s = ph[rows].sum(axis=0) * e
            out[:, 0] += s * np.cos(a[c]) * self.gl * math.sqrt(2)
            out[:, 1] += s * np.sin(a[c]) * self.gr * math.sqrt(2)
