"""The finish stage (goal loop iter16): true-peak safe, its limiter reported, any loudness target."""
import unittest

import numpy as np

from sonic_bin.tools.safe_render import CEILING_DB, check, finish, true_peak_db

SR = 48000


def intersample(seconds=4.0, amp=0.9):
    """A tone at a quarter of the sample rate, 45 degrees off: every sample lands at 0.707 of the
    wave's height, so the true peak is 3 dB over the sample peak. Bursts, so a limiter has work."""
    t = np.arange(int(seconds * SR))
    x = amp * np.sin(2 * np.pi * t / 4 + np.pi / 4)
    env = 0.25 + 0.75 * (np.sin(2 * np.pi * t / SR * 0.5) > 0)
    return np.stack([x * env, x * env], axis=1)


def soft(seconds=10.0, seed=0):
    """Something music-like and quiet: low tones with slow swells, a few soft hits."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    x = sum(a * np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) for f, a in ((82, 0.1), (164, 0.05), (330, 0.03)))
    x = x * (0.6 + 0.4 * np.sin(2 * np.pi * 0.1 * t))
    for s in rng.integers(0, len(t) - SR, 6):
        x[s:s + SR] += 0.2 * np.exp(-np.arange(SR) / 3000) * np.sin(2 * np.pi * 660 * np.arange(SR) / SR)
    return np.stack([x, x * 0.9], axis=1)


class FinishStage(unittest.TestCase):
    def test_true_peak_reads_over_sample_peak(self):
        x = intersample()
        sample_db = 20 * np.log10(np.abs(x).max())
        self.assertGreater(true_peak_db(x), sample_db + 2.5)

    def test_finish_holds_the_true_peak_ceiling(self):
        y, rep = finish(intersample(), SR, -3.0, report=True)          # pushed hard into the ceiling
        self.assertLessEqual(true_peak_db(y), CEILING_DB + 1e-3)
        self.assertGreater(rep["gr_max_db"], 0.5)                       # it had work to do
        self.assertTrue(0 < rep["engaged"] <= 1)
        self.assertLessEqual(rep["gr_mean_db"], rep["gr_max_db"])

    def test_loudness_target_is_reached_and_checked(self):
        for target in (-15.0, -16.5, -18.8):
            y = finish(soft(), SR, target)
            c = check(y, SR, target)
            self.assertAlmostEqual(c["lufs"], target, delta=0.3)
            self.assertTrue(c["ok"]["loudness"] and c["ok"]["peak"], c)
        self.assertFalse(check(finish(soft(), SR, -18.8), SR)["ok"]["loudness"])   # off the default target

    def test_quiet_render_leaves_the_limiter_idle(self):
        y, rep = finish(soft(), SR, -24.0, report=True)
        self.assertEqual(rep["engaged"], 0.0)
        self.assertEqual(rep["gr_max_db"], 0.0)


if __name__ == "__main__":
    unittest.main()
