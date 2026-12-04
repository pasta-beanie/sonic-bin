"""OSC out, latency-compensated.

The default (phase 8) is a small fixed contract for TouchDesigner, all on osc.port (7000),
every value a float 0-1, smoothed, at most 30 messages a second per address
(docs/td_quickstart.md):
  /sb/bed/level /sb/bed/bright          /sb/pulse/level /sb/pulse/phase
  /sb/events/level /sb/events/density   /sb/texture/level /sb/texture/bright
  /sb/global/tension /sb/global/harmony
  /sb/trig/event  1   (an organism sound starts)      /sb/trig/chord  1   (the harmony moves)
The four-node mode (python3 run.py nodes) sends its own small set instead (docs/td_quickstart.md,
"four bands around a central beat"):
  /sb/node/bass /sb/node/harmony /sb/node/melody /sb/node/texture   each node's level (0 while it rests),
                                read from the layer meter as the step is heard
  /sb/node/<role>/energy        its energy reserve, once a bar
  /sb/pulse/beat  1  on every beat              /sb/pulse/bar  1  on every bar
  /sb/chord/change  1  when the chord moves     /sb/score  the melodic score, once a bar
  /sb/style  "idm" | "ambient" | "chip"  (a string: when it changes, and every few seconds)
Everything below is sent only with --osc-verbose (config osc.verbose); in-process listeners
(the window, Ears) always get it.

EventPump (its own thread) drains the engine's event log. Every event is
stamped with the engine sample it plays at, and the stream keeps an anchor
saying when a given sample reaches the speakers (perf_counter time). The pump
holds each event until that moment and then delivers it: to OSC, and to any
other listener (the GUI in phase 3). Visuals therefore land with the sound,
not ~10-20 ms ahead of it.

Messages (spec):
  /sonicbin/onset    layer:int velocity:float
  /sonicbin/freq     layer:int hz:float          (only when a layer's frequency changes)
  /sonicbin/step     step:int bar:int
  /sonicbin/section  index:int name:str
  /sonicbin/bits     bits:str                    (only when the pattern changes)
  /sonicbin/level    rmsL:float rmsR:float peak:float   (~60 Hz)
  /sonicbin/cut      on:int
  /sonicbin/piece    name:str seed:int bpm:float
  /sonicbin/evo      id:str generation:int fitness:float   (evolution: when an organism starts)
Optional single-value mirrors for an OSC In CHOP (config osc.chop_mirror), sent to
a second port (osc.chop_port, default port + 1) so a DAT and a CHOP never share a port:
  /sonicbin/chop/onset<N>  velocity, then 0.0 after pulse_ms   (one pulse channel per layer)
  /sonicbin/chop/step, /bar, /cut, /rmsL, /rmsR, /peak, /section
  /sonicbin/chop/evo/id (the id's number, g00217 -> 217), /evo/generation, /evo/fitness,
  /sonicbin/chop/evo/new  1.0 then 0.0 after pulse_ms, when a new organism starts
  /sonicbin/settle name:str, /sonicbin/chop/settle (pulse): a rewired regulator is back in its band
Phase 7, sent by the app (not timed to the sound): /sonicbin/coupling value:float,
  /sonicbin/td_link on:int, /sonicbin/damp wire:str
"""
from __future__ import annotations

import heapq
import itertools
import logging
import math
import threading
import time

log = logging.getLogger("sonic-bin")


class OscOut:
    def __init__(self, cfg: dict):
        from pythonosc.udp_client import SimpleUDPClient
        self.host, self.port = cfg["host"], int(cfg["port"])
        self.client = SimpleUDPClient(self.host, self.port)
        self.mirror = bool(cfg.get("chop_mirror", True))
        self.mirror_port = int(cfg.get("chop_port", self.port + 2))
        self.client2 = (SimpleUDPClient(self.host, self.mirror_port)
                        if self.mirror and self.mirror_port != self.port else self.client)
        self.pulse_s = float(cfg.get("pulse_ms", 20.0)) / 1000.0
        self.verbose = bool(cfg.get("verbose", False))      # False: only the /sb/ contract goes out
        self.mirror = self.mirror and self.verbose
        self.sent = 0
        self.errors = 0
        self.last_error = ""

    def send(self, addr: str, args):
        if not self.verbose and not addr.startswith("/sb/"):
            return
        try:
            c = self.client2 if addr.startswith("/sonicbin/chop/") else self.client
            c.send_message(addr, args)
            self.sent += 1
        except OSError as ex:       # network down, host unreachable... never crash the pump
            self.errors += 1
            if self.errors in (1, 10, 100) or self.errors % 1000 == 0:
                self.last_error = str(ex)
                log.warning("OSC send to %s:%d failed (%d so far): %s", self.host, self.port, self.errors, ex)


class EventPump(threading.Thread):
    def __init__(self, engine, stream, osc_cfg: dict, osc: OscOut | None = None):
        super().__init__(name="event-pump", daemon=True)
        self.engine = engine
        self.stream = stream
        self.cfg = osc_cfg
        self.osc = osc
        self.offset = float(osc_cfg.get("visual_offset_ms", 0.0)) / 1000.0
        self.level_period = 1.0 / float(osc_cfg.get("level_rate_hz", 60.0))
        self.resend_period = float(osc_cfg.get("state_resend_s", 2.0))
        self.listeners: list = []          # callables (address, args) for in-process consumers
        self._heap: list = []
        self._seq = itertools.count()
        self._run = True
        self._t0 = None                    # smoothed perf_counter time of engine sample 0 at the speaker
        self._meter_since = 0
        self._last_freq: dict = {}
        self._last_bits = None
        self.state = {"piece": None, "section": None, "bits": None, "evo": None}
        self.organisms: dict = {}          # id -> [id, generation, fitness], sent when it starts playing
        self.delivered = 0
        self.lateness_max = 0.0            # how late (s) the worst delivery was vs its due time
        self.tap: list | None = None       # tests: (due, event) for every drained engine event
        self.raw_listeners: list = []      # callables(event) for every drained engine event (Ears)
        self._sb_last: dict = {}           # /sb/ address -> when it was last sent (30/s cap)
        self._rate = (0.0, 0.0)            # organism onsets per second, decaying (value, at time)
        self._tension_raw = 0.0
        self._tension = 0.0
        self.nodes_mode = False            # the four-node group is playing: its contract, not phase 8's
        self.style = None                  # its style, repeated for a TD patch opened later

    # --- timing ---------------------------------------------------------------------
    def _update_clock(self):
        s, heard = self.stream.anchor
        if heard <= 0:
            return
        raw = heard - s / self.engine.sr
        if self._t0 is None or abs(raw - self._t0) > 0.02:
            self._t0 = raw                  # first anchor, or the clock jumped (device restart)
        else:
            self._t0 += 0.02 * (raw - self._t0)

    def due(self, sample: int) -> float:
        return self._t0 + (sample + self.engine.latency) / self.engine.sr + self.offset

    def announce_organism(self, gid: str, generation: int, fitness: float):
        """Evolution: describe an organism; it goes out with the sound, when that organism starts."""
        self.organisms[gid] = [str(gid), int(generation), round(float(fitness), 4)]

    def _send_evo(self, pulse: bool):
        v = self.state["evo"]
        self._send("/sonicbin/evo", v)
        if self.osc is not None and self.osc.mirror:
            digits = "".join(ch for ch in v[0] if ch.isdigit())
            self._send("/sonicbin/chop/evo/id", [int(digits) if digits else 0])
            self._send("/sonicbin/chop/evo/generation", [v[1]])
            self._send("/sonicbin/chop/evo/fitness", [v[2]])
            if pulse:
                self._send("/sonicbin/chop/evo/new", [1.0])
                self._push(time.perf_counter() + self.osc.pulse_s, ("raw", "/sonicbin/chop/evo/new", [0.0]))

    def _push(self, t, item):
        heapq.heappush(self._heap, (t, next(self._seq), item))

    # --- main loop ----------------------------------------------------------------------
    def run(self):
        next_level = time.perf_counter()
        next_resend = time.perf_counter() + self.resend_period
        while self._run:
            self._update_clock()
            if self._t0 is not None:
                for ev in self.engine.events.drain():
                    d = self.due(ev[0])
                    if self.tap is not None:
                        self.tap.append((d, ev))
                    for fn in self.raw_listeners:
                        fn(ev)
                    self._push(d, ("ev", ev))
            now = time.perf_counter()
            if now >= next_level and self._t0 is not None:
                m = self.engine.bus.read_meters(self._meter_since)
                if m is not None:
                    rl, rr, pk, s, self._meter_since = m
                    self._push(self.due(s), ("raw", "/sonicbin/level", [rl, rr, pk]))
                    if self.osc and self.osc.mirror:
                        t = self.due(s)
                        self._push(t, ("raw", "/sonicbin/chop/rmsL", [rl]))
                        self._push(t, ("raw", "/sonicbin/chop/rmsR", [rr]))
                        self._push(t, ("raw", "/sonicbin/chop/peak", [pk]))
                next_level += self.level_period
                if next_level < now:
                    next_level = now + self.level_period
            if self.resend_period > 0 and now >= next_resend:
                self._resend_state(now)
                next_resend = now + self.resend_period
            heap = self._heap
            while heap and heap[0][0] <= now:
                t, _, item = heapq.heappop(heap)
                late = now - t
                if late > self.lateness_max:
                    self.lateness_max = late
                self._deliver(item)
            wait = 0.002
            if heap:
                wait = min(wait, max(0.0, heap[0][0] - time.perf_counter()))
            time.sleep(wait)

    def stop(self):
        self._run = False
        self.join(timeout=1.0)

    # --- delivery -----------------------------------------------------------------------
    def _send(self, addr, args):
        self.delivered += 1
        if self.osc:
            self.osc.send(addr, args)
        for fn in self.listeners:
            try:
                fn(addr, args)
            except Exception:
                log.exception("event listener failed")

    # --- the /sb/ contract (phase 8) -----------------------------------------------------
    SB_GAP = 1.0 / 30.0

    def _sb(self, addr: str, value):
        now = time.perf_counter()
        if now - self._sb_last.get(addr, -1.0) < self.SB_GAP:
            return                                       # never more than 30 a second per address
        self._sb_last[addr] = now
        self._send(addr, [value])

    def _onsets_per_s(self, now: float, add: float = 0.0) -> float:
        r, t = self._rate
        r = r * math.exp(-(now - t) / 1.0) + add        # ~1 s window
        self._rate = (r, now)
        return r

    def _sb_depth(self, lv: dict):
        def level(x):
            return min(1.0, max(0.0, (20.0 * math.log10(max(float(x), 1e-9)) + 60.0) / 60.0))
        self._tension += 0.25 * (self._tension_raw - self._tension)
        dens = math.log2(1.0 + self._onsets_per_s(time.perf_counter())) / 5.0     # 31/s -> 1
        for addr, v in (("/sb/bed/level", level(lv["bed"])), ("/sb/bed/bright", lv["bed_bright"]),
                        ("/sb/pulse/level", level(lv["pulse"])), ("/sb/pulse/phase", lv["pulse_phase"]),
                        ("/sb/events/level", level(lv["events"])), ("/sb/events/density", min(1.0, dens)),
                        ("/sb/texture/level", level(lv["texture"])), ("/sb/texture/bright", lv["texture_bright"]),
                        ("/sb/global/tension", min(1.0, max(0.0, self._tension))), ("/sb/global/harmony", lv["harmony"])):
            self._sb(addr, float(v))

    def _deliver(self, item):
        if item[0] == "raw":
            self._send(item[1], item[2])
            return
        ev = item[1]
        kind = ev[1]
        mirror = self.osc is not None and self.osc.mirror
        if kind == "nodestep":                          # each node's layers (none while it rests)
            self.nodes_mode = True
            m = getattr(self.engine, "layer_meter", None)
            for r, idx in ev[2].items():
                e = sum(float(m.level[i]) for i in idx) if m is not None and idx else 0.0
                v = (10.0 * math.log10(e) + 60.0) / 60.0 if e > 0 else 0.0     # -60 dBFS -> 0, 0 dBFS -> 1
                self._sb(f"/sb/node/{r}", round(min(1.0, max(0.0, v)), 3))
            if ev[3]:
                self._sb("/sb/pulse/beat", 1)
            if ev[4]:
                self._sb("/sb/pulse/bar", 1)
            return
        if kind == "nodes":                             # once a bar: (share, energy, state, id) per node
            for r, row in ev[2].items():
                self._sb(f"/sb/node/{r}/energy", float(row[1]))
            return
        if kind == "score":
            self._sb("/sb/score", min(1.0, max(0.0, float(ev[2]))))
            return
        if kind == "style":                             # only the group sends these
            self.nodes_mode, self.style = True, str(ev[2])
            self._send("/sb/style", [self.style])
            return
        if kind == "depth":
            if not self.nodes_mode:
                self._sb_depth(ev[2])
            return
        if kind == "chord":
            self._sb("/sb/chord/change" if self.nodes_mode else "/sb/trig/chord", 1)
            return
        if kind == "onset":
            self._onsets_per_s(time.perf_counter(), 1.0)
            if not self.nodes_mode:
                self._sb("/sb/trig/event", 1)
            layer, vel = int(ev[2]), float(ev[3])
            self._send("/sonicbin/onset", [layer, vel])
            if mirror:
                self._send(f"/sonicbin/chop/onset{layer}", [vel])
                self._push(time.perf_counter() + self.osc.pulse_s, ("raw", f"/sonicbin/chop/onset{layer}", [0.0]))
        elif kind == "freq":
            layer, hz = int(ev[2]), float(ev[3])
            if self._last_freq.get(layer) != hz:
                self._last_freq[layer] = hz
                self._send("/sonicbin/freq", [layer, hz])
        elif kind == "step":
            self._send("/sonicbin/step", [int(ev[2]), int(ev[3])])
            if mirror:
                self._send("/sonicbin/chop/step", [int(ev[2])])
                self._send("/sonicbin/chop/bar", [int(ev[3])])
        elif kind == "section":
            self.state["section"] = [int(ev[2]), str(ev[3])]
            self._send("/sonicbin/section", self.state["section"])
            if mirror:
                self._send("/sonicbin/chop/section", [int(ev[2])])
        elif kind == "bits":
            b = str(ev[2])
            if b != self._last_bits:
                self._last_bits = b
                self.state["bits"] = [b]
                self._send("/sonicbin/bits", [b])
        elif kind == "cut":
            self._send("/sonicbin/cut", [int(ev[2])])
            if mirror:
                self._send("/sonicbin/chop/cut", [int(ev[2])])
        elif kind == "sensor":
            self._send("/sonicbin/sensor", [str(ev[2]), float(ev[3])])
            if mirror:
                self._send("/sonicbin/chop/sensor/" + str(ev[2]).replace(".", "_"), [float(ev[3])])
        elif kind == "effector":
            self._send("/sonicbin/effector", [str(ev[2]), float(ev[3])])
            if mirror:
                self._send("/sonicbin/chop/effector/" + str(ev[2]).replace(":", "_"), [float(ev[3])])
        elif kind == "target":
            self._send("/sonicbin/target", [str(ev[2]), float(ev[3])])
        elif kind == "stepchange":
            self._send("/sonicbin/stepchange", [str(ev[2])])
            if mirror:
                self._send("/sonicbin/chop/stepchange", [1.0])
                self._push(time.perf_counter() + self.osc.pulse_s, ("raw", "/sonicbin/chop/stepchange", [0.0]))
        elif kind == "settle":
            self._send("/sonicbin/settle", [str(ev[2])])
            if mirror:
                self._send("/sonicbin/chop/settle", [1.0])
                self._push(time.perf_counter() + self.osc.pulse_s, ("raw", "/sonicbin/chop/settle", [0.0]))
        elif kind == "state":
            self._tension_raw = float(ev[2])
            self._send("/sonicbin/state", [float(ev[2])])
            if mirror:
                self._send("/sonicbin/chop/tension", [float(ev[2])])
        elif kind == "piece":
            self.nodes_mode, self.style = False, None       # until the new piece shows it is the group
            self.state["piece"] = [str(ev[2]), int(ev[3]), float(ev[4])]
            self._last_freq.clear()
            self._last_bits = None
            self._send("/sonicbin/piece", self.state["piece"])
            if str(ev[2]) in self.organisms:
                self.state["evo"] = self.organisms.pop(str(ev[2]))
                self._send_evo(pulse=True)

    def _resend_state(self, now):
        """Repeat piece / section / bits every few seconds so a TouchDesigner
        patch opened mid-performance picks up the current state."""
        for key in ("piece", "section", "bits"):
            v = self.state[key]
            if v is not None:
                self._push(now, ("raw", f"/sonicbin/{key}", v))
        if self.state["evo"] is not None:
            self._send_evo(pulse=False)
        if self.nodes_mode and self.style is not None:
            self._push(now, ("raw", "/sb/style", [self.style]))
