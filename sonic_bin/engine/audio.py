"""The engine: block rendering driven by the audio sample clock, plus the
sounddevice stream that calls it.

Engine.render(n) is the single code path for both live playback and offline
rendering. Everything time-related is an integer engine sample; one call
renders samples [pos, pos + n).
"""
from __future__ import annotations

import time
import traceback

import math

import numpy as np

from .bus import Bus
from .clock import Transport
from .piece import PieceInstance
from .scheduler import CommandQueue, EventLog


class Engine:
    def __init__(self, sr: int = 48000, max_block: int = 4096, safety: dict | None = None,
                 event_log_max: int | None = 200_000):
        from ..config import filled
        self.sr = sr
        self.max_block = max_block
        self.safety = filled("safety", safety)
        self.bus = Bus(sr, max_block, self.safety)
        self.commands = CommandQueue()
        self.events = EventLog(event_log_max)
        self.pos = 0                    # engine sample at the start of the next block
        self.voices: list = []
        self.tones: dict = {}
        self.dying_tones: list = []
        self.piece: PieceInstance | None = None
        self.fallback: PieceInstance | None = None
        self.pending: PieceInstance | None = None
        self.pending_keep = False       # True: the pending piece continues the bar count (hot reload)
        self.dead = False               # current piece raised: stay silent until the next bar
        self.transport: Transport | None = None
        self.playing = False
        self.panicking = False
        self.pending_bpm: float | None = None
        self.section_jump = 0
        self.sec_idx = 0
        self.sec_start_bar = 0
        self.bits = ""
        self.cur_step = 0
        self.cur_bar = 0
        self.mutes: set = set()
        self.solo: set = set()
        self.piece_error: str | None = None
        self.pre_tap: list | None = None        # offline-only: copies of the pre-bus mix
        self.ears_tap = None                    # Ears: shared-memory ring writer (live only)
        # Phase 6 cybernetics (only for pieces that declare TARGETS)
        self.cyber = None                       # regulator.Cyber for the playing piece
        self.cyber_enabled = True               # config cyber.enabled
        self.cyber_inline = True                # offline: control ticks run inside render(); live: a thread
        self.fx: dict = {}                      # current effector values, read by pieces as p.fx
        self.disturb: dict = {"register": 0.0}
        self.fx_delay = None
        self.fx_lowpass = None
        self.layer_buf = np.zeros((16, max_block, 2))
        self.layer_meter = None                 # per-layer loudness, for pieces with METER_LAYERS = True
        self.picture = None                     # live: TD picture motion and how far it counts (set by the app)
        self.out_full = np.zeros((max_block, 2), np.float32)
        self.depth = None                       # the room and the echo (engine/depth.py; set_depth)
        self.depth_parts = None                 # {part: [layer index]}: the piece's parts, each sent on its own
        self.parts_tap = None                   # the homeostat's ears (nodes/homeostat.PartRing): each part alone, before the room
        self.wires = None                       # the homeostat's hands: {part: (level gain, room send x)}, glided to (wire())
        self.sense_bus = None                   # ... and the organism-only master chain its sensors hear
        self.cyber_rings = None                 # live: shared-memory rings read by the control process
        self.inline_control_s = 0.0             # offline: time spent computing control ticks inline
        self._cyber_gen = 0
        self.mix = np.zeros((max_block, 2))
        self.s1 = np.zeros(max_block)
        self.s2 = np.zeros(max_block)
        self.s3 = np.zeros(max_block)

    WIRE_S = 3.0                                # a rewire glides in over about three of these (never a click)

    def wire(self, part: str, level: float = 1.0, send: float = 1.0) -> None:
        """The homeostat's (nodes/homeostat.py): part's level (a gain on its layers) and its send to
        the shared room (x its world send) glide to these. Never called: nothing is touched, and the
        sound is bit for bit as before."""
        w = dict(self.wires or {})
        w[part] = (float(level), float(send))
        self.wires = w                          # (one assignment: the audio thread sees the old or the new)

    def _glide_wires(self, n: int) -> None:
        k = 1.0 - math.exp(-n / (self.WIRE_S * self.sr))
        layers = self.piece.layers if self.piece is not None else []
        ix = self.depth_parts or {}
        for part, (level, send) in self.wires.items():
            for i in ix.get(part, ()):
                lay = layers[i]
                lay.trim += (level - lay.trim) * k
            if self.depth is not None and hasattr(self.depth, "send_x"):
                cur = self.depth.send_x.get(part, 1.0)
                self.depth.send_x[part] = cur + (send - cur) * k

    def set_depth(self, depth) -> None:
        """The room and the echo around the piece (engine/depth.py)."""
        self.sense_bus = Bus(self.sr, self.max_block, self.safety) if depth is not None else None
        self.depth = depth

    # --- public helpers (for analysis / other threads) -----------------------------
    @property
    def latency(self) -> int:
        """Samples between an event's scheduled sample and its appearance at the output."""
        return self.bus.latency

    def layer_names(self) -> list[str]:
        return [l.name for l in self.piece.layers] if self.piece else []

    # --- render ------------------------------------------------------------------
    def render(self, n: int) -> np.ndarray:
        """Render the next n samples. While a self-regulating piece plays, the block is
        split exactly on the control loop's tick grid, so every control result lands on
        the same sample whatever the audio block size (live and offline stay identical)."""
        if self.cyber is None:
            return self._render_block(n)        # every other piece: the original single-block path
        from ..cyber.regulator import TICK
        out = self.out_full[:n]
        done = 0
        while done < n:
            cy = self.cyber
            m = n - done
            if cy is not None:
                m = min(m, TICK - ((self.pos - cy.start) % TICK))
            out[done:done + m] = self._render_block(m)
            done += m
        return out

    def _render_block(self, n: int) -> np.ndarray:
        bstart = self.pos
        bend = bstart + n
        for cmd in self.commands.drain():
            self._command(cmd, bstart)
        mix = self.mix[:n]
        mix.fill(0.0)
        cy = self.cyber
        per_layer = cy is not None or self.layer_meter is not None or self.depth_parts is not None
        nl = min(16, max(1, len(self.piece.layers))) if (per_layer and self.piece is not None) else 16
        if per_layer:
            self.layer_buf[:nl, :n].fill(0.0)
        if cy is not None:
            self._apply_cyber(bstart)           # results due by the start of this (tick-aligned) block
        if self.wires is not None:
            self._glide_wires(n)
        if self.playing and self.piece is not None:
            self._sequence(bstart, bend)
        self._render_voices(mix, bstart, n)
        if per_layer:
            mix += self.layer_buf[:nl, :n].sum(axis=0)
        if self.layer_meter is not None:
            self.layer_meter.add(self.layer_buf[:nl, :n], bstart)
        if self.parts_tap is not None and self.depth_parts is not None:
            self.parts_tap.write(self.layer_buf, self.depth_parts, n)
        if self.pre_tap is not None:            # offline timing checks: the dry mix, before effects
            self.pre_tap.append(mix.copy())
        if cy is not None:
            if self.fx_delay is not None:
                self.fx_delay.process(mix)
            if self.fx_lowpass is not None:
                self.fx_lowpass.process(mix)
        if self.depth is not None:
            # the room and the echo join the sound; a piece's own sensors hear it dry, through
            # their own copy of the master chain, so homeostasis is the same with or without.
            cg = self.bus.cut_gain(bstart, n)
            if cg is not None:
                mix *= cg[:, None]
            heard = self.sense_bus.process(mix, bstart, cuts=False)    # runs every block, in step with the main bus
            parts = None
            if self.depth_parts is not None:
                parts = {k: self.layer_buf[ix, :n].sum(axis=0) for k, ix in self.depth_parts.items() if ix}
            out = self.bus.process(self.depth.process(mix, bstart, n, self.playing, cg, parts), bstart, cuts=False)
        else:
            out = heard = self.bus.process(mix, bstart)
        if self.ears_tap is not None:
            self.ears_tap.write(out, bend)
        if cy is not None and cy is self.cyber:
            cy.write(heard, self.layer_buf[:nl, :n].mean(axis=2), n)
            if self.cyber_inline:
                t_c = time.perf_counter()
                while cy.due():
                    cy.results.append(cy.compute_next())
                self.inline_control_s += time.perf_counter() - t_c   # offline only: not audio-callback work live
        if self.panicking and self.bus.silent:
            self._clear()
            self.playing = False
            self.panicking = False
        self.pos = bend
        return out

    # --- commands -------------------------------------------------------------------
    def _command(self, cmd, at):
        op = cmd[0]
        if op == "play":
            inst = cmd[1] if len(cmd) > 1 and cmd[1] is not None else self.piece
            if inst is None:
                return
            for bus in self._buses():
                if bus.muted:
                    bus.reset_safety()
                if bus.master_target == 0.0:
                    bus.fade_in()
            self.panicking = False
            self._start(inst, at, keep_bar=cmd[2] if len(cmd) > 2 else None)
        elif op == "stop":
            self.playing = False
            self.pending = None
            self._fade_tones(at, 480)
        elif op == "panic":
            for bus in self._buses():
                bus.panic()
            self.panicking = True
            self.pending = None
        elif op in ("swap", "reload"):   # switch piece at the next bar boundary
            if self.playing:
                self.pending = cmd[1]
                self.pending_keep = op == "reload"
            else:
                self.piece = cmd[1]
                self.piece.ctx._engine = self
        elif op == "mute":
            name, on = cmd[1], cmd[2]
            (self.mutes.add if on else self.mutes.discard)(name)
            self._apply_layer_flags()
        elif op == "solo":
            self.solo = set(cmd[1] or ())
            self._apply_layer_flags()
        elif op == "section":         # +1 / -1: jump at the next bar
            self.section_jump += int(cmd[1])
        elif op == "volume":           # the listener's master gain: the heard bus only (sensors hear it as made)
            self.bus.set_volume(cmd[1])
        elif op == "reset_safety":
            for bus in self._buses():
                bus.reset_safety()
        elif op == "cyber":            # ("cyber", "freeze" | "reset")
            if self.cyber is not None:
                self.cyber.cmds.append((at, cmd[1]))

    def _buses(self):
        return (self.bus,) if self.sense_bus is None else (self.bus, self.sense_bus)

    def _apply_layer_flags(self, inst=None):
        for p in (inst, self.piece):
            if p is None:
                continue
            for l in p.layers:
                l.muted = l.name in self.mutes
                l.soloed = (not self.solo) or (l.name in self.solo)

    def _fade_tones(self, at, ramp):
        for t in self.tones.values():
            t.schedule(at, amp=0.0, ramp=ramp)
            self.dying_tones.append(t)
        self.tones = {}

    def _clear(self):
        self.voices.clear()
        self.tones = {}
        self.dying_tones.clear()

    def _start(self, inst: PieceInstance, at: int, keep_bar: int | None = None):
        """Start `inst` at sample `at`. keep_bar: continue counting from this bar
        (hot reload / fallback) instead of restarting the piece at bar 0."""
        if self.piece is not None and self.piece is not inst and not self.dead:
            self.fallback = self.piece
        self.dead = False
        self._fade_tones(at, 240)
        self.piece = inst
        inst.ctx._engine = self
        self.transport = Transport(self.sr, inst.bpm, inst.steps_per_bar, inst.beats_per_bar,
                                   origin=at, extra_grids=inst.grids)
        self.playing = True
        self.pending_bpm = None
        self.section_jump = 0
        if keep_bar is not None:
            for g in self.transport.grids:
                g.rebase(keep_bar, at, self.transport.bar_len)
            if inst.sections:
                self.sec_idx = min(self.sec_idx, len(inst.sections) - 1)
        else:
            self.sec_idx = 0
            self.sec_start_bar = 0
        self._apply_layer_flags(inst)
        self._start_cyber(inst, at, keep_bar is not None)
        if getattr(inst.module, "METER_LAYERS", False):
            from ..dsp.meter import LayerMeter
            self.layer_meter = LayerMeter(self.sr)
        else:
            self.layer_meter = None
        self.wires = None                               # a new piece: nobody has rewired it
        if self.depth is not None and hasattr(self.depth, "send_x"):
            self.depth.send_x = {}
        dp = getattr(inst.module, "DEPTH_PARTS", None)     # layer -> part (drone, pad ...): each its own sends
        if dp:
            ix = {}
            for name, part in dp.items():
                lay = inst.layer(name)
                if lay.index < 16:
                    ix.setdefault(part, []).append(lay.index)
            self.depth_parts = ix
        else:
            self.depth_parts = None
        if keep_bar is None and self.depth is not None and hasattr(self.depth, "set_space"):
            self.depth.set_space({})            # a new piece starts in the configured room (a style sets its own)
        self.events.emit((at, "piece", inst.name, inst.seed, inst.bpm))
        if inst.sections:
            self.events.emit((at, "section", self.sec_idx, inst.sections[self.sec_idx][0]))

    # --- cybernetics (Phase 6) ------------------------------------------------------------
    def _start_cyber(self, inst, at: int, keep: bool):
        from ..cyber.regulator import Cyber
        from ..dsp.fx import FeedbackDelay, MasterLowpass
        old = self.cyber
        spec = getattr(inst, "cyber_spec", None)
        if spec is None or not self.cyber_enabled:
            self.cyber = None
            self.fx = {}
            self.fx_delay = self.fx_lowpass = None
            self.disturb = {"register": 0.0}
            return
        self._cyber_gen += 1
        rings = self.cyber_rings
        if rings is not None:
            rings[2][1] = 0                     # the new controller starts reading from here
            rings[2][0] = self._cyber_gen
        cy = Cyber(spec, self.sr, inst.seed, [l.name for l in inst.layers], at, events=self.events,
                   rings=rings, gen=self._cyber_gen)
        if keep and old is not None:            # hot reload: carry effector values over
            for name, v in old.bank.value.items():
                if name in cy.bank.specs:
                    s = cy.bank.specs[name]
                    cy.bank.value[name] = cy.bank.target[name] = min(s.hi, max(s.lo, v))
        names = set(cy.bank.specs)
        self.fx_delay = FeedbackDelay(self.sr) if names & {"delay_mix", "delay_feedback", "delay_time"} else None
        self.fx_lowpass = MasterLowpass(self.sr) if "cutoff" in names else None
        self.fx = dict(cy.bank.value)
        self.disturb = {"register": 0.0}
        self._apply_engine_fx(self.fx)
        self.cyber = cy
        cy.emit_targets(at)

    def _apply_engine_fx(self, fx: dict):
        if self.fx_delay is not None:
            self.fx_delay.set(fx.get("delay_time"), fx.get("delay_feedback"), fx.get("delay_mix"))
        if self.fx_lowpass is not None and "cutoff" in fx:
            self.fx_lowpass.set(fx["cutoff"])
        if self.piece is not None:
            for name, v in fx.items():
                if name.startswith("gain:"):
                    lay = self.piece.layer_by_name.get(name[5:])
                    if lay is not None:
                        lay.gain = float(v)
        if "bpm" in fx and self.transport is not None and abs(fx["bpm"] - self.transport.bpm) > 0.25:
            self.pending_bpm = float(fx["bpm"])

    def _apply_cyber(self, s: int):
        cy = self.cyber
        if cy is None:
            return
        for r in cy.pop_ready(s):
            self.fx = r.effectors
            self.disturb = r.disturb
            cy.heard = r.sensors                  # what a piece reads with ctx.sensor(): same sample live and offline
            self._apply_engine_fx(r.effectors)
            for act in r.actions:
                if act[0] == "burst" and self.piece is not None:
                    ctx = self.piece.ctx
                    keep_now = ctx.now
                    ctx.now = r.apply_at
                    ctx.noise("disturbance", ms=act[1], amp=act[2], pan=act[3], ramp=48)
                    ctx.now = keep_now
                elif act[0] == "settle" and self.piece is not None and "adapt" in self.piece.layer_by_name:
                    ctx = self.piece.ctx
                    keep_now = ctx.now
                    ctx.now = r.apply_at
                    ctx.blip("adapt", act[3], ms=act[1], amp=act[2], pan=0.0)
                    ctx.now = keep_now
                elif act[0] == "silence":
                    n = int(act[1] * self.sr / 1000)
                    self.bus.add_cut(r.apply_at, r.apply_at + n)
                    self.events.emit((r.apply_at, "cut", 1))
                    self.events.emit((r.apply_at + n, "cut", 0))

    # --- sequencing -------------------------------------------------------------------
    def _bar(self, bar: int, s: int):
        inst = self.piece
        if self.pending_bpm is not None:
            self.transport.set_bpm(self.pending_bpm, bar, s)
            self.pending_bpm = None
            self.events.emit((s, "piece", inst.name, inst.seed, self.transport.bpm))
        if inst.sections:
            n_sec = len(inst.sections)
            changed = False
            if self.section_jump:
                self.sec_idx = (self.sec_idx + self.section_jump) % n_sec
                self.section_jump = 0
                self.sec_start_bar = bar
                changed = True
            elif bar - self.sec_start_bar >= inst.sections[self.sec_idx][1]:
                self.sec_idx = (self.sec_idx + 1) % n_sec
                self.sec_start_bar = bar
                changed = True
            if changed:
                self.events.emit((s, "section", self.sec_idx, inst.sections[self.sec_idx][0]))
            ctx = inst.ctx
            ctx.section = self.sec_idx
            ctx.section_name = inst.sections[self.sec_idx][0]
            ctx.bar_in_section = bar - self.sec_start_bar

    def _sequence(self, bstart: int, bend: int):
        tr = self.transport
        while True:
            g = tr.earliest(bend)
            if g is None:
                return
            s = g.next_sample()
            k = g.next
            inst = self.piece
            ctx = inst.ctx
            if g.order == 0:
                bar, sib = divmod(k, tr.steps_per_bar)
                if sib == 0:
                    if self.pending is not None:
                        new, self.pending = self.pending, None
                        self._start(new, s, keep_bar=bar if self.pending_keep else None)
                        tr = self.transport
                        continue
                    self._bar(bar, s)
                if self.cyber is not None:
                    self._apply_cyber(s)
                ctx.now, ctx.step, ctx.bar, ctx.step_in_bar = s, k, bar, sib
                ctx.tick, ctx.grid = k, "step"
                self.cur_step, self.cur_bar = sib, bar
                self.events.emit((s, "step", sib, bar))
                if self.depth is not None:
                    self.depth.on_step(s, sib, tr)
                handler = inst.handlers["step"]
            else:
                ctx.now, ctx.tick, ctx.grid = s, k, g.name
                handler = inst.handlers.get(g.name)
            g.next += 1
            if handler is not None and not self.dead:
                try:
                    handler(ctx)
                except Exception:
                    self._piece_failed(inst, s)
                    if not self.playing:
                        return

    def _piece_failed(self, inst, s):
        """The running piece raised. Go quiet for the rest of the bar, then the
        previous working version takes over on the bar line, keeping position."""
        self.piece_error = f"{inst.name}: " + traceback.format_exc(limit=3)
        self.dead = True
        self._fade_tones(s, 240)
        fb = self.fallback
        if fb is not None and fb is not inst:
            self.fallback = None
            fb.ctx._engine = self
            self.pending = fb
            self.pending_keep = True
        else:
            self.playing = False

    # --- voices -------------------------------------------------------------------------
    def _render_voices(self, mix_all: np.ndarray, bstart: int, n: int):
        bend = bstart + n
        s1, s2 = self.s1, self.s2
        keep = []
        per_layer = self.cyber is not None or self.layer_meter is not None or self.depth_parts is not None
        lb = self.layer_buf
        for v in self.voices:
            mix = lb[v.layer.index, :n] if per_layer and v.layer.index < 16 else mix_all
            ol, orr = v.off_l, v.off_r
            t_first = bstart - v.start
            if v.start + min(ol, orr) >= bend:
                keep.append(v)          # not started yet
                continue
            if t_first + n - max(ol, orr) < v.length:
                keep.append(v)          # still sounding after this block
            g = v.layer.eff
            if g == 0.0:
                continue
            if ol == orr:
                t0 = t_first - ol
                lo = max(0, -t0)
                hi = min(n, v.length - t0)
                if hi > lo:
                    m = hi - lo
                    if getattr(v, "stereo", False):     # a voice with its own stereo field (dsp/granular.py)
                        v.render_stereo(mix[lo:hi], t0 + lo, m, g, s1, s2)
                        continue
                    v.render(s1, t0 + lo, m, s2)
                    seg = s1[:m]
                    if v.gl:
                        mix[lo:hi, 0] += seg * (v.gl * g)
                    if v.gr:
                        mix[lo:hi, 1] += seg * (v.gr * g)
            else:
                for ch, off, cg in ((0, ol, v.gl), (1, orr, v.gr)):
                    if not cg:
                        continue
                    t0 = t_first - off
                    lo = max(0, -t0)
                    hi = min(n, v.length - t0)
                    if hi > lo:
                        m = hi - lo
                        v.render(s1, t0 + lo, m, s2)
                        mix[lo:hi, ch] += s1[:m] * (cg * g)
        self.voices = keep

        for t in self.tones.values():
            if not t.silent:
                dst = lb[t.layer.index, :n] if per_layer and t.layer.index < 16 else mix_all
                t.render(dst, bstart, n, t.layer.eff, s1, s2)
        if self.dying_tones:
            alive = []
            for t in self.dying_tones:
                if not t.silent:
                    dst = lb[t.layer.index, :n] if per_layer and t.layer.index < 16 else mix_all
                    t.render(dst, bstart, n, t.layer.eff, s1, s2)
                    alive.append(t)
            self.dying_tones = alive


class AudioStream:
    """Owns the sounddevice output stream. The callback only renders and copies."""

    def __init__(self, engine: Engine, audio_cfg: dict):
        self.engine = engine
        from ..config import filled
        self.cfg = filled("audio", audio_cfg)
        self.stream = None
        self.xruns = 0
        self.callback_error: str | None = None
        self.times = np.zeros(2048)       # recent callback durations (s)
        self.ti = 0
        self.block_dur = audio_cfg["blocksize"] / audio_cfg["samplerate"]
        self.device_name = ""
        self.device_samplerate = 0.0
        self.anchor = (0, 0.0)          # (engine sample, perf_counter time it is heard)
        self.worst = 0.0                # slowest callback (s) and when it happened (perf_counter)
        self.worst_at = 0.0
        self.slow: list = []            # callbacks over half the block time: (start, duration)
        self.reported_latency = 0.0

    @staticmethod
    def find_device(name: str):
        import sounddevice as sd
        if not name:
            return None
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] >= 2 and name.lower() in d["name"].lower():
                return i
        raise RuntimeError(f"audio device containing {name!r} not found")

    def _callback(self, outdata, frames, time_info, status):
        t0 = time.perf_counter()
        if status.output_underflow:
            self.xruns += 1
        # audio-clock anchor: when will this block's first sample reach the DAC (perf_counter time)?
        dac = time_info.outputBufferDacTime
        cur = time_info.currentTime
        ahead = (dac - cur) if (dac > 0 and cur > 0 and 0 <= dac - cur < 1.0) else self.reported_latency
        self.anchor = (self.engine.pos, t0 + ahead)
        try:
            outdata[:] = self.engine.render(frames)
        except Exception:
            outdata.fill(0.0)
            if self.callback_error is None:
                self.callback_error = traceback.format_exc(limit=4)
        dt = time.perf_counter() - t0
        self.times[self.ti & 2047] = dt
        if dt > self.worst:
            self.worst, self.worst_at = dt, t0
        if dt > 0.5 * self.block_dur and len(self.slow) < 1000:
            self.slow.append((t0, dt))          # read and logged by the control thread
        self.ti += 1

    def start(self):
        import sounddevice as sd
        c = self.cfg
        dev = self.find_device(c["device"])
        lat = c["latency"]
        self.stream = sd.OutputStream(samplerate=c["samplerate"], blocksize=c["blocksize"], device=dev,
                                      channels=2, dtype="float32", latency=lat, callback=self._callback)
        self.stream.start()
        info = sd.query_devices(self.stream.device)
        self.device_name = info["name"]
        self.device_samplerate = float(info["default_samplerate"])
        self.reported_latency = float(self.stream.latency)

    @property
    def output_latency_samples(self) -> int:
        return int(round(self.reported_latency * self.engine.sr))

    def load_stats(self) -> tuple[float, float]:
        """(median, max) callback time as a fraction of the block duration."""
        n = min(self.ti, 2048)
        if n == 0:
            return 0.0, 0.0
        t = self.times[:n]
        return float(np.median(t)) / self.block_dur, float(t.max()) / self.block_dur

    def stop(self):
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None


class NullStream(AudioStream):
    """No sound card: a thread renders blocks at real-time pace and discards them.
    Used with `--device none` (drive TouchDesigner without audio) and in tests.
    `latency` simulates the output latency a real device would report."""

    def __init__(self, engine: Engine, audio_cfg: dict, latency: float = 0.010):
        super().__init__(engine, audio_cfg)
        self._sim_latency = latency
        self._run = False
        self._thread = None

    def start(self):
        import threading
        self.device_name = "none (silent)"
        self.device_samplerate = float(self.cfg["samplerate"])
        self.reported_latency = self._sim_latency
        self._run = True
        self._thread = threading.Thread(target=self._loop, name="null-audio", daemon=True)
        self._thread.start()

    def _loop(self):
        sr = self.engine.sr
        n = self.cfg["blocksize"]
        t_origin = time.perf_counter() + 0.02
        pos = 0
        while self._run:
            # render each block `latency` before it would be heard, like a real device
            heard = t_origin + pos / sr
            wait = heard - self._sim_latency - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            t0 = time.perf_counter()
            self.anchor = (self.engine.pos, heard)
            try:
                self.engine.render(n)
            except Exception:
                if self.callback_error is None:
                    self.callback_error = traceback.format_exc(limit=4)
            self.times[self.ti & 2047] = time.perf_counter() - t0
            self.ti += 1
            pos += n

    def stop(self):
        self._run = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
