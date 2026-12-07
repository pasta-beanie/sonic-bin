"""The drone making room in the texture (Group._couple, 7 Dec day session): off by default and at
amount 0; bounded by the floor; faster to respond than to let go; from the bred density each bar
(never cumulative); silence and a missing reading are no pressure."""
import math
import types
import unittest

import numpy as np

from sonic_bin.nodes.group import BPM, STEPS_PER_BAR, Group
from sonic_bin.styles.base import Couple

SR = 48000
BAR_N = STEPS_PER_BAR * SR * 60.0 / BPM


def group(couple, energies_db):
    """A Group with only what _couple reads; the drone's layer reads each of energies_db (None: no reading)."""
    g = Group.__new__(Group)
    it = iter(energies_db)

    def energy():
        e = next(it)
        if e is None:
            return None
        arr = np.zeros(8)
        arr[0] = 10 ** (e / 10) * BAR_N
        return arr
    g.p = types.SimpleNamespace(sr=SR, now=0, layer_energy=energy)
    g.style = types.SimpleNamespace(couple=couple)
    g.slot_index = {"drone": 0}
    tex = types.SimpleNamespace(density_scale=1.0)
    g.seats = {"drone": types.SimpleNamespace(playing=True), "texture": types.SimpleNamespace(node=types.SimpleNamespace(part=tex))}
    g.couple, g.couple_log = {"strength": 0.0, "scale": 1.0}, []
    out = []
    for _ in energies_db:
        g._couple()
        out.append(tex.density_scale)
    return out, g


C = Couple(amount=0.2, floor=0.3, lo_db=-40.0, hi_db=-30.0, attack_s=6.0, release_s=16.0)


class TestCouple(unittest.TestCase):
    def test_off_is_exactly_bred(self):
        a, _ = group(None, [-20.0] * 10)
        b, _ = group(Couple(amount=0.0), [-20.0] * 10)
        self.assertTrue(all(x == 1.0 for x in a + b))

    def test_bounded_and_not_cumulative(self):
        a, _ = group(C, [-10.0] * 60)                  # louder than its loud: strength 1
        self.assertAlmostEqual(min(a), 0.8, places=3)   # 1 - 0.2, from the bred density, however long
        big, _ = group(Couple(amount=0.95, floor=0.3, lo_db=-40, hi_db=-30), [-10.0] * 60)
        self.assertAlmostEqual(min(big), 0.3, places=3)  # never under the floor

    def test_attack_faster_than_release_and_recovers(self):
        a, g = group(C, [-25.0] * 10 + [-60.0] * 20)
        drop = next(i for i, x in enumerate(a) if x <= 1 - 0.9 * 0.2)
        back = next(i for i, x in enumerate(a[10:]) if x >= 1 - 0.1 * 0.2)
        self.assertLess(drop, back)
        self.assertGreater(a[-1], 0.99)

    def test_missing_reading_is_no_pressure(self):
        a, _ = group(C, [None] * 10)
        self.assertTrue(all(x == 1.0 for x in a))
        self.assertTrue(all(math.isfinite(x) for x in a))


if __name__ == "__main__":
    unittest.main()
