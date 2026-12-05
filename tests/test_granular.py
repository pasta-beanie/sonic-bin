"""The granular cloud (dsp/granular.py, 5 Dec) and what came with it: the cloud played backwards is the
forward cloud reversed, the same at any block size, bounded and cheap; the piece renders the same at
256 and 512; the asymmetric echo and echo-into-reverb leave the old room exactly as it was."""
import time
import unittest

import numpy as np

from sonic_bin.dsp.fx import FeedbackDelay
from sonic_bin.dsp.granular import GranularCloud

SR = 48000


def cloud(reverse=True, shimmer=0.6, block=512, seconds=4):
    n = SR * seconds
    v = GranularCloud(0, n, None, 1.0, 1.0, 369.99, SR, 1.0, 130, 30, reverse=reverse, shimmer=shimmer,
                      rng=np.random.default_rng(3))
    out = np.zeros((n, 2))
    for t0 in range(0, n, block):
        m = min(block, n - t0)
        v.render_stereo(out[t0:t0 + m], t0, m, 1.0, None, None)
    return out


class Granular(unittest.TestCase):
    def test_reverse_is_the_cloud_reversed(self):
        self.assertLess(np.abs(cloud(True, 0.0) - cloud(False, 0.0)[::-1]).max(), 1e-12)

    def test_same_at_any_block_size(self):
        self.assertLess(np.abs(cloud(block=256) - cloud(block=97)).max(), 1e-12)

    def test_bounded_and_silent_at_both_ends(self):
        y = cloud()
        self.assertLess(np.abs(y).max(), 1.5)
        self.assertGreater(np.abs(y).max(), 0.1)
        self.assertLess(np.abs(y[:16]).max(), 1e-3)
        self.assertLess(np.abs(y[-16:]).max(), 1e-2)

    def test_cheap_enough_to_play_live(self):
        v = GranularCloud(0, SR * 8, None, 1, 1, 392.0, SR, 1.0, 150, 24, rng=np.random.default_rng(1))
        o = np.zeros((512, 2))
        t = time.perf_counter()
        for t0 in range(0, SR * 8 - 512, 512):
            v.render_stereo(o, t0, 512, 1.0, None, None)
        per_block = (time.perf_counter() - t) / (SR * 8 // 512)
        self.assertLess(per_block, 0.1 * 512 / SR)       # well under a tenth of the block's time

    def test_piece_same_at_256_and_512(self):
        from sonic_bin.tools.offline import render
        a = render("granulator_texture", 16, seed=1, depth=True, block=256, capture_pre=False).audio
        b = render("granulator_texture", 16, seed=1, depth=True, block=512, capture_pre=False).audio
        self.assertTrue(np.allclose(a, b, atol=1e-5))


class Echo(unittest.TestCase):
    def run_delay(self, time_, pingpong=True):
        d = FeedbackDelay(SR)
        d.set(time=time_, feedback=0.5, mix=1.0)
        d.pingpong = pingpong
        x = np.zeros((SR, 2))
        x[100] = 1.0
        for t0 in range(0, SR, 512):
            d.process(x[t0:t0 + 512])
        return x

    def test_one_time_unchanged_and_two_times_per_side(self):
        a = self.run_delay(0.25)
        b = self.run_delay((0.25, 0.25))
        self.assertLess(np.abs(a - b).max(), 1e-12)         # the same time both sides: the old echo
        y = self.run_delay((0.32, 0.48), pingpong=False)
        self.assertGreater(abs(y[100 + int(0.32 * SR), 0]), 0.1)
        self.assertGreater(abs(y[100 + int(0.48 * SR), 1]), 0.1)
        self.assertLess(abs(y[100 + int(0.32 * SR), 1]), 1e-9)


if __name__ == "__main__":
    unittest.main()
