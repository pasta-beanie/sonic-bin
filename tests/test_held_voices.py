"""The ambient instrument's held voices (5 Dec): drone, evolving pad, field bed. Each holds until
released, swells on its level line, and is the same at any block size, with a swell and a release
landing mid-block; the reverb's high-pass and per-part sends leave a piece without parts as it was."""
import unittest

import numpy as np

from sonic_bin.dsp.drone import Drone
from sonic_bin.dsp.field import FieldBed
from sonic_bin.dsp.pad import Wash

SR = 48000


def make(kind):
    r = np.random.default_rng(1)
    if kind == "drone":
        return Drone(0, None, 1, 1, 55.0, SR, 0.5, attack=SR, warmth=0.5, drift_cents=8, drift_s=20, rng=r)
    if kind == "wash":
        return Wash(0, None, 0.7, 0.7, 220.0, SR, 0.3, attack=SR, copies=3, bright=0.4, lfo_s=10, lfo_depth=0.6, rng=r)
    buf = np.random.default_rng(2).normal(0, 0.1, (SR * 3, 2)).astype(np.float32)
    return FieldBed(0, None, 0.7, 0.7, buf, SR, 0.5, attack=SR, rng=r)


def run(kind, block, seconds=5):
    v = make(kind)
    v.level_to(SR + 123, 0.3, SR)
    v.release(3 * SR + 77, SR)
    if kind == "wash":
        v.bright_to(SR // 2 + 5, 0.9, SR)
    n = SR * seconds
    out, s1, s2 = np.zeros((n, 2)), np.zeros(8192), np.zeros(8192)
    for t0 in range(0, n, block):
        m = min(block, n - t0)
        if getattr(v, "stereo", False):
            v.render_stereo(out[t0:t0 + m], t0, m, 1.0, s1, s2)
        else:
            v.render(s1, t0, m, s2)
            out[t0:t0 + m, 0] += s1[:m]
    return out, v


class HeldVoices(unittest.TestCase):
    def test_same_at_any_block_size_and_released(self):
        for kind in ("drone", "wash", "field"):
            a, v = run(kind, 512)
            b, _ = run(kind, 97)
            self.assertLess(np.abs(a - b).max(), 1e-9, kind)
            self.assertEqual(v.length, 4 * SR + 77, kind)
            self.assertEqual(np.abs(a[v.length:]).max(), 0.0, kind)
            self.assertLess(np.abs(a[:8]).max(), 1e-3, kind)          # the attack starts from silence
            self.assertGreater(np.abs(a).max(), 0.01, kind)

    def test_swell_moves_the_level(self):
        a, _ = run("drone", 512)
        early = np.abs(a[int(0.9 * SR):SR, 0]).max()
        late = np.abs(a[int(2.5 * SR):int(2.6 * SR), 0]).max()
        self.assertAlmostEqual(late / early, 0.3, delta=0.05)


if __name__ == "__main__":
    unittest.main()


class Throb(unittest.TestCase):
    """The drone's throb (6 Dec): a pulse at its rate, dipping by its depth, on the engine's clock."""

    def render(self, throb, start=0, block=512, seconds=4):
        v = Drone(start, None, 1, 1, 55.0, SR, 0.5, attack=1, warmth=0.0, drift_cents=0, rng=np.random.default_rng(1),
                  throb=throb)
        n = SR * seconds
        out, s1, s2 = np.zeros(n), np.zeros(8192), np.zeros(8192)
        for t0 in range(0, n, block):
            m = min(block, n - t0)
            v.render(s1, t0, m, s2)
            out[t0:t0 + m] = s1[:m]
        return out

    def envelope(self, x):
        w = SR // 55                                    # one cycle of the 55 Hz tone
        return np.array([np.abs(x[i:i + w]).max() for i in range(0, len(x) - w, w)])

    def test_it_pulses_at_its_rate_and_dips_by_its_depth(self):
        e = self.envelope(self.render((1.0, 0.9)))
        self.assertAlmostEqual(e.min() / e.max(), 0.1, delta=0.03)
        x = e - e.mean()
        ac = np.correlate(x, x, "full")[len(x) - 1:]
        lag = np.argmax(ac[30:80]) + 30                  # in 55 Hz cycles: a pulse a second is 55
        self.assertAlmostEqual(lag, 55, delta=2)

    def test_none_is_the_drone_as_it_was_and_any_block_size_is_the_same(self):
        e = self.envelope(self.render(None))
        self.assertGreater(e.min() / e.max(), 0.99)
        self.assertLess(np.abs(self.render((0.9, 0.9), block=512) - self.render((0.9, 0.9), block=97)).max(), 1e-9)

    def test_two_drones_started_apart_throb_together(self):
        a = self.render((0.9, 0.9), start=0)
        b = self.render((0.9, 0.9), start=SR // 3)
        ea, eb = self.envelope(a), self.envelope(b)
        # b's own time t is engine time t + SR/3: its pulse is a's, a third of a second on
        shift = round(55 / 3)
        self.assertGreater(np.corrcoef(ea[shift:], eb[:-shift])[0, 1], 0.95)
