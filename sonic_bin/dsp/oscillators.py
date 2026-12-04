"""Oscillators.

Blip  — a gated tone with an exact length, position-based (pure function of
        local time, so it renders identically whatever the block size).
Tone  — a persistent, phase-continuous oscillator whose frequency, level and
        pan can change at exact sample positions without phase jumps.

Square and pulse waves can be band-limited (IDEAS 3, 4 December): each edge is smoothed with a
polyBLEP, so a high square stays clean instead of folding back as inharmonic hiss. A piece opts
in with BANDLIMIT = True (the four-node mode does); everyone else keeps the plain edges.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np

from .envelopes import IDX, gate, ramp_values

TWO_PI = 2.0 * math.pi


def pan_gains(pan: float) -> tuple[float, float]:
    """Constant-power pan; -1 and +1 are fully hard (the other side is exactly 0)."""
    p = min(1.0, max(-1.0, float(pan)))
    if p <= -1.0:
        return 1.0, 0.0
    if p >= 1.0:
        return 0.0, 1.0
    a = (p + 1.0) * math.pi / 4.0
    return math.cos(a), math.sin(a)


def _add_blep(out: np.ndarray, t: np.ndarray, dt: float, sign: float) -> None:
    """Smooth an edge of height 2 * sign at phase 0 of t (cycles, [0, 1)): the polyBLEP residual."""
    i = np.flatnonzero(t < dt)
    if i.size:
        x = t[i] / dt
        out[i] += sign * (x + x - x * x - 1.0)
    i = np.flatnonzero(t > 1.0 - dt)
    if i.size:
        x = (t[i] - 1.0) / dt
        out[i] += sign * (x * x + x + x + 1.0)


def _wave(phase_cycles: np.ndarray, wave: str, duty: float, out: np.ndarray, dt: float = 0.0) -> np.ndarray:
    """phase in cycles -> waveform, written into out. dt > 0 (cycles per sample): square and
    pulse are band-limited."""
    if wave == "sine":
        np.multiply(phase_cycles, TWO_PI, out=out)
        np.sin(out, out=out)
    elif wave in ("square", "pulse"):
        d = 0.5 if wave == "square" else duty
        t = np.mod(phase_cycles, 1.0) if dt > 0 else None
        np.mod(phase_cycles, 1.0, out=out)
        np.less(out, d, out=out)            # bool -> 0/1 written as float
        np.multiply(out, 2.0, out=out)
        out -= 1.0
        if dt > 0:
            dt = min(float(dt), 0.5)
            _add_blep(out, t, dt, 1.0)                      # the rise at 0 ...
            t -= d
            np.mod(t, 1.0, out=t)
            _add_blep(out, t, dt, -1.0)                     # ... and the fall at the duty
    else:
        raise ValueError(f"unknown wave {wave!r}")
    return out


class Blip:
    kind = "blip"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r",
                 "inc", "amp", "ramp", "wave", "duty", "_env", "bl")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, hz, sr, amp, ramp, wave="sine", duty=0.5,
                 bl=False):
        self.start, self.length, self.layer = start, length, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.inc = hz / sr
        self.amp, self.ramp, self.wave, self.duty = amp, ramp, wave, duty
        self._env = None
        self.bl = bl                  # band-limited edges

    def render(self, out: np.ndarray, t0: int, n: int, tmp: np.ndarray) -> None:
        o = out[:n]
        np.add(IDX[:n], t0, out=o)
        o *= self.inc
        _wave(o, self.wave, self.duty, o, self.inc if self.bl else 0.0)
        env = gate(tmp, t0, n, self.length, self.ramp)
        o *= env
        o *= self.amp


class Tone:
    """Persistent oscillator owned by (layer, voice). Changes are queued with
    absolute sample times and applied exactly there."""

    kind = "tone"

    def __init__(self, layer, sr: int, wave: str = "sine", duty: float = 0.5, bl: bool = False):
        self.layer = layer
        self.sr = sr
        self.wave, self.duty = wave, duty
        self.bl = bl                  # band-limited edges
        self.phase = 0.0          # cycles, [0, 1)
        self.phase_r = 0.0        # extra phase offset for the right channel, cycles
        self.hz = 0.0
        self.amp = 0.0
        self.target = 0.0
        self.step = 0.0           # amp change per sample while ramping
        self.gl, self.gr = pan_gains(0.0)
        self.exact = False        # position-based phase and ramps (self-regulating pieces: block-size exact)
        self.a_sample, self.a_phase = 0, 0.0      # exact mode: phase anchor
        self.r_sample, self.r_from = 0, 0.0       # exact mode: level-ramp anchor
        self.req_hz = 0.0         # last requested values (before the extreme-frequency rule)
        self.req_amp = 0.0
        self.changes: deque = deque()   # (sample, hz|None, amp|None, pan|None, ramp_samples, phase_r|None)

    def schedule(self, sample, hz=None, amp=None, pan=None, ramp=96, phase_r=None):
        # keep the queue sorted (pieces almost always append in time order)
        item = (int(sample), hz, amp, pan, max(0, int(ramp)), phase_r)
        if self.changes and self.changes[-1][0] > item[0]:
            lst = sorted([*self.changes, item], key=lambda c: c[0])
            self.changes = deque(lst)
        else:
            self.changes.append(item)

    @property
    def silent(self) -> bool:
        return self.amp == 0.0 and self.target == 0.0 and not self.changes

    def _phase_at(self, t: int) -> float:
        return (self.a_phase + (t - self.a_sample) * (self.hz / self.sr)) % 1.0

    def _amp_at(self, t: int) -> float:
        if self.step <= 0 or self.r_from == self.target:
            return self.target if self.step <= 0 else self.r_from
        v = self.r_from + math.copysign(self.step * (t - self.r_sample), self.target - self.r_from)
        return min(v, self.target) if self.target > self.r_from else max(v, self.target)

    def _apply(self, c):
        cs, hz, amp, pan, ramp, phase_r = c
        if self.exact:
            # re-anchor at the change sample, from the values the tone has exactly there
            if hz is not None:
                self.a_phase = self._phase_at(cs)
                self.a_sample = cs
            if amp is not None:
                self.amp = self._amp_at(cs)
        if hz is not None:
            self.hz = float(hz)
        if pan is not None:
            self.gl, self.gr = pan_gains(pan)
        if phase_r is not None:
            self.phase_r = float(phase_r)
        if amp is not None:
            self.target = float(amp)
            if ramp <= 0:
                self.amp = self.target
                self.step = 0.0
            else:
                self.step = abs(self.target - self.amp) / ramp
            self.r_sample, self.r_from = cs, self.amp

    def render(self, mix: np.ndarray, bstart: int, n: int, gain: float, s1: np.ndarray, s2: np.ndarray) -> None:
        pos = 0
        end = bstart + n
        while pos < n:
            while self.changes and self.changes[0][0] <= bstart + pos:
                self._apply(self.changes.popleft())
            seg_end = n
            if self.changes and self.changes[0][0] < end:
                seg_end = self.changes[0][0] - bstart
            m = seg_end - pos
            inc = self.hz / self.sr
            if self.amp == 0.0 and self.target == 0.0:
                # silent: phase is frozen, so output never depends on block size
                pos = seg_end
                continue
            ph = s1[:m]
            if self.exact:
                t0 = bstart + pos
                np.multiply(IDX[:m] + float(t0 - self.a_sample), inc, out=ph)
                ph += self.a_phase
                amps = s2[:m]
                if self.step <= 0 or self.r_from == self.target:
                    amps.fill(self.target if self.step <= 0 else self.r_from)
                else:
                    np.multiply(IDX[1:m + 1] + float(t0 - self.r_sample), math.copysign(self.step, self.target - self.r_from), out=amps)
                    amps += self.r_from
                    (np.minimum if self.target > self.r_from else np.maximum)(amps, self.target, out=amps)
            else:
                np.multiply(IDX[:m], inc, out=ph)
                ph += self.phase
                amps = ramp_values(self.amp, self.target, self.step, m, s2)
            dt = inc if self.bl else 0.0
            if self.phase_r == 0.0:
                _wave(ph, self.wave, self.duty, ph, dt)
                ph *= amps
                if gain != 1.0:
                    ph *= gain
                if self.gl:
                    mix[pos:seg_end, 0] += ph * self.gl
                if self.gr:
                    mix[pos:seg_end, 1] += ph * self.gr
            else:
                # right channel carries a phase offset (stereo precision)
                if self.gr:
                    tmp = (ph + self.phase_r)
                    _wave(tmp, self.wave, self.duty, tmp, dt)
                    mix[pos:seg_end, 1] += tmp * amps * (self.gr * gain)
                if self.gl:
                    _wave(ph, self.wave, self.duty, ph, dt)
                    mix[pos:seg_end, 0] += ph * amps * (self.gl * gain)
            self.amp = float(amps[-1])
            self.phase = (self.phase + inc * m) % 1.0
            pos = seg_end
