"""OSC out, latency-compensated.

The default is a small fixed contract for TouchDesigner, all on osc.port (7000). The continuous
addresses send at most 30 messages a second per address (docs/td_quickstart.md, "four layers of a
soundscape"); the one-shot triggers (/sb/accent, /sb/chord/change, /sb/node/<role>/new) are sent
on every event and never rate-limited:
  /sb/node/drone /sb/node/pad /sb/node/texture /sb/node/accents   each component's level, 0-1
                                (-60 dBFS -> 0, 0 dBFS -> 1; 0 while it waits to come in), from the layer meter
  /sb/node/<role>/swell         where its slow swell is, 0-1, once a bar (4 s)
  /sb/swell                     the four swells together, 0-1, once a bar
  /sb/accent  velocity 0-1      on every accent note (the foreground: bells, plucks)
  /sb/chord/change  1  when the chord moves
  /sb/node/<role>/new  1        when a new organism comes in to that component (a swap)
  /sb/style  "ambient"  (the one world since 6 Dec; at the start and every few seconds)
Everything below is sent only with --osc-verbose (config osc.verbose); in-process listeners
(the habitat page, Ears) always get it.

EventPump (its own thread) drains the engine's event log. Every event is
stamped with the engine sample it plays at, and the stream keeps an anchor
saying when a given sample reaches the speakers (perf_counter time). The pump
holds each event until that moment and then delivers it: to OSC, and to any
other listener (the habitat page). Visuals therefore land with the sound,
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
Optional single-value mirrors for an OSC In CHOP (config osc.chop_mirror), sent to
a second port (osc.chop_port, default port + 1) so a DAT and a CHOP never share a port:
  /sonicbin/chop/onset<N>  velocity, then 0.0 after pulse_ms   (one pulse channel per layer)
  /sonicbin/chop/step, /bar, /cut, /rmsL, /rmsR, /peak, /section
  /sonicbin/settle name:str, /sonicbin/chop/settle (pulse): a rewired regulator is back in its band
Phase 7, sent by the app (not timed to the sound): /sonicbin/coupling value:float,
  /sonicbin/td_link on:int, /sonicbin/damp wire:str
"""
from __future__ import annotations

import heapq
import itertools
import logging
import threading
import time

log = logging.getLogger("sonic-bin")


class OscOut:
    def __init__(self, cfg: dict):
        from pythonosc.udp_client import SimpleUDPClient
        from ..config import filled
        cfg = filled("osc", cfg)
        self.host, self.port = cfg["host"], int(cfg["port"])
        self.client = SimpleUDPClient(self.host, self.port)
        self.mirror = bool(cfg["chop_mirror"])
        self.mirror_port = int(cfg["chop_port"])
        self.client2 = (SimpleUDPClient(self.host, self.mirror_port)
                        if self.mirror and self.mirror_port != self.port else self.client)
        self.pulse_s = float(cfg["pulse_ms"]) / 1000.0
        self.verbose = bool(cfg["verbose"])      # False: only the /sb/ contract goes out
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
        from ..config import filled
        self.cfg = osc_cfg = filled("osc", osc_cfg)
        self.osc = osc
        self.offset = float(osc_cfg["visual_offset_ms"]) / 1000.0
        self.level_period = 1.0 / float(osc_cfg["level_rate_hz"])
        self.resend_period = float(osc_cfg["state_resend_s"])
        self.listeners: list = []          # callables (address, args) for in-process consumers
        self._heap: list = []
        self._seq = itertools.count()
        self._run = True
        self._t0 = None                    # smoothed perf_counter time of engine sample 0 at the speaker
        self._meter_since = 0
        self._last_freq: dict = {}
        self._last_bits = None
        self.state = {"piece": None, "section": None, "bits": None}
        self.delivered = 0
        self.lateness_max = 0.0            # how late (s) the worst delivery was vs its due time
        self.tap: list | None = None       # tests: (due, event) for every drained engine event
        self.raw_listeners: list = []      # callables(event) for every drained engine event (Ears)
        self._sb_last: dict = {}           # /sb/ address -> when it was last sent (30/s cap)
        self.nodes_mode = False            # the four-node group is playing (it sends its style)
        self.node_slots: dict = {}         # component -> its layer indices (from the group's "nodestep")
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
                if self.nodes_mode and self.node_slots:
                    self._node_levels()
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

    def _deliver(self, item):
        if item[0] == "raw":
            self._send(item[1], item[2])
            return
        ev = item[1]
        kind = ev[1]
        mirror = self.osc is not None and self.osc.mirror
        if kind == "nodestep":                          # each node's layers (none while it waits)
            self.nodes_mode, self.node_slots = True, dict(ev[2])
            return
        if kind == "nodes":                             # once a bar: (level_db, swell, state, id) per node
            for r, row in ev[2].items():
                self._sb(f"/sb/node/{r}/swell", min(1.0, max(0.0, float(row[1]))))
            if len(ev) > 3:
                self._sb("/sb/swell", min(1.0, max(0.0, float(ev[3]))))
            return
        if kind == "style":                             # only the group sends these
            self.nodes_mode, self.style = True, str(ev[2])
            self._send("/sb/style", [self.style])
            return
        if kind == "chord":                             # one-shot triggers: every one is sent, never rate-limited
            self._send("/sb/chord/change", [1])
            return
        if kind == "swap":                              # a new organism comes in (6 Dec)
            self._send(f"/sb/node/{ev[2]}/new", [1])
            return
        if kind == "onset":
            layer, vel = int(ev[2]), float(ev[3])
            if self.nodes_mode and layer in self.node_slots.get("accents", ()):
                self._send("/sb/accent", [round(min(1.0, max(0.0, vel)), 3)])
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
            self._send("/sonicbin/state", [float(ev[2])])
            if mirror:
                self._send("/sonicbin/chop/tension", [float(ev[2])])
        elif kind == "piece":
            self.nodes_mode, self.style = False, None       # until the new piece shows it is the group
            self.state["piece"] = [str(ev[2]), int(ev[3]), float(ev[4])]
            self._last_freq.clear()
            self._last_bits = None
            self._send("/sonicbin/piece", self.state["piece"])

    def _node_levels(self):
        """Each component's level from the layer meter (live: as the audio is made, ~a block ahead of the speakers)."""
        from ..nodes.console import meter
        m = getattr(self.engine, "layer_meter", None)
        if m is None:
            return
        for r, idx in self.node_slots.items():
            e = sum(float(m.level[i]) for i in idx) if idx else 0.0
            self._sb(f"/sb/node/{r}", round(meter(e), 3))

    def _resend_state(self, now):
        """Repeat piece / section / bits every few seconds so a TouchDesigner
        patch opened mid-performance picks up the current state."""
        for key in ("piece", "section", "bits"):
            v = self.state[key]
            if v is not None:
                self._push(now, ("raw", f"/sonicbin/{key}", v))
        if self.nodes_mode and self.style is not None:
            self._push(now, ("raw", "/sb/style", [self.style]))
