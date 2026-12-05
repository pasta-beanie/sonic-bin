"""The room and the echo around whatever is playing: one tempo-synced feedback delay and one
reverb (an 8-line feedback delay network, dsp/reverb.py), their returns added to the dry sound.
The master bus's lookahead limiter and hard -1 dBFS ceiling catch everything after that.

Each style can set its own room (sonic_bin/styles/base.py Space, applied with set_space); with
none set it is config.toml [depth]. Only the live session and offline renders asked for it with
depth=True use it; the breeder's pre-listens hear the organism dry.

(Until 5 December 2026 this module also played a bed, a pulse and a texture around evolve mode's
single organism. The four nodes never used them; they left with evolve mode. Git tag
before-retire-evolve has them.)
"""
from __future__ import annotations

import math

import numpy as np

from ..dsp.fx import FeedbackDelay
from ..dsp.reverb import FDNReverb

DEFAULTS = {
    "enabled": True,
    "events_db": 0.0,           # the dry sound, as it is
    "delay_send": {"events": 0.18},    # how much of the sound goes to the delay (0-1) ...
    "reverb_send": {"events": 0.22},   # ... and to the reverb. A piece that names its parts (DEPTH_PARTS:
                                       # layer -> part) sends each part its own amount ({"drone": 0.05, ...});
                                       # "events" is everything else
    "delay_beats": 0.75,        # delay time in beats of the playing piece (0.75 = a dotted eighth),
                                #   or (left, right) beats: an asymmetric echo
    "delay_pingpong": True,     # the echoes cross sides on each repeat
    "delay_to_reverb": 0.0,     # > 0: the echoes also go on into the reverb (echo then room, in series)
    "reverb_hpf_hz": 0.0,       # > 0: the reverb's and the echo's inputs are high-passed here (no mud in the
                                # tail; and the low end stays the dry, mono one: Ears s4, 5 Dec)
    "delay_feedback": 0.4,
    "reverb_seconds": 3.0,      # decay time (T60)
    "delay_db": 0.0,            # return levels
    "reverb_db": 0.0,
}


MONO_BELOW_HZ = 150.0       # with reverb_hpf_hz set: the wet return is mono below this


def signal_sosfilt(sos, x, zi):
    from scipy import signal
    return signal.sosfilt(sos, x, axis=0, zi=zi)


def db(x: float) -> float:
    return 10.0 ** (x / 20.0)


class Depth:
    """process() takes the playing piece's block and returns it with its echo and room; it is
    called from the audio thread, before the master bus."""

    def __init__(self, sr: int, max_block: int, cfg: dict | None = None, seed: int = 0, events=None):
        c = {**DEFAULTS, **(cfg or {})}
        self.cfg = c
        self.sr = sr
        self.out = np.zeros((max_block, 2))
        self.fade = 0.0                           # 0..1: follows play / stop over about a second
        self.sends = {k: {**DEFAULTS[k], **(c.get(k) or {})} for k in ("delay_send", "reverb_send")}
        self.delay = FeedbackDelay(sr, max_s=2.0, damping_hz=3500.0)
        self.delay.set(time=0.375, feedback=float(c["delay_feedback"]), mix=1.0)
        self.reverb = FDNReverb(sr, float(c["reverb_seconds"]))
        self.dsend, self.rsend = np.zeros((max_block, 2)), np.zeros((max_block, 2))
        self.dwet, self.rwet = np.zeros((max_block, 2)), np.zeros((max_block, 2))
        self._base = (dict(c), {k: dict(v) for k, v in self.sends.items()})
        self._space_over = {}                     # a style's space (set_space): none
        self.hpf = None                           # the reverb input's high-pass (reverb_hpf_hz), and its state
        self.dhpf = None                          # ... and the echo input's
        self.mono_lo = None                       # with them: the wet return folded to mono below MONO_BELOW_HZ
        self._hpf_set(float(c.get("reverb_hpf_hz", 0.0)))

    def _hpf_set(self, hz: float) -> None:
        from scipy import signal
        if hz <= 0:
            self.hpf = self.dhpf = None
        elif self.hpf is None or self.hpf[0] != hz:
            sos = signal.butter(2, hz, btype="high", fs=self.sr, output="sos")
            zi = self.hpf[2] if self.hpf is not None else np.zeros((sos.shape[0], 2, 2))
            dzi = self.dhpf[2] if self.dhpf is not None else np.zeros((sos.shape[0], 2, 2))
            self.hpf, self.dhpf = (hz, sos, zi), (hz, sos, dzi)
        if hz > 0 and self.mono_lo is None:
            hp = signal.butter(2, MONO_BELOW_HZ, btype="high", fs=self.sr, output="sos")
            sos = np.vstack([hp, hp])               # Linkwitz-Riley: never above unity, unlike x - lowpass(x)
            self.mono_lo = (sos, np.zeros((sos.shape[0], 2, 1)))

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
        self.delay.pingpong = bool(self.cfg["delay_pingpong"])
        self.reverb.set(float(self.cfg["reverb_seconds"]))
        self._hpf_set(float(self.cfg.get("reverb_hpf_hz", 0.0)))

    def on_step(self, s: int, step_in_bar: int, transport) -> None:
        """The delay follows the piece's tempo, bar by bar (audio thread, from the engine's grid)."""
        if step_in_bar == 0:
            bar_s = transport.bar_len / self.sr
            b = self.cfg["delay_beats"]
            if isinstance(b, (tuple, list)):
                self.delay.set(time=tuple(float(x) * bar_s / transport.beats_per_bar for x in b[:2]))
            else:
                self.delay.set(time=float(b) * bar_s / transport.beats_per_bar)

    def process(self, events: np.ndarray, bstart: int, n: int, playing: bool, cut, parts=None) -> np.ndarray:
        """events: (n, 2) the piece's block (already through its own effects and silence cuts).
        cut: the bus's cut gain for this block (n,) or None. parts: {part: (n, 2)} the piece's named
        parts (DEPTH_PARTS), each sent on its own; None: all of it as "events". Returns the whole mix (n, 2)."""
        sr = self.sr
        # play / stop: everything fades in or out over about a second
        target = 1.0 if playing else 0.0
        f0 = self.fade
        self.fade += (target - self.fade) * (1.0 - math.exp(-n / (0.4 * sr)))
        fade = np.linspace(f0, self.fade, n, endpoint=False)[:, None] if f0 != self.fade else self.fade
        out = self.out[:n]
        np.multiply(events, db(self.cfg["events_db"]), out=out)
        out += self._space(out, n, cut, parts)
        out *= fade
        return out

    def _space(self, dry: np.ndarray, n: int, cut, parts=None) -> np.ndarray:
        """Sends -> delay and reverb -> their wet returns (a hard cut silences the returns too)."""
        ds, rs = self.dsend[:n], self.rsend[:n]
        ds.fill(0.0)
        rs.fill(0.0)
        dsd, rsd = self.sends["delay_send"], self.sends["reverb_send"]
        a, r = dsd.get("events", 0.0), rsd.get("events", 0.0)
        if parts:                                  # each named part its own sends; "events" the rest
            rest = dry.copy()
            g = db(self.cfg["events_db"])
            for name, x in parts.items():
                xa = x * g if cut is None else x * (g * cut[:, None])
                rest -= xa
                pa, pr = dsd.get(name, a), rsd.get(name, r)
                if pa:
                    ds += pa * xa
                if pr:
                    rs += pr * xa
            dry = rest
        if a:
            ds += a * dry
        if r:
            rs += r * dry
        dw, rw = self.dwet[:n], self.rwet[:n]
        if self.dhpf is not None:
            hz, sos, zi = self.dhpf
            y, zi = signal_sosfilt(sos, ds, zi)
            self.dhpf = (hz, sos, zi)
            ds[:] = y
        dw[:] = ds
        self.delay.process(dw)                     # adds the echoes to its input in place
        dw -= ds                                   # ... so this leaves the echoes alone
        dtr = self.cfg.get("delay_to_reverb", 0.0)
        if dtr:
            rs += dtr * dw                         # echo, then the room (in series)
        if self.hpf is not None:
            hz, sos, zi = self.hpf
            y, zi = signal_sosfilt(sos, rs, zi)
            self.hpf = (hz, sos, zi)
            rs[:] = y
        self.reverb.process(rs, rw)
        dw *= db(self.cfg["delay_db"])
        dw += rw * db(self.cfg["reverb_db"])
        if self.mono_lo is not None and self.hpf is not None:   # the room's low end: mono, as the dry low end
            sos, zi = self.mono_lo
            side = 0.5 * (dw[:, 0] - dw[:, 1])     # the side only, high-passed: the mid is untouched
            hi, zi = signal_sosfilt(sos, side[:, None], zi)
            self.mono_lo = (sos, zi)
            d = hi[:, 0] - side
            dw[:, 0] += d
            dw[:, 1] -= d
        if cut is not None:
            dw *= cut[:, None]
        return dw
