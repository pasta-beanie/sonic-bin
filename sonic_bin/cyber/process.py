"""The live control loop runs in its own process (its own Python, so it can never
hold up the audio thread).

Engine process                                     Control process
  audio thread writes master + layer rings  ──shm──>  reads them, computes each tick
  CyberLink thread:  new controller / Z / X  ──────>  (same Cyber code as offline)
                     results, events, state  <──────
The engine applies each result at its exact sample (tick time + 200 ms), as
offline, so live and offline stay identical. Offline renders run the same Cyber
code inline and never start this process.
"""
from __future__ import annotations

import logging
import multiprocessing as mp
import os
import queue
import threading
import time

import numpy as np

from .regulator import RING

log = logging.getLogger("sonic-bin")
MAX_LAYERS = 16
HDR = 8


def _layout(shm):
    hdr = np.ndarray((HDR,), np.int64, shm.buf, 0)
    master = np.ndarray((RING,), np.float32, shm.buf, HDR * 8)
    layers = np.ndarray((MAX_LAYERS, RING), np.float32, shm.buf, HDR * 8 + RING * 4)
    return master, layers, hdr


def _size():
    return HDR * 8 + RING * 4 * (1 + MAX_LAYERS)


class _Collect:
    def __init__(self):
        self.items = []

    def emit(self, ev):
        self.items.append(ev)


def worker_main(shm_name, inq, outq):
    """Control process: one Cyber controller at a time, ticks computed from shared memory."""
    from multiprocessing import shared_memory
    from .regulator import Cyber
    try:
        shm = shared_memory.SharedMemory(name=shm_name, create=False, track=False)
    except TypeError:
        shm = shared_memory.SharedMemory(name=shm_name, create=False)
    master, layers, hdr = _layout(shm)
    cy, coll = None, _Collect()
    parent = os.getppid()
    outq.put(("ready", 0, None, None, None))
    while True:
        try:
            while True:
                msg = inq.get_nowait()
                if msg[0] == "quit":
                    return
                if msg[0] == "new":
                    _, gen, spec, sr, seed, names, start, values = msg
                    coll = _Collect()
                    cy = Cyber(spec, sr, seed, names, start, events=coll, rings=(master, layers, hdr), gen=gen)
                    cy.remote = True
                    for k, v in values.items():
                        if k in cy.bank.specs:
                            cy.bank.value[k] = cy.bank.target[k] = v
                elif msg[0] == "none":
                    cy = None
                elif msg[0] == "cmd" and cy is not None and msg[1] == cy.gen:
                    cy.cmds.append((msg[2], msg[3]))
        except queue.Empty:
            pass
        if cy is not None and int(hdr[0]) == cy.gen and cy.due():
            res = cy.compute_next()
            st = None
            if res.k % 2 == 0:
                st = {"gui": cy.gui_state(), "full": cy.state()}
            outq.put(("res", cy.gen, res, coll.items, st))
            coll.items = []
            cy.events = coll
        else:
            time.sleep(0.003)
            if os.name != "nt" and os.getppid() != parent:
                return


class CyberLink:
    """Engine-process side: shared memory, the control process, and a light courier thread."""

    def __init__(self, engine):
        from multiprocessing import shared_memory
        self.engine = engine
        name = f"sonicbin_cy_{os.getpid()}"
        try:
            old = shared_memory.SharedMemory(name=name, create=False)
            old.close()
            old.unlink()
        except FileNotFoundError:
            pass
        self.shm = shared_memory.SharedMemory(name=name, create=True, size=_size())
        self.rings = _layout(self.shm)
        self.rings[2][:] = 0
        ctx = mp.get_context("spawn")
        self.inq, self.outq = ctx.Queue(), ctx.Queue()
        self.proc = ctx.Process(target=worker_main, args=(name, self.inq, self.outq), name="sonic-bin-cyber", daemon=True)
        self._run = True
        self._sent = None
        self.thread = threading.Thread(target=self._courier, name="cyber-link", daemon=True)
        engine.cyber_rings = self.rings        # engine gives these to every new controller

    def start(self, timeout: float = 10.0):
        """Start the control process and wait until it is listening (before the music starts)."""
        self.proc.start()
        try:
            msg = self.outq.get(timeout=timeout)
            if msg[0] != "ready":
                raise RuntimeError(f"unexpected first message {msg[0]!r}")
        except queue.Empty:
            raise RuntimeError("the control process did not start in time")
        self.thread.start()

    def _courier(self):
        e = self.engine
        while self._run:
            c = e.cyber
            if c is not self._sent:
                if c is None:
                    self.inq.put(("none",))
                else:
                    self.inq.put(("new", c.gen, c.spec, c.sr, c._seed, c.layer_names, c.start, dict(c.bank.value)))
                self._sent = c
            if c is not None:
                while c.cmds:
                    sample, op = c.cmds.popleft()
                    self.inq.put(("cmd", c.gen, sample, op))
            try:
                for _ in range(200):
                    kind, gen, res, events, st = self.outq.get_nowait()
                    c = e.cyber
                    if c is None or gen != c.gen:
                        continue
                    c.results.append(res)
                    for ev in events:
                        e.events.emit(ev)
                    if st is not None:
                        c.remote_state = st
            except queue.Empty:
                pass
            time.sleep(0.003)

    def stop(self):
        self._run = False
        try:
            self.inq.put(("quit",))
        except Exception:
            pass
        self.proc.join(timeout=1.0)
        if self.proc.is_alive():
            self.proc.terminate()
        self.engine.cyber_rings = None
        self.rings = None
        for q in (self.inq, self.outq):
            q.cancel_join_thread()
            q.close()
        try:
            self.shm.close()
            self.shm.unlink()
        except Exception:
            pass
