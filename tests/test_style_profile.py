import unittest

import numpy as np

from sonic_bin.ears.features import loudness
from sonic_bin.tools.style_profile import whole_lufs


class TestWholeLufs(unittest.TestCase):
    def test_chunked_matches_whole(self):
        """A track measured a minute at a time reads the same as measured in one piece."""
        sr = 8000
        rng = np.random.default_rng(1)
        t = np.arange(150 * sr) / sr
        x = rng.standard_normal((len(t), 2)) * 0.1 * (0.2 + np.abs(np.sin(2 * np.pi * t / 40)))[:, None]
        self.assertAlmostEqual(whole_lufs(x, sr), loudness(x, sr, sr // 10)["integrated"], places=6)


if __name__ == "__main__":
    unittest.main()
