"""The soft voices slow styles use (dsp/pad.py): same at any block size, bounded, clean edges,
the right pitch, and cheap enough to play live."""
import time
import unittest

import numpy as np

from sonic_bin.dsp.pad import Bell, Pad

SR = 48000


class _Layer:
    pass


def render(v, block):
    out, tmp = np.zeros(4096), np.zeros(4096)
    y = []
    for t0 in range(0, v.length, block):
        n = min(block, v.length - t0)
        v.render(out, t0, n, tmp)
        y.append(out[:n].copy())
    return np.concatenate(y)


def pad(**k):
    a = dict(wave="saw", attack=SR // 2, release=SR // 2, detune_cents=7.0, copies=3, bright=0.5,
             rng=np.random.default_rng(1))
    a.update(k)
    return Pad(0, 2 * SR, _Layer(), 1, 1, 0, 0, 220.0, SR, 0.3, **a)


class Voices(unittest.TestCase):
    def test_same_at_any_block_size(self):
        for make in (pad, lambda: Bell(0, 2 * SR, _Layer(), 1, 1, 0, 0, 440.0, SR, 0.3, 0, np.random.default_rng(1))):
            self.assertLess(np.abs(render(make(), 512) - render(make(), 97)).max(), 1e-9)

    def test_bounded_and_silent_at_both_ends(self):
        for w in ("saw", "triangle", "sine"):
            y = render(pad(wave=w), 512)
            self.assertLessEqual(np.abs(y).max(), 0.3 + 1e-9, w)
            self.assertLess(abs(y[0]), 1e-4)
            self.assertLess(abs(y[-1]), 1e-4)
        b = render(Bell(0, 2 * SR, _Layer(), 1, 1, 0, 0, 440.0, SR, 0.3, 0, None), 512)
        self.assertLessEqual(np.abs(b).max(), 0.3 + 1e-9)
        self.assertLess(abs(b[-1]), 1e-4)
        self.assertLess(np.abs(b[-SR // 4:]).max(), np.abs(b[:SR // 4]).max() / 4)   # it dies away

    def test_pitch_is_the_note(self):
        y = render(pad(wave="sine"), 512)
        f = np.fft.rfftfreq(len(y), 1 / SR)[np.argmax(np.abs(np.fft.rfft(y)))]
        self.assertAlmostEqual(f, 220.0, delta=1.0)

    def test_darker_has_less_top(self):
        def top(y):
            P = np.abs(np.fft.rfft(y)) ** 2
            f = np.fft.rfftfreq(len(y), 1 / SR)
            return P[f > 1000].sum() / P.sum()
        self.assertLess(top(render(pad(bright=0.0), 512)), top(render(pad(bright=1.0), 512)))

    def test_nothing_above_the_ceiling(self):
        v = Pad(0, SR, _Layer(), 1, 1, 0, 0, 3000.0, SR, 0.3, "saw", 100, 100, 9.0, 3, 1.0, None)
        self.assertTrue(np.all(v.mult * 3000.0 < 16000.0))

    def test_cheap_enough_for_live(self):
        """Twelve pads and twelve bells at once take well under half of a 512-sample block."""
        vs = [pad() for _ in range(12)] + [Bell(0, 2 * SR, _Layer(), 1, 1, 0, 0, 440.0, SR, 0.3, 0, None)
                                           for _ in range(12)]
        out, tmp = np.zeros(4096), np.zeros(4096)
        t = time.perf_counter()
        for k in range(50):
            for v in vs:
                v.render(out, k * 512, 512, tmp)
        per_block = (time.perf_counter() - t) / 50
        self.assertLess(per_block, 0.5 * 512 / SR)


if __name__ == "__main__":
    unittest.main()
