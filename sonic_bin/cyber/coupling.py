"""Phase 7: the TouchDesigner loop. The image nudges what the sound wants.

TouchDesigner analyses its own output picture and sends /td/brightness, /td/motion,
/td/edges, /td/colour and /td/custom/<name> (0-1) to port 7001. Coupling WIRES turn
those into shifts of the playing piece's SET POINTS (its TARGETS), never into raw
effector moves: the regulators, with their own rate limits and dampers, still do
all the acting. So the image changes what the organism pursues, not its hands.

    motion -> density, gain 0.6, smoothing 8s

means: more motion in the picture raises the density target. A wire's shift is
    coupling x gain x damp x 2 (value - 0.5) x SPAN          (SPAN = 0.2)
so a neutral picture (0.5) shifts nothing, and at full gain and coupling the
target moves at most +/-0.2. Wires come from the piece file (COUPLING = [...]) or,
for organisms, from config.toml [td] wires.

Damping is mandatory, on every wire:
  smoothing  at least MIN_SMOOTHING_S on top of the input smoothing
  delay      the control loop's own 200 ms, plus the smoothing lag
  limits     |gain| <= 1, total shift per sensor <= MAX_SHIFT, changing <= MAX_RATE per s
  damper     if, within OSC_WINDOW_S, the wire's TD input AND its sound sensor both
             reverse direction OSC_REVERSALS times (sound and image chasing each
             other), the wire's gain is halved (logged, /sonicbin/damp). It recovers
             slowly (RECOVER_S) once the chase stops. The sound is smoothed with the
             wire's own smoothing first, like the picture, so the beat's own flicker
             (20-55 reversals a minute) is never mistaken for a chase.

Relative: every TD channel is read against its own recent past (the last CALIB_S).
    value = 0.5 + (raw - recent mean) / recent spread        (spread = p90 - p10)
so ANY picture works without hand-set ranges: 0.5 is "as usual for this picture", 1 is
"far more than usual". A still picture reads neutral; a picture that changes and stays
changed acts for about a minute, then becomes the new usual. MIN_SPREAD keeps the
jitter of a still picture from being blown up into a full swing.

Dropout: TD is "linked" while /td/... keeps arriving. After LINK_TIMEOUT_S of quiet
it is "lost" and every TD value fades to neutral (0.5) over ~3 s, so the targets
return home. With coupling 0 (or the loop off, or nothing from TD) no command is
ever sent, so the piece behaves exactly as without Phase 7.
"""
from __future__ import annotations

import logging
import math
import re
import time
from collections import deque
from dataclasses import dataclass, field

log = logging.getLogger("sonic-bin")

SPAN = 0.2              # target shift at full gain, full coupling, full image swing
MAX_SHIFT = 0.25        # total shift per sensor
MAX_RATE = 0.1          # target units per second
MIN_SMOOTHING_S = 0.5
INPUT_TAU_S = 0.2       # smoothing of the raw OSC values (jitter, dropped packets)
LINK_TIMEOUT_S = 1.0
FADE_TAU_S = 1.0        # lost: ~95 % back to neutral after 3 s
OSC_WINDOW_S = 60.0
OSC_REVERSALS = 6       # 3 full swings in 60 s, on both sides of the wire
TD_HYST, SOUND_HYST = 0.1, 0.05
RECOVER_S = 120.0
MIN_DAMP = 0.1
SEND_EVERY_S = 0.2
CALIB_S = 120.0         # relative reading: the window a channel is compared against
CALIB_EVERY_S = 0.5     # one raw sample per channel this often
MIN_SPREAD = 0.05       # raw units (0-1): a picture must change about this much for a full swing

DEFAULT_WIRES = [
    "motion -> density, gain 0.6, smoothing 8s",
    "edges -> roughness, gain 0.5, smoothing 8s",
    "edges -> novelty, gain 0.4, smoothing 8s",
]

_WIRE = re.compile(r"^\s*([\w/]+)\s*->\s*(\w+)\s*(?:,\s*gain\s*([-+\d.]+))?\s*(?:,\s*smoothing\s*([\d.]+)\s*s?)?\s*$")


class Reversals:
    """Counts direction reversals of a signal (with hysteresis) over a time window."""

    def __init__(self, hyst: float):
        self.hyst = hyst
        self.lo = self.hi = None
        self.dir = 0
        self.times: deque = deque()

    def update(self, v: float, t: float) -> int:
        if self.lo is None:
            self.lo = self.hi = v
        if self.dir >= 0:
            self.hi = max(self.hi, v)
            if self.hi - v > self.hyst:            # turned down
                if self.dir > 0:
                    self.times.append(t)
                self.dir, self.lo = -1, v
        if self.dir <= 0:
            self.lo = min(self.lo, v)
            if v - self.lo > self.hyst:            # turned up
                if self.dir < 0:
                    self.times.append(t)
                self.dir, self.hi = 1, v
        while self.times and t - self.times[0] > OSC_WINDOW_S:
            self.times.popleft()
        return len(self.times)

    def clear(self):
        self.times.clear()


@dataclass
class Wire:
    source: str          # TD channel: motion, brightness, edges, colour, custom/<name>
    sensor: str          # the sound sensor whose target it shifts
    gain: float = 0.5
    smoothing: float = 8.0
    damp: float = 1.0
    value: float = 0.5   # smoothed TD input
    sound: float | None = None  # its sound sensor, smoothed the same way (for the damper)
    td_rev: Reversals = field(default_factory=lambda: Reversals(TD_HYST))
    sound_rev: Reversals = field(default_factory=lambda: Reversals(SOUND_HYST))
    damped: int = 0

    @property
    def name(self) -> str:
        return f"{self.source}->{self.sensor}"

    @classmethod
    def parse(cls, text: str) -> "Wire":
        m = _WIRE.match(text)
        if not m:
            raise ValueError(f"cannot read coupling wire {text!r} (expected 'motion -> density, gain 0.6, smoothing 8s')")
        gain = max(-1.0, min(1.0, float(m.group(3)) if m.group(3) else 0.5))
        smooth = max(MIN_SMOOTHING_S, float(m.group(4)) if m.group(4) else 8.0)
        return cls(m.group(1), m.group(2), gain, smooth)


def parse_wires(lines) -> list[Wire]:
    out = []
    for line in lines or []:
        try:
            out.append(Wire.parse(str(line)))
        except ValueError as ex:
            log.warning("coupling: %s (wire ignored)", ex)
    return out


class Coupling:
    """Main-process side of the loop: TD values in, target shifts out (as engine commands)."""

    def __init__(self, td_bus, wires: list[Wire], coupling: float = 0.5, on: bool = True, notify=None):
        self.td_bus = td_bus                 # raw /td/... readings (OscIn writes them; t = wall clock)
        self.wires = wires
        self.coupling = min(1.0, max(0.0, float(coupling)))
        self.on = bool(on)
        self.notify = notify                 # callable(address, args) for OSC out
        self.values: dict = {}               # smoothed TD channels, relative (0.5 = as usual)
        self.recent: dict = {}               # channel -> deque of raw samples (CALIB_S)
        self.norm: dict = {}                 # channel -> (mean, spread) of its recent raw values
        self._last_calib = -1e9
        self.linked = False
        self.last_rx = -1e9
        self.shift: dict = {}                # sensor -> current (rate-limited) shift
        self.sent: dict = {}                 # what the playing controller has
        self._sent_to = None
        self._last_send = -1e9
        self._t = None
        self.log: deque = deque(maxlen=200)
        self.events: deque = deque(maxlen=20)  # (wall time, text): the window's loop event list
        self.sound: dict = {}                # the playing piece's master sensors, last update

    # --- controls -------------------------------------------------------------------
    def toggle(self):
        self.on = not self.on
        self._say(f"TD loop {'on' if self.on else 'off'}")
        self._announce()

    def nudge(self, d: float):
        self.coupling = round(min(1.0, max(0.0, self.coupling + d)), 2)
        self._say(f"coupling {self.coupling:.2f}")
        self._announce()

    def set_wires(self, wires: list[Wire]):
        old = {w.name: w for w in self.wires}
        for w in wires:                      # keep damping state across a piece change
            if w.name in old:
                w.damp, w.value, w.damped = old[w.name].damp, old[w.name].value, old[w.name].damped
        self.wires = wires

    @property
    def effective(self) -> float:
        return self.coupling if self.on else 0.0

    # --- the loop ---------------------------------------------------------------------
    def update(self, now: float, sound: dict | None) -> dict | None:
        """now: wall clock (s). sound: the playing piece's master sensors (or None).
        Returns {sensor: shift} when the controller should be told, else None."""
        dt = 0.0 if self._t is None else max(0.0, min(0.5, now - self._t))
        self._t = now
        if sound is not None:
            self.sound = sound
        # 1. TD inputs: smoothed, faded to neutral when TD goes quiet
        newest = max((r.t for r in self.td_bus.readings.values()), default=-1e9)
        self.last_rx = max(self.last_rx, newest)
        linked = now - self.last_rx < LINK_TIMEOUT_S
        if linked != self.linked:
            self.linked = linked
            self._say("TD linked" if linked else "TD lost: its values fade to neutral")
            if self.notify:
                self.notify("/sonicbin/td_link", [int(linked)])
        a_in = 1 - math.exp(-dt / INPUT_TAU_S)
        a_fade = 1 - math.exp(-dt / FADE_TAU_S)
        calib = linked and now - self._last_calib >= CALIB_EVERY_S
        if calib:
            self._last_calib = now
        for key, r in self.td_bus.readings.items():
            ch = key[3:] if key.startswith("td/") else key
            if calib:
                self._calibrate(ch, r.value)
            v = self.values.get(ch, 0.5)
            self.values[ch] = v + (a_in * (self._relative(ch, r.value) - v) if linked else a_fade * (0.5 - v))
        # 2. wires: smoothing, damper, shift
        want: dict = {}
        k = self.effective
        for w in self.wires:
            x = self.values.get(w.source, 0.5)
            a = 1 - math.exp(-dt / w.smoothing)
            w.value += a * (x - w.value)
            if w.damp < 1.0:
                w.damp = min(1.0, w.damp + dt / RECOVER_S)
            active = k * abs(w.gain) * w.damp > 0 and linked
            if active and sound is not None and w.sensor in sound:
                s = float(sound[w.sensor])
                w.sound = s if w.sound is None else w.sound + a * (s - w.sound)
                n_td = w.td_rev.update(w.value, now)
                n_snd = w.sound_rev.update(w.sound, now)
                if n_td >= OSC_REVERSALS and n_snd >= OSC_REVERSALS:
                    w.damp = max(MIN_DAMP, w.damp * 0.5)
                    w.damped += 1
                    w.td_rev.clear()
                    w.sound_rev.clear()
                    self._say(f"damped {w.name} to {w.damp:.2f}: sound and image were chasing each other "
                              f"({n_td} image / {n_snd} sound reversals in {OSC_WINDOW_S:g} s)")
                    if self.notify:
                        self.notify("/sonicbin/damp", [w.name])
            want[w.sensor] = want.get(w.sensor, 0.0) + k * w.gain * w.damp * 2 * (w.value - 0.5) * SPAN
        # 3. limits: total per sensor, then rate
        for s in set(want) | set(self.shift):
            target = max(-MAX_SHIFT, min(MAX_SHIFT, want.get(s, 0.0)))
            cur = self.shift.get(s, 0.0)
            cur += max(-MAX_RATE * dt, min(MAX_RATE * dt, target - cur))
            if abs(target) < 1e-3 and abs(cur) < 1e-3:
                cur = 0.0                           # neutral or off: land exactly on the piece's own targets
            self.shift[s] = cur
        # 4. tell the controller (only on real change, at most 5 per second)
        if now - self._last_send < SEND_EVERY_S:
            return None
        changed = any(abs(self.shift.get(s, 0.0) - self.sent.get(s, 0.0)) > 2e-3 for s in set(self.shift) | set(self.sent))
        settle = any(self.shift.get(s, 0.0) == 0.0 and self.sent.get(s, 0.0) != 0.0 for s in self.sent)
        if not (changed or settle):
            return None
        self.sent = {s: round(v, 4) for s, v in self.shift.items() if v != 0.0}
        self._last_send = now
        return dict(self.sent)

    def _calibrate(self, ch: str, raw: float):
        h = self.recent.get(ch)
        if h is None:
            h = self.recent[ch] = deque(maxlen=int(CALIB_S / CALIB_EVERY_S))
        h.append(raw)
        xs = sorted(h)
        n = len(xs)
        spread = xs[int(0.9 * (n - 1))] - xs[int(0.1 * (n - 1))]
        self.norm[ch] = (sum(xs) / n, max(MIN_SPREAD, spread))

    def _relative(self, ch: str, raw: float) -> float:
        mean, spread = self.norm.get(ch, (raw, MIN_SPREAD))
        return min(1.0, max(0.0, 0.5 + (raw - mean) / spread))

    def controller_changed(self):
        """A new piece / organism started: it begins on its own targets, so resend the shift."""
        self.sent = {}
        self._last_send = -1e9

    # --- reporting -----------------------------------------------------------------
    def _say(self, text: str):
        self.log.append(text)
        self.events.append((self._t if self._t is not None else time.time(), text))
        log.info("td: %s", text)

    def _announce(self):
        if self.notify:
            self.notify("/sonicbin/coupling", [float(self.effective)])

    def label(self) -> str:
        link = "TD linked" if self.linked else "TD lost"
        loop = f"loop {self.coupling:.2f}" if self.on else "loop off"
        return f"{link}  {loop}"

    def state(self) -> dict:
        return {"linked": self.linked, "on": self.on, "coupling": self.coupling,
                "values": {k: round(v, 3) for k, v in self.values.items()},
                "shift": {k: round(v, 4) for k, v in self.shift.items()},
                "wires": [{"wire": w.name, "gain": w.gain, "smoothing": w.smoothing, "damp": round(w.damp, 3),
                           "damped": w.damped} for w in self.wires],
                "rows": self.rows()}

    def rows(self) -> list:
        """One row per wire for the window: the picture's relative value (0.5 = as usual),
        the target shift it causes, the sound sensor now, and the wire's strength (damp)."""
        out = []
        for w in self.wires:
            snd = self.sound.get(w.sensor)
            out.append({"wire": f"{w.source} \u2192 {w.sensor}", "pic": round(w.value, 3),
                        "shift": round(self.shift.get(w.sensor, 0.0), 3),
                        "sound": None if snd is None else round(float(snd), 3), "damp": round(w.damp, 3)})
        return out
