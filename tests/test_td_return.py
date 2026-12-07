"""The picture's way back into the four nodes (Group._picture), with synthetic pictures (7 Dec day
session; no TouchDesigner): a ramp, a step, silence, extreme and broken values. Polarity: a busy
picture brings the accents more often (x2 at most), a still one less (x0.5); no picture or no
weight leaves them as bred (x1)."""
import math
import types
import unittest

from sonic_bin.nodes.group import Group


def group_with(pictures):
    """A Group with only what _picture reads: p.picture() returning each of `pictures` in turn."""
    g = Group.__new__(Group)
    it = iter(pictures)
    g.p = types.SimpleNamespace(picture=lambda: next(it))
    g.sc = types.SimpleNamespace(activity=1.0)
    g.motion = {}
    out = []
    for _ in pictures:
        g._picture()
        out.append(g.sc.activity)
    return out


class TestPictureReturn(unittest.TestCase):
    def test_polarity_ramp(self):
        ramp = [{"motion": i / 59, "weight": 1.0} for i in range(60)]
        a = group_with(ramp)
        self.assertLess(a[5], 1.0)                      # a still picture: calmer
        self.assertGreater(a[-1], 1.6)                  # a busy one: busier
        self.assertTrue(all(y >= x - 1e-9 for x, y in zip(a[10:], a[11:])))

    def test_step_latency_and_limit(self):
        a = group_with([{"motion": 1.0, "weight": 1.0}] * 40)
        n90 = next(i for i, x in enumerate(a) if x >= 1.0 + 0.9 * (2.0 - 1.0))
        self.assertTrue(8 <= n90 <= 12, n90)          # ~10 steps of the clock (s): it glides, it doesn't jump
        self.assertLessEqual(max(a), 2.0)

    def test_silence_and_zero_weight_return_to_bred(self):
        a = group_with([{"motion": 1.0, "weight": 1.0}] * 20 + [None] * 40)
        self.assertAlmostEqual(a[-1], 1.0, places=2)
        b = group_with([{"motion": 1.0, "weight": 0.0}] * 30)
        self.assertTrue(all(abs(x - 1.0) < 1e-12 for x in b))

    def test_extreme_and_broken_values_stay_bounded(self):
        bad = [{"motion": 50.0, "weight": 9.0}, {"motion": -3.0, "weight": 1.0}, {"motion": float("nan"), "weight": 1.0},
               {"motion": 0.7, "weight": float("nan")}] * 10
        a = group_with(bad)
        self.assertTrue(all(math.isfinite(x) and 0.5 - 1e-9 <= x <= 2.0 + 1e-9 for x in a), a)


if __name__ == "__main__":
    unittest.main()
