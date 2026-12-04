"""Ears live tap: lets an analysis process see exactly what the running engine plays.

Audio: the engine copies each finished output block into a shared-memory ring
(the last RING_SECONDS of stereo float32). Writing is two numpy slice copies per
block inside the callback; the reader is another process and never touches the
audio thread.

State: a tiny local TCP server (a thread in the engine's main process) answers
JSON requests: the current engine state (piece, seed, tempo, section, layers,
the piece's parameters...) and the events fired since a given engine sample.

Discovery: the running engine writes ears/live.json with the shared-memory name
and the server port.

Ring header (int64): [magic, sr, capacity, frames_written, frame0_engine_time,
                      bus_latency, pid, reserved]
frames_written counts every frame ever written; frame f (0 <= f < frames_written)
lives at ring index f % capacity and is the engine's output for engine time
frame0_engine_time + f (a constant offset, so readers can never catch it half
updated). An event scheduled at engine sample s is heard at output time
s + bus_latency.
"""
from __future__ import annotations

import itertools
import json
import os
import socket
import socketserver
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

from ..config import ROOT

MAGIC = 0x534F4E4943424E31        # "SONICBN1"
HEADER = 8
RING_SECONDS = 60
EARS_DIR = ROOT / "ears"
LIVE_FILE = EARS_DIR / "live.json"
EVENTS_CHUNK = 2000                # events per answer when a listen fetches its events (IDEAS 38)
EVENTS_CHUNK_MAX = 20000


# --- writer (inside the engine process) ---------------------------------------
class RingWriter:
    def __init__(self, sr: int, latency: int, seconds: int = RING_SECONDS):
        from multiprocessing import shared_memory
        self.capacity = int(sr * seconds)
        size = HEADER * 8 + self.capacity * 2 * 4
        name = f"sonicbin_{os.getpid()}"
        try:                                   # leftover from a crashed run with the same pid
            old = shared_memory.SharedMemory(name=name, create=False)
            old.close()
            old.unlink()
        except FileNotFoundError:
            pass
        self.shm = shared_memory.SharedMemory(name=name, create=True, size=size)
        self.name = name
        self.hdr = np.ndarray((HEADER,), np.int64, self.shm.buf, 0)
        self.ring = np.ndarray((self.capacity, 2), np.float32, self.shm.buf, HEADER * 8)
        self.hdr[:] = [MAGIC, sr, self.capacity, 0, 0, latency, os.getpid(), 0]
        self.written = 0

    def write(self, out: np.ndarray, engine_end: int) -> None:
        """Called from the audio callback after the bus: copy the block, then bump counters."""
        n = out.shape[0]
        cap = self.capacity
        w = self.written % cap
        a = min(n, cap - w)
        self.ring[w:w + a] = out[:a]
        if n > a:
            self.ring[:n - a] = out[a:]
        self.written += n
        if self.written == n:                 # first block: fix frame 0's engine time once
            self.hdr[4] = engine_end - n
        self.hdr[3] = self.written            # last: a reader seeing this count sees the data

    def close(self):
        """Only call after the engine stopped writing (LiveTap.stop detaches it first)."""
        self.hdr = self.ring = None           # drop the views, or the memory cannot be released
        try:
            self.shm.close()
        except Exception:
            pass
        try:
            self.shm.unlink()
        except Exception:
            pass


def engine_state(engine, extra: dict | None = None) -> dict:
    """A JSON-able picture of what the engine is doing right now."""
    p = engine.piece
    st = {
        "time": time.time(),
        "engine_pos": int(engine.pos),
        "sr": engine.sr,
        "bus_latency": engine.latency,
        "playing": bool(engine.playing),
        "panicking": bool(engine.panicking),
        "muted_safety": bool(engine.bus.muted),
        "mutes": sorted(engine.mutes),
        "solo": sorted(engine.solo),
        "bits": engine.bits,
        "bar": engine.cur_bar,
        "step": engine.cur_step,
        "piece": None,
    }
    if p is not None:
        st["piece"] = {
            "name": p.name,
            "seed": p.seed,
            "bpm": engine.transport.bpm if engine.transport else p.bpm,
            "steps_per_bar": p.steps_per_bar,
            "layers": [l.name for l in p.layers],
            "sections": [list(s) for s in p.sections],
            "section": (engine.sec_idx, p.sections[engine.sec_idx][0]) if p.sections else None,
            "params": piece_params(p.module),
        }
    if getattr(engine, "cyber", None) is not None:
        st["cyber"] = engine.cyber.state()
    if extra:
        st.update(extra)
    return st


def piece_params(module) -> dict:
    """The tweakable UPPERCASE constants at the top of a piece file."""
    out = {}
    for k, v in vars(module).items():
        if k.isupper() and not k.startswith("_") and k not in ("EXPECT",):
            try:
                json.dumps(v)
                out[k] = v
            except TypeError:
                pass
    return out


class EventRecorder:
    """EventPump raw listener: keeps the last few minutes of engine events (engine samples).
    Every event has a number (the count of events before it), so a reader can fetch them in
    chunks (IDEAS 38: one 5-minute answer held the interpreter for 135 ms)."""

    def __init__(self, maxlen: int = 400_000):
        self.events: deque = deque(maxlen=maxlen)
        self.total = 0                         # events ever recorded; the oldest kept is number total - len

    def __call__(self, ev: tuple):
        self.events.append(ev)
        self.total += 1

    def since(self, sample: int) -> list:
        return [list(e) for e in list(self.events) if e[0] >= sample]

    def chunk(self, sample: int, start: int | None, until: int | None, limit: int, slack: int) -> dict:
        """At most `limit` events at or after `sample`: from event number `start` (None: the first
        that can be, found by halving, `slack` samples early because events arrive almost in time
        order) up to number `until` (None: the newest now). {"events", "next", "until", "more"}"""
        ev = self.events
        n = len(ev)
        first = self.total - n
        until = self.total if until is None else min(int(until), self.total)
        if start is None:
            lo, hi = 0, n
            while lo < hi:                     # the first kept event at or after sample - slack
                mid = (lo + hi) // 2
                if ev[mid][0] < sample - slack:
                    lo = mid + 1
                else:
                    hi = mid
            start = first + lo
        i0 = max(0, int(start) - first)
        i1 = min(n, i0 + int(limit), until - first)
        out = [list(e) for e in itertools.islice(ev, i0, max(i0, i1)) if e[0] >= sample]
        nxt = first + max(i0, i1)
        return {"events": out, "next": nxt, "until": until, "more": nxt < until}


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        srv = self.server
        for line in self.rfile:
            try:
                req = json.loads(line)
                cmd = req.get("cmd")
                if cmd == "state":
                    resp = engine_state(srv.engine, srv.extra())
                elif cmd == "events" and req.get("limit"):   # in chunks (IDEAS 38)
                    resp = srv.recorder.chunk(int(req.get("since", 0)), req.get("start"), req.get("until"),
                                              min(int(req["limit"]), EVENTS_CHUNK_MAX), 2 * int(srv.engine.sr))
                elif cmd == "events":
                    resp = {"events": srv.recorder.since(int(req.get("since", 0)))}
                else:
                    resp = {"error": f"unknown command {cmd!r}"}
            except Exception as ex:
                resp = {"error": str(ex)}
            self.wfile.write((json.dumps(resp) + "\n").encode())
            self.wfile.flush()


class StateServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, engine, recorder: EventRecorder, extra=lambda: {}):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.engine, self.recorder, self.extra = engine, recorder, extra
        self.thread = threading.Thread(target=self.serve_forever, name="ears-server", daemon=True)

    @property
    def port(self) -> int:
        return self.server_address[1]

    def start(self):
        self.thread.start()


class LiveTap:
    """Everything the engine process does for Ears: ring + recorder + server + discovery file."""

    def __init__(self, engine, extra=lambda: {}):
        self.engine = engine
        self.ring = RingWriter(engine.sr, engine.latency)
        self.recorder = EventRecorder()
        self.server = StateServer(engine, self.recorder, extra)

    def start(self, pump=None):
        self.engine.ears_tap = self.ring
        if pump is not None:
            pump.raw_listeners.append(self.recorder)
        self.server.start()
        EARS_DIR.mkdir(exist_ok=True)
        LIVE_FILE.write_text(json.dumps({"shm": self.ring.name, "port": self.server.port, "pid": os.getpid(),
                                         "sr": self.engine.sr, "capacity": self.ring.capacity}))

    def stop(self):
        self.engine.ears_tap = None           # the callback stops writing from its next block
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass
        time.sleep(0.1)                       # let any block already in progress finish
        self.ring.close()
        try:
            if json.loads(LIVE_FILE.read_text()).get("pid") == os.getpid():
                LIVE_FILE.unlink()
        except Exception:
            pass


# --- reader (in the Ears process) -----------------------------------------------
class LiveClient:
    def __init__(self):
        if not LIVE_FILE.exists():
            raise RuntimeError("sonic-bin is not running (no ears/live.json). Start it with: python3 run.py")
        info = json.loads(LIVE_FILE.read_text())
        try:
            os.kill(info["pid"], 0)
        except OSError:
            raise RuntimeError("ears/live.json is stale: the sonic-bin that wrote it is no longer running")
        from multiprocessing import shared_memory
        try:
            self.shm = shared_memory.SharedMemory(name=info["shm"], create=False, track=False)
        except TypeError:                     # Python < 3.13 has no `track`
            self.shm = shared_memory.SharedMemory(name=info["shm"], create=False)
        self.hdr = np.ndarray((HEADER,), np.int64, self.shm.buf, 0)
        if int(self.hdr[0]) != MAGIC:
            raise RuntimeError("shared memory does not look like a sonic-bin ears ring")
        self.capacity = int(self.hdr[2])
        self.ring = np.ndarray((self.capacity, 2), np.float32, self.shm.buf, HEADER * 8)
        self.sr = int(self.hdr[1])
        self.latency = int(self.hdr[5])
        self.port = info["port"]
        self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.f = self.sock.makefile("rwb")

    def request(self, **req) -> dict:
        self.f.write((json.dumps(req) + "\n").encode())
        self.f.flush()
        return json.loads(self.f.readline())

    def counters(self) -> tuple[int, int]:
        """(frames_written, engine output time of the next frame to be written)"""
        w = int(self.hdr[3])
        return w, int(self.hdr[4]) + w

    def read(self, f0: int, f1: int) -> np.ndarray:
        """Frames [f0, f1) (absolute frame counts). Raises if already overwritten."""
        w, _ = self.counters()
        if f1 > w:
            raise ValueError("frames not written yet")
        if w - f0 > self.capacity:
            raise ValueError("frames already overwritten (read more often)")
        n = f1 - f0
        out = np.empty((n, 2), np.float32)
        i = f0 % self.capacity
        a = min(n, self.capacity - i)
        out[:a] = self.ring[i:i + a]
        if n > a:
            out[a:] = self.ring[:n - a]
        if int(self.hdr[3]) - f0 > self.capacity:      # overwritten while copying
            raise ValueError("frames overwritten while reading")
        return out

    def close(self):
        try:
            self.f.close()
            self.sock.close()
        except Exception:
            pass
        self.hdr = self.ring = None
        try:
            self.shm.close()
        except Exception:
            pass
