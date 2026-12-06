"""Ears' loudness-weighted measures (sonic_bin/ears/psycho.py) on known signals."""
import unittest

import numpy as np
from scipy.signal import butter, sosfilt

from sonic_bin.ears.psycho import analyse

SR = 48000


def at(x, dbfs):
    return x / np.sqrt(np.mean(x ** 2)) * 10 ** (dbfs / 20)


class TestPsycho(unittest.TestCase):
    t = np.arange(SR * 8) / SR

    def test_reference_sharpness_is_about_one_acum(self):
        nb = sosfilt(butter(4, [920, 1080], "bandpass", fs=SR, output="sos"), np.random.default_rng(0).standard_normal(len(self.t)))
        self.assertAlmostEqual(analyse(at(nb, -40), SR)["sharpness_median"], 1.0, delta=0.15)

    def test_higher_tone_is_sharper(self):
        s = [analyse(at(np.sin(2 * np.pi * f * self.t), -30), SR)["sharpness_median"] for f in (200, 1000, 3000, 6000)]
        self.assertEqual(s, sorted(s))

    def test_wobble_is_worst_near_four_a_second(self):
        base = np.sin(2 * np.pi * 3000 * self.t)
        fl = {fm: analyse(at(base * (1 + 0.9 * np.sin(2 * np.pi * fm * self.t)), -30), SR)["fluctuation"] for fm in (1, 4, 16)}
        self.assertGreater(fl[4], fl[1])
        self.assertGreater(fl[4], fl[16])
        self.assertLess(analyse(at(base, -30), SR)["fluctuation"], 0.05)

    def test_a_three_kilohertz_tone_fills_the_sensitive_band(self):
        low = analyse(at(np.sin(2 * np.pi * 200 * self.t), -25), SR)["high_loudness_share"]
        high = analyse(at(np.sin(2 * np.pi * 200 * self.t), -25) + at(np.sin(2 * np.pi * 3200 * self.t), -40), SR)["high_loudness_share"]
        self.assertLess(low, 0.02)
        self.assertGreater(high, 0.1)


if __name__ == "__main__":
    unittest.main()
