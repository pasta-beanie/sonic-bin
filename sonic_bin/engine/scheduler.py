"""Thread boundaries.

CommandQueue: control/GUI threads -> audio thread. collections.deque append and
popleft are atomic in CPython, so neither side ever takes a lock.

EventLog: audio thread -> OSC/GUI/analysis. Every musical event is stamped with
the exact engine sample it was scheduled for.
"""
from __future__ import annotations

from collections import deque


class CommandQueue:
    def __init__(self):
        self._q: deque = deque()

    def push(self, *cmd) -> None:
        self._q.append(cmd)

    def drain(self):
        q = self._q
        while q:
            yield q.popleft()


class EventLog:
    """Events are tuples: (sample, kind, *args).

    kinds: onset(layer, velocity, layer_name, voice_kind, length_samples), freq(layer, hz),
           step(step, bar), section(index, name), bits(str), cut(on),
           piece(name, seed, bpm)
    """

    def __init__(self, maxlen: int | None = 200_000):
        self._q: deque = deque(maxlen=maxlen)

    def emit(self, ev: tuple) -> None:
        self._q.append(ev)

    def drain(self):
        q = self._q
        while q:
            yield q.popleft()

    def __len__(self):
        return len(self._q)
