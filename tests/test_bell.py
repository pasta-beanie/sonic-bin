"""The bell's soft strike (5 Dec, the ambient world): attack and top_hz soften it; the defaults
leave the struck bell exactly as it was."""
import unittest

import numpy as np

from sonic_bin.dsp.pad import Bell

SR = 48000


def ring(**k):
    v = Bell(0, SR, None, 1, 1, 0, 0, 2000.0, SR, 0.5, decay=SR // 2, rng=np.random.default_rng(1), **k)
    out, buf, tmp = np.zeros(SR), np.zeros(8000), np.zeros(8000)
    for t0 in range(0, SR, 8000):
        v.render(buf, t0, 8000, tmp)
        out[t0:t0 + 8000] = buf
    return out


class SoftBell(unittest.TestCase):
    def test_defaults_unchanged(self):
        self.assertEqual(np.abs(ring() - ring(attack=0, top_hz=None)).max(), 0.0)

    def test_soft_strike_and_no_top(self):
        hard, soft = ring(), ring(attack=int(0.2 * SR), top_hz=3000.0)
        self.assertGreater(np.abs(hard[:480]).max(), 10 * np.abs(soft[:480]).max())   # first 10 ms: struck vs rising
        spec = np.abs(np.fft.rfft(soft[SR // 4:]))
        f = np.fft.rfftfreq(len(soft[SR // 4:]), 1 / SR)
        self.assertLess(spec[f > 3500].max(), 1e-3 * spec.max())                     # nothing left above 3 kHz


if __name__ == "__main__":
    unittest.main()
