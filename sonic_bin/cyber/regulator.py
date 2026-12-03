"""Regulators, ultrastability, disturbances and the control loop (Phase 6).

Timing (deterministic): the loop runs on the AUDIO clock. Tick k reads the sound
up to engine sample T_k (every TICK samples = 25 per second), and its result
(new effector values, disturbances) takes effect at A_k = T_k + DELAY (200 ms). Live, ticks
are computed in a thread well before A_k; offline they run inline. Either way the
same ticks see the same sound and act at the same samples, so a piece + seed
gives the same event stream. A live tick that is ever late is counted and logged.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .effectors import EffectorBank, EffectorSpec
from .sensors import DEFAULT_TAU, SENSORS, WINDOW, SensorBus, SensorSet

TICK = 1920          # samples per control tick (25 Hz at 48 kHz)
WORKS_AFTER_S = 3.0  # a new wiring "works" once its sensor has mostly stayed in band this long
DELAY = 9600         # samples between the sound a tick hears and when it acts (200 ms)
RING = 1 << 16


# --- spec (read from the piece file) ---------------------------------------------
@dataclass
class RegSpec:
    sensor: str
    effector: str
    direction: float = 1.0      # +1: raising the effector raises the sensor
    kp: float = 1.0
    ki: float = 0.05


@dataclass
class CyberSpec:
    targets: dict                       # sensor -> (target, tolerance)
    effectors: list                     # EffectorSpec
    regulators: list                    # RegSpec
    candidates: dict = field(default_factory=dict)   # sensor -> effectors a step change may rewire to
    ultrastable_after: float = 15.0     # s out of band before a step change
    disturbance_rate: float = 0.0       # per minute
    disturbances: tuple = ("burst", "register", "silence", "kick")
    tau: dict = field(default_factory=dict)
    layer_sensors: bool = True
    pin_limit: float = 30.0             # s at an effector limit before damping
    oscillation_crossings: int = 6      # band crossings within 20 s before damping
    memory: dict | None = None          # learned: "sensor|effector|+1" -> [successes, trials]; None = no learning
    target_drift: float = 0.0           # adaptive targets: how far set points may wander (+/-)
    target_drift_period: float = 60.0   # ... and how slowly (s)
    rupture: str = "none"               # audible gesture at each step change: none / cut / revoice / throw
    rupture_strength: float = 0.5
    settle_hz: float = 880.0            # the clean tone played when a rewiring brings its sensor back

    @classmethod
    def from_module(cls, m) -> "CyberSpec | None":
        if not hasattr(m, "TARGETS"):
            return None
        effs = [EffectorSpec.make(n, *v) for n, v in getattr(m, "EFFECTORS", {}).items()]
        regs = []
        for r in getattr(m, "REGULATORS", []):
            regs.append(RegSpec(**r) if isinstance(r, dict) else RegSpec(*r))
        return cls(
            targets={k: (float(v[0]), float(v[1])) for k, v in m.TARGETS.items()},
            effectors=effs, regulators=regs,
            candidates=dict(getattr(m, "REWIRE_CANDIDATES", {})),
            ultrastable_after=float(getattr(m, "ULTRASTABLE_AFTER_S", 15.0)),
            disturbance_rate=float(getattr(m, "DISTURBANCES_PER_MINUTE", 0.0)),
            disturbances=tuple(getattr(m, "DISTURBANCE_KINDS", ("burst", "register", "silence", "kick"))),
            tau=dict(getattr(m, "SENSOR_SMOOTHING_S", {})),
            layer_sensors=bool(getattr(m, "LAYER_SENSORS", True)),
            pin_limit=float(getattr(m, "PIN_LIMIT_S", 30.0)),
            memory=dict(m.MEMORY) if hasattr(m, "MEMORY") else None,
            target_drift=float(getattr(m, "TARGET_DRIFT", 0.0)),
            target_drift_period=float(getattr(m, "TARGET_DRIFT_PERIOD_S", 60.0)),
            rupture=str(getattr(m, "RUPTURE", "none")),
            rupture_strength=float(getattr(m, "RUPTURE_STRENGTH", 0.5)),
            settle_hz=float(getattr(m, "SETTLE_HZ", 880.0)),
        )


# --- one regulator ---------------------------------------------------------------------
class Regulator:
    """Proportional + slow integral control with deadband, hysteresis and a held output.
    Its effect on the effector is rate-limited by the EffectorBank (audible gestures)."""

    def __init__(self, spec: RegSpec, target: float, tol: float, name: str):
        self.name = name
        self.sensor = spec.sensor
        self.effector = spec.effector
        self.direction = float(spec.direction)
        self.kp, self.ki = float(spec.kp), float(spec.ki)
        self.target, self.tol = target, tol
        self.integ = 0.0
        self.u = 0.0
        self.active = False
        self.out_of_band = 0.0
        self.in_band = 0.0                      # proof that a wiring works: builds inside the band, drains outside
        self.crossings: deque = deque()
        self.last_side = 0
        self.step_changes = 0
        self.damped = 0

    def tick(self, value: float, dt: float, t: float, frozen: bool) -> float:
        err = self.target - value
        side = 0 if abs(err) <= self.tol else (1 if err > 0 else -1)
        if side and self.last_side and side != self.last_side:
            self.crossings.append(t)
        if side:
            self.last_side = side
        while self.crossings and t - self.crossings[0] > 20.0:
            self.crossings.popleft()
        # failure time builds while out of band and drains twice as fast inside it, so a regulator
        # that fails most of the time is counted as failing even when the music keeps crossing the band
        self.out_of_band = self.out_of_band + dt if side else max(0.0, self.out_of_band - 2.0 * dt)
        self.in_band = max(0.0, self.in_band - dt) if side else self.in_band + dt
        if frozen:
            return self.u
        if not self.active and abs(err) > self.tol:
            self.active = True
        elif self.active and abs(err) < 0.5 * self.tol:
            self.active = False                     # hysteresis: let go only well inside the band
        if self.active:
            self.integ = max(-1.0, min(1.0, self.integ + self.ki * err * dt))
            self.u = max(-1.5, min(1.5, self.kp * err + self.integ))
        else:
            self.integ *= math.exp(-dt / 60.0)      # slow leak while settled (lets it drift)
        return self.u

    def damp(self, factor: float = 0.5):
        self.kp *= factor
        self.ki *= factor
        self.integ *= factor
        self.u *= factor
        self.damped += 1

    def state(self) -> dict:
        return {"sensor": self.sensor, "effector": self.effector, "direction": self.direction,
                "kp": round(self.kp, 4), "ki": round(self.ki, 4), "u": round(self.u, 4),
                "active": self.active, "out_of_band_s": round(self.out_of_band, 2),
                "step_changes": self.step_changes, "damped": self.damped}


@dataclass
class Result:
    k: int
    apply_at: int
    effectors: dict
    actions: list          # ("burst", ms, amp, pan) / ("silence", ms)
    disturb: dict          # current disturbance values (e.g. register offset)
    sensors: dict = field(default_factory=dict)   # what the controller heard this tick (for Context.sensor)


# --- the controller ---------------------------------------------------------------------
class Cyber:
    def __init__(self, spec: CyberSpec, sr: int, seed: int, layer_names: list[str], start: int,
                 events=None, tick: int = TICK, delay: int = DELAY, rings=None, gen: int = 0):
        self.spec, self.sr = spec, sr
        self._seed = int(seed)
        self.tick_n, self.delay = tick, delay
        self.dt = tick / sr
        self.start = int(start)
        self.events = events
        self.rng = np.random.default_rng([int(seed) & 0xFFFFFFFF, 0xC1BE])
        self.layer_names = list(layer_names)
        # rings written by the audio thread (master = post-bus mono; layers = pre-bus mono)
        # rings: local arrays offline; shared memory live (the control process reads them)
        self.gen = gen
        self.hdr = None
        self.remote = False                   # True in the control process: read the shared counter
        self.remote_state = None              # engine side, live: latest state sent back by the control process
        if rings is not None:
            self.master, layers_all, self.hdr = rings
            self.layers = layers_all[:max(1, len(layer_names))]
        else:
            self.master = np.zeros(RING, np.float32)
            self.layers = np.zeros((max(1, len(layer_names)), RING), np.float32)
        self.written = 0                      # samples written since start
        # sensing
        self.bus = SensorBus()
        tau = {**DEFAULT_TAU, **(spec.tau or {})}
        self.master_sensors = SensorSet(sr, self.dt, tau=dict(tau))
        self.layer_sensors = [SensorSet(sr, self.dt, tau=dict(tau)) for _ in layer_names] if spec.layer_sensors else []
        # acting
        self.bank = EffectorBank(spec.effectors)
        self.regs = []
        for i, rs in enumerate(spec.regulators):
            tgt, tol = spec.targets.get(rs.sensor, (0.5, 0.1))
            self.regs.append(Regulator(rs, tgt, tol, f"{rs.sensor}->{rs.effector}#{i}"))
        self.targets = dict(spec.targets)
        self.section_shift: dict = {}
        self.couple: dict = {}                 # Phase 7: target shifts from the TouchDesigner loop
        self.swell: dict = {}                  # Phase 8: the drifting set points (live, with depth on)
        self.drift: dict = {}
        self.memory = {k: list(v) for k, v in spec.memory.items()} if spec.memory is not None else None
        self.trials: dict = {}                 # regulator name -> (wiring key, start time)
        self.settling: dict = {}               # regulator name -> time of its last rewiring
        self.masked_until = 0.0                # own gestures are not sensed (see _mask)
        self.tension = 0.0
        self.disturb = {"register": 0.0}
        self._register_decay = 0.0
        self.k = 0                             # next tick to compute
        self.results: deque = deque()
        self.applied_k = -1
        self.late = 0
        self.late_marked = -1
        self.late_at: deque = deque(maxlen=200)    # engine samples where a live tick was late
        self._sent_fx: dict = {}
        self.cmds: deque = deque()             # (engine sample, op) from the engine (freeze / reset)
        self.log: deque = deque(maxlen=500)    # (t, text): step changes, damping, disturbances
        self.history: deque = deque(maxlen=60 * 25)   # tension over the last 60 s
        self.marks: deque = deque(maxlen=100)          # times of step changes (for the GUI)

    # --- audio thread ---------------------------------------------------------------
    def write(self, out: np.ndarray, layer_mix: np.ndarray | None, n: int) -> None:
        w = self.written % RING
        a = min(n, RING - w)
        m = out[:n].mean(axis=1)
        self.master[w:w + a] = m[:a]
        if n > a:
            self.master[:n - a] = m[a:]
        if layer_mix is not None and self.layer_sensors:
            L = min(self.layers.shape[0], layer_mix.shape[0])
            self.layers[:L, w:w + a] = layer_mix[:L, :a]
            if n > a:
                self.layers[:L, :n - a] = layer_mix[:L, a:n]
        self.written += n
        if self.hdr is not None:
            self.hdr[1] = self.written            # last: the reader sees complete samples

    def due(self) -> bool:
        w = int(self.hdr[1]) if (self.remote and self.hdr is not None) else self.written
        return w >= (self.k + 1) * self.tick_n

    def pop_ready(self, s: int):
        """Results whose time has come at engine sample s (audio thread). Counts ticks
        that should have acted by now but were not computed in time (live only)."""
        out = []
        while self.results and self.results[0].apply_at <= s:
            r = self.results.popleft()
            self.applied_k = max(self.applied_k, r.k)
            out.append(r)
        k_due = (s - self.start - self.delay) // self.tick_n - 1
        if k_due > self.applied_k and k_due > self.late_marked:
            self.late += k_due - max(self.applied_k, self.late_marked)
            self.late_marked = k_due
            self.late_at.append(s)
        return out

    # --- control (thread, or inline offline) ---------------------------------------------
    def _window(self, ring: np.ndarray, end: int) -> np.ndarray:
        idx = (np.arange(end - WINDOW, end)) % RING
        x = ring[idx]
        if end < WINDOW:
            x[: WINDOW - end] = 0
        return x

    def compute_next(self) -> Result:
        k = self.k
        end = (k + 1) * self.tick_n                       # samples since start
        T = self.start + end                              # engine sample the window ends at
        t = end / self.sr
        while self.cmds and self.cmds[0][0] <= T:
            _, op = self.cmds.popleft()
            if isinstance(op, tuple) and op[0] == "retarget":
                self.section_shift = dict(op[1])
                self._apply_targets(T)
                continue
            if isinstance(op, tuple) and op[0] in ("couple", "swell"):
                setattr(self, op[0], dict(op[1]))
                self._apply_targets(T)
                continue
            if op == "freeze":
                self.bank.freeze(not self.bank.frozen)
                self._note(t, "freeze " + ("on" if self.bank.frozen else "off"))
            elif op == "disturb":                 # forced, e.g. by a fitness pre-listen
                if self.spec.disturbances:
                    kind = self.spec.disturbances[int(self.rng.integers(len(self.spec.disturbances)))]
                    self._forced = self._disturb(kind, t)
                    self._note(t, "forced " + (self.log[-1][1] if self.log else kind))
            elif op == "reset":
                self.bank.start_reset(4.0)
                for r in self.regs:
                    r.integ = r.u = 0.0
                    r.out_of_band = 0.0
                    r.in_band = 0.0
                self._note(t, "reset: gliding to defaults over 4 s")
        # 1. sense
        mv = self.master_sensors.update(self._window(self.master, end), self.tick_n)
        hearing = t >= self.masked_until             # not while its own gesture sounds
        for name in SENSORS:
            if hearing:
                self.bus.write(name, mv[name], t)
        for i, ss in enumerate(self.layer_sensors):
            lv = ss.update(self._window(self.layers[i], end), self.tick_n)
            for name in SENSORS:
                if hearing:
                    self.bus.write(f"{self.layer_names[i]}.{name}", lv[name], t)
        # 2. regulate (contributions add up per effector)
        frozen = self.bank.frozen or self.bank.resetting
        contrib = {}
        for r in self.regs:
            v = self.bus.get(r.sensor)
            if v is None:
                continue
            u = r.tick(v, self.dt, t, frozen)
            if r.effector in self.bank.specs:
                contrib[r.effector] = contrib.get(r.effector, 0.0) + r.direction * u
        if not frozen:
            for name, c in contrib.items():
                s = self.bank.specs[name]
                self.bank.request(name, s.default + c * (s.hi - s.lo))
        # 3. learning, adaptive targets, ultrastability and runaway checks
        self._learn(t)
        self._settle(t)
        if self.spec.target_drift > 0 and not frozen:
            sd = self.spec.target_drift * math.sqrt(self.dt / max(1.0, self.spec.target_drift_period))
            changed = False
            for name in self.spec.targets:
                d = self.drift.get(name, 0.0) + float(self.rng.normal(0, sd))
                d = max(-self.spec.target_drift, min(self.spec.target_drift, d))
                if abs(d - self.drift.get(name, 0.0)) > 0:
                    self.drift[name] = d
                    changed = True
            if changed and self.k % 25 == 0:          # retarget once a second
                self._apply_targets(self.start + end)
        if not frozen:
            for r in self.regs:
                if r.out_of_band >= self.spec.ultrastable_after:
                    self._step_change(r, t)
                elif len(r.crossings) >= self.spec.oscillation_crossings:
                    r.damp(0.5)
                    r.crossings.clear()
                    self._note(t, f"damped {r.name}: it was oscillating around its target")
            for name, secs in self.bank.pinned_s.items():
                if secs >= self.spec.pin_limit:
                    for r in self.regs:
                        if r.effector == name:
                            r.damp(0.5)
                    self.bank.pinned_s[name] = 0.0
                    self._note(t, f"damped regulators of {name}: pinned at its limit for {self.spec.pin_limit:g} s")
        self.bank.step(self.dt)
        # 4. disturbances (seeded)
        actions = list(getattr(self, "_forced", []) or [])
        self._forced = []
        rate = self.spec.disturbance_rate / 60.0
        if rate > 0 and self.rng.random() < rate * self.dt and self.spec.disturbances:
            kind = self.spec.disturbances[int(self.rng.integers(len(self.spec.disturbances)))]
            actions += self._disturb(kind, t)
        self._register_decay = self.disturb["register"]
        self.disturb["register"] *= math.exp(-self.dt / 6.0)
        if abs(self.disturb["register"]) < 0.05:
            self.disturb["register"] = 0.0
        # 5. tension: how far the regulated sensors are outside their bands
        dists = []
        for sname, (tgt, tol) in self.targets.items():
            v = self.bus.get(sname)
            if v is not None:
                dists.append(min(1.0, max(0.0, (abs(v - tgt) - tol) / 0.25)))
        raw = float(np.mean(dists)) if dists else 0.0
        self.tension += (1 - math.exp(-self.dt / 1.0)) * (raw - self.tension)
        self.history.append((t, self.tension))
        res = Result(k, T + self.delay, dict(self.bank.value), actions, dict(self.disturb), self.bus.snapshot())
        self._emit(T, res)
        self.k += 1
        return res

    def _apply_targets(self, T: int):
        """targets = the piece's own + the current section's shift + slow adaptive drift
        + the TouchDesigner loop's shift + the drifting set points (clamped 0-1)."""
        for name, (tgt, tol) in self.spec.targets.items():
            v = (tgt + self.section_shift.get(name, 0.0) + self.drift.get(name, 0.0) + self.couple.get(name, 0.0)
                 + self.swell.get(name, 0.0))
            v = min(1.0, max(0.0, v))
            if abs(v - self.targets.get(name, (tgt, tol))[0]) > 1e-9:
                self.targets[name] = (v, tol)
                for r in self.regs:
                    if r.sensor == name:
                        r.target = v
                if self.events is not None:
                    self.events.emit((T, "target", name, round(v, 4)))

    @staticmethod
    def _key(sensor, effector, direction) -> str:
        return f"{sensor}|{effector}|{'+' if direction >= 0 else '-'}1"

    def _learn(self, t: float):
        """Did the last rewiring work? Its sensor mostly stayed in band for WORKS_AFTER_S
        (proof builds inside the band, drains outside) within the patience window = success."""
        if self.memory is None:
            return
        for r in self.regs:
            tr = self.trials.get(r.name)
            if tr is None:
                continue
            key, t0 = tr
            inside = r.in_band >= WORKS_AFTER_S
            if inside or t - t0 >= self.spec.ultrastable_after:
                s, n = self.memory.get(key, [0, 0])
                self.memory[key] = [s + (1 if inside else 0), n + 1]
                if n + 1 > 200:                       # keep it adaptive: old evidence fades
                    self.memory[key] = [self.memory[key][0] // 2, self.memory[key][1] // 2]
                del self.trials[r.name]

    def _choose_wiring(self, r: Regulator, cands: list):
        """Learned rewiring: prefer wirings that brought this sensor back before (Beta mean of
        successes), keep 20 % pure exploration so the memory can still be surprised."""
        options = [(e, d) for e in cands for d in (1.0, -1.0) if (e, d) != (r.effector, r.direction)]
        if not options:
            return r.effector, -r.direction
        if self.rng.random() < 0.2:
            return options[int(self.rng.integers(len(options)))]
        w = np.array([(self.memory.get(self._key(r.sensor, e, d), [0, 0])[0] + 1) /
                      (self.memory.get(self._key(r.sensor, e, d), [0, 0])[1] + 2) for e, d in options]) ** 2
        return options[int(self.rng.choice(len(options), p=w / w.sum()))]

    def _mask(self, t: float, ms: float):
        """Saccadic masking: an organism does not sense its own gestures (they would corrupt
        both its control and what it learns about its wirings). Sensors hold their values while
        the gesture sounds: control delay + the gesture + 1.5 s for the sensor windows to clear."""
        self.masked_until = max(self.masked_until, t + DELAY / self.sr + ms / 1000.0 + 1.5)

    def _rupture(self, t: float):
        """Make the moment of rewiring audible (genome gene)."""
        k, s = self.spec.rupture, self.spec.rupture_strength
        if k == "cut":
            self._forced = list(getattr(self, "_forced", []) or []) + [("silence", 150 + 900 * s)]
            self._mask(t, 150 + 900 * s)
        elif k == "revoice":
            self.disturb["register"] = float(self.rng.choice([-7.0, -5.0, 5.0, 7.0])) * (0.5 + s)
            self._mask(t, 500)
        elif k == "throw":
            self._forced = list(getattr(self, "_forced", []) or []) + [("burst", 80 + 300 * s, 0.12 + 0.2 * s,
                                                                         float(self.rng.choice([-1.0, 1.0])))]
            self._mask(t, 80 + 300 * s)
        if k != "none":
            self._note(t, f"rupture: {k} (strength {s:.2f})")

    def _step_change(self, r: Regulator, t: float):
        """Ashby's ultrastability: the regulator failed, so change its wiring."""
        cands = [e for e in self.spec.candidates.get(r.sensor, list(self.bank.specs)) if e in self.bank.specs]
        old = f"{r.effector} dir {r.direction:+g} kp {r.kp:.2f}"
        if self.memory is not None:
            cur = self.memory.get(self._key(r.sensor, r.effector, r.direction), [0, 0])
            if cur[1] >= 3 and (cur[0] + 1) / (cur[1] + 2) >= 0.6 and self.rng.random() < 0.5:
                f = float(self.rng.choice([0.5, 0.7, 1.4, 2.0]))         # this wiring works: tune it instead
                r.kp, r.ki = min(8.0, r.kp * f), min(2.0, r.ki * f)
                what = "re-weighted (memory: this wiring usually works)"
            else:
                r.effector, r.direction = self._choose_wiring(r, cands)
                m_ = self.memory.get(self._key(r.sensor, r.effector, r.direction), [0, 0])
                what = f"rewired from memory ({m_[0]}/{m_[1]} worked before)"
            self.trials[r.name] = (self._key(r.sensor, r.effector, r.direction), t)
            self._finish_step(r, t, old, what)
            self._rupture(t)
            return
        roll = self.rng.random()
        if roll < 0.4 and len(cands) > 1:
            r.effector = cands[int(self.rng.integers(len(cands)))] if len(cands) > 1 else r.effector
            r.direction = 1.0 if self.rng.random() < 0.5 else -1.0
            what = "rewired"
        elif roll < 0.7:
            f = float(self.rng.choice([0.5, 0.7, 1.4, 2.0]))
            r.kp = min(8.0, r.kp * f)
            r.ki = min(2.0, r.ki * f)
            what = "re-weighted"
        else:
            r.direction = -r.direction
            what = "reversed"
        self._finish_step(r, t, old, what)
        self._rupture(t)                       # audible with or without memory

    def _settle(self, t: float):
        """Recovery made audible: when a rewired regulator has proved itself (its sensor mostly
        stayed in band for WORKS_AFTER_S), a short clean tone: the organism found its footing.
        Patience running out stays silent."""
        for name, t0 in list(self.settling.items()):
            r = next((x for x in self.regs if x.name == name), None)
            if r is None or t - t0 > self.spec.ultrastable_after:
                del self.settling[name]
                continue
            if r.in_band >= WORKS_AFTER_S:
                s = self.spec.rupture_strength
                self._forced = list(getattr(self, "_forced", []) or []) + [
                    ("settle", 120 + 200 * s, 0.08 + 0.08 * s, self.spec.settle_hz)]
                self._mask(t, 120 + 200 * s)
                self._note(t, f"settled: {name} back in its band {t - t0:.1f} s after rewiring")
                if self.events is not None:
                    self.events.emit((self.start + int(t * self.sr), "settle", name))
                del self.settling[name]

    def _finish_step(self, r, t, old, what):
        self.settling[r.name] = t
        r.integ = r.u = 0.0
        r.out_of_band = 0.0
        r.in_band = 0.0
        r.active = False
        r.step_changes += 1
        self.marks.append(t)
        new = f"{r.effector} dir {r.direction:+g} kp {r.kp:.2f}"
        self._note(t, f"step change: {r.name} {what} ({old} -> {new})")
        if self.events is not None:
            self.events.emit((self.start + int(t * self.sr), "stepchange", r.name))

    def _disturb(self, kind: str, t: float) -> list:
        rng = self.rng
        if kind == "burst":
            ms = float(rng.uniform(20, 200))
            amp = float(rng.uniform(0.15, 0.35))
            pan = float(rng.choice([-1.0, 0.0, 1.0]))
            self._note(t, f"disturbance: noise burst {ms:.0f} ms")
            return [("burst", ms, amp, pan)]
        if kind == "register":
            jump = float(rng.choice([-12.0, -7.0, 7.0, 12.0]))
            self.disturb["register"] = jump
            self._note(t, f"disturbance: register jump {jump:+.0f} semitones")
            return []
        if kind == "silence":
            ms = float(rng.uniform(250, 1500))
            self._note(t, f"disturbance: forced silence {ms:.0f} ms")
            return [("silence", ms)]
        if kind == "kick" and self.bank.specs:
            names = sorted(self.bank.specs)
            n = names[int(rng.integers(len(names)))]
            s = self.bank.specs[n]
            self.bank.request(n, float(rng.uniform(s.lo, s.hi)))
            self._note(t, f"disturbance: kicked {n}")
        return []

    def _note(self, t: float, text: str):
        self.log.append((round(t, 2), text))

    def _emit(self, T: int, res: Result):
        ev = self.events
        if ev is None:
            return
        for name in SENSORS:
            v = self.bus.get(name)
            if v is not None:
                ev.emit((T, "sensor", name, round(v, 4)))
        if res.k % 5 == 0:                                    # per-layer sensors: 5 per second
            for i, lname in enumerate(self.layer_names):
                for name in SENSORS:
                    v = self.bus.get(f"{lname}.{name}")
                    if v is not None:
                        ev.emit((T, "sensor", f"{lname}.{name}", round(v, 4)))
        if True:                                              # effectors: only when they moved (and 1/2 s heartbeat)
            for name, v in res.effectors.items():
                s = self.bank.specs[name]
                last = self._sent_fx.get(name)
                if last is None or abs(v - last) > 1e-3 * (s.hi - s.lo) or res.k % 50 == 0:
                    self._sent_fx[name] = v
                    ev.emit((res.apply_at, "effector", name, round(float(v), 5)))
        ev.emit((T, "state", round(self.tension, 4)))

    def emit_targets(self, T: int):
        if self.events is not None:
            for name, (tgt, _) in self.targets.items():
                self.events.emit((T, "target", name, tgt))

    def gui_state(self) -> dict:
        """What the window shows: master sensors, targets, effectors (0-1), 60 s of tension, step changes."""
        hist = list(self.history)
        now_t = hist[-1][0] if hist else 0.0
        return {
            "sensors": {k: self.bus.get(k, 0.0) for k in SENSORS},
            "targets": {k: list(v) for k, v in self.targets.items()},
            "effectors": {k: self.bank.normalised(k) for k in self.bank.specs},
            "tension": [v for _, v in hist[::5]],
            "marks": [now_t - t for t in self.marks if now_t - t <= 60],
            "frozen": self.bank.frozen, "resetting": self.bank.resetting, "late": self.late,
            "last": self.log[-1][1] if self.log else "",
        }

    def state(self) -> dict:
        if self.remote_state is not None:      # engine side, live: the control process's view
            return self.remote_state["full"]
        return {"sensors": {k: round(v, 4) for k, v in self.bus.snapshot().items()},
                "targets": {k: list(v) for k, v in self.targets.items()},
                "effectors": {k: round(v, 5) for k, v in self.bank.value.items()},
                "effector_limits": {k: [s.lo, s.hi, s.rate] for k, s in self.bank.specs.items()},
                "regulators": [r.state() for r in self.regs], "tension": round(self.tension, 4),
                "frozen": self.bank.frozen, "resetting": self.bank.resetting, "late_ticks": self.late,
                "ticks": self.k, "step_changes": sum(r.step_changes for r in self.regs),
                "memory": self.memory, "couple": dict(self.couple), "swell": dict(self.swell), "drift": {k: round(v, 4) for k, v in self.drift.items()},
                "disturb": dict(self.disturb), "log": list(self.log)[-20:]}
