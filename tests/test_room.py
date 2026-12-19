"""The room: the reverb behind the four nodes' space (engine/depth.py) dies away as it should."""
import unittest

import numpy as np

SR = 48000


class TestRoom(unittest.TestCase):
    def test_reverb_dies_away(self):
        from sonic_bin.dsp.reverb import FDNReverb
        for t60 in (0.5, 3.0, 12.0):
            r = FDNReverb(SR, t60)
            x = np.zeros((int(SR * (t60 + 1.5)), 2))
            x[0] = 1.0
            out = np.zeros_like(x)
            for s in range(0, len(x), 512):
                r.process(x[s:s + 512], out[s:s + 512])
            e = (out ** 2).sum(axis=1)
            early = e[int(0.05 * SR):int(0.15 * SR)].mean()
            late = e[int(t60 * SR):int((t60 + 0.1) * SR)].mean()
            self.assertTrue(np.isfinite(out).all())
            self.assertLess(10 * np.log10(late / early), -40.0)     # at least 40 dB down after T60

    def test_a_configured_pingpong_applies_from_the_start(self):
        # [depth] delay_pingpong = false used to be ignored until a style set a room: the echo crossed sides
        from sonic_bin.engine.depth import Depth
        n = 512
        for pingpong in (False, True):
            d = Depth(8000, n, {"delay_pingpong": pingpong, "delay_send": {"events": 1.0},
                                "reverb_send": {"events": 0.0}, "reverb_hpf_hz": 0.0})
            d.fade = 1.0
            right = 0.0
            for b in range(40):                       # a left-only click, then its echoes
                x = np.zeros((n, 2))
                if b == 0:
                    x[0, 0] = 1.0
                right = max(right, float(np.abs(d.process(x, 0, n, True, None).copy()[:, 1]).max()))
            self.assertEqual(right == 0.0, not pingpong)


if __name__ == "__main__":
    unittest.main()
