"""The group's key (5-6 Dec): where a new drone's root lands, so a key change never clashes.

A bred root may sit a quarter tone off the equal-tempered grid (on_grid moves it on); a new drone
plays in the key nearest its own that is a fourth or a fifth from the current one, or the same
(related_root), so for the crossfade the old root is a note of the new key.
"""
from __future__ import annotations

import math

KEY_STEPS = (0, 5, 7, -5, -7)    # a new drone moves the key by a fourth or a fifth, or not at all (6 Dec)
KEY_RANGE = (36.0, 74.0)         # roots stay in the population's range (36.7-73.4 Hz)


def on_grid(hz: float) -> float:
    """The nearest equal-tempered pitch (A = 55 Hz): a few bred roots sat a quarter tone off."""
    return 55.0 * 2.0 ** (round(12.0 * math.log2(hz / 55.0)) / 12.0)


def related_root(current: float, wanted: float) -> float:
    """The root a new drone plays on: its own (wanted) moved to the nearest of the current key, its
    fourth or its fifth (in any octave in KEY_RANGE). 5 Dec live session: "the switch in key causes
    disharmony during the transition": old and new keys overlapped for the 8 s crossfade (247 against
    233 Hz). A fourth or fifth away, the old root is a note of the new key."""
    cands = [current * 2.0 ** ((k + 12 * o) / 12.0) for k in KEY_STEPS for o in (-2, -1, 0, 1, 2)]
    cands = [c for c in cands if KEY_RANGE[0] <= c <= KEY_RANGE[1]] or [current]
    return min(cands, key=lambda c: abs(math.log2(c / wanted)))


def with_root(g: dict, root: float) -> dict:
    """A genome whose key root is root (a copy: genomes are shared)."""
    return {**g, "tuning": {**g.get("tuning", {}), "root_hz": round(float(root), 3)}}
