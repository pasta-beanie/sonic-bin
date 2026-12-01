"""Sample-accurate transport.

All musical time is derived from the audio sample counter. A Grid divides a bar
into N equal ticks; tick k of a grid lands on an exact integer sample computed
from the grid's anchor (never accumulated, so there is no drift). Several grids
over the same bar give polyrhythms; patterns of different lengths on one grid
give polymeters.
"""
from __future__ import annotations


class Grid:
    __slots__ = ("name", "div", "origin", "anchor", "tick_len", "next", "order")

    def __init__(self, name: str, div: int, origin: int, bar_len: float, order: int):
        self.name = name
        self.div = int(div)            # ticks per bar
        self.order = order             # tie-break when two grids tick on the same sample
        self.origin = int(origin)      # sample at which tick `anchor` falls
        self.anchor = 0
        self.tick_len = bar_len / self.div
        self.next = 0                  # index of the next tick to fire

    def sample_of(self, k: int) -> int:
        return self.origin + int(round((k - self.anchor) * self.tick_len))

    def next_sample(self) -> int:
        return self.sample_of(self.next)

    def rebase(self, bar_index: int, bar_sample: int, bar_len: float) -> None:
        """Re-anchor on a bar boundary (used when tempo changes)."""
        self.anchor = bar_index * self.div
        self.origin = int(bar_sample)
        self.tick_len = bar_len / self.div
        self.next = self.anchor


class Transport:
    """BPM + bar structure + a set of grids. Grid 0 is the main step grid."""

    def __init__(self, sr: int, bpm: float, steps_per_bar: int = 16,
                 beats_per_bar: int = 4, origin: int = 0, extra_grids: dict | None = None):
        self.sr = sr
        self.bpm = float(bpm)
        self.steps_per_bar = int(steps_per_bar)
        self.beats_per_bar = int(beats_per_bar)
        self.origin = int(origin)
        bl = self.bar_len
        self.grids = [Grid("step", self.steps_per_bar, origin, bl, 0)]
        for i, (name, div) in enumerate((extra_grids or {}).items()):
            self.grids.append(Grid(name, div, origin, bl, i + 1))

    @property
    def bar_len(self) -> float:
        return self.sr * 60.0 * self.beats_per_bar / self.bpm

    @property
    def step_len(self) -> float:
        return self.bar_len / self.steps_per_bar

    @property
    def main(self) -> Grid:
        return self.grids[0]

    def set_bpm(self, bpm: float, bar_index: int, bar_sample: int) -> None:
        self.bpm = float(bpm)
        bl = self.bar_len
        for g in self.grids:
            g.rebase(bar_index, bar_sample, bl)

    def earliest(self, end: int):
        """Return the grid with the earliest pending tick before `end`, or None."""
        best = None
        best_s = end
        for g in self.grids:
            s = g.next_sample()
            if s < best_s:
                best, best_s = g, s
        return best
