"""The listener's volume (the ambient page's slider): a master gain on the heard bus, clamped to 0-1
so it can only turn the sound down, ramped so a change never clicks, and placed before the
limiter and the -1 dBFS ceiling so nothing it does can get past them."""
import math
import unittest

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.engine.bus import Bus
from sonic_bin.tools.offline import render
from tests.test_engine import CEIL, SR, inst, piece


def bus():
    b = Bus(SR, 4096, defaults()["safety"])
    b.master = 1.0                                   # past the startup fade: the volume alone shapes level
    return b


def run(b, x, block=512):
    out = []
    for i in range(0, len(x), block):
        out.append(b.process(x[i:i + block], i).copy())
    return np.concatenate(out)


def sine(seconds, amp, hz=440.0):
    t = np.arange(int(seconds * SR)) / SR
    s = amp * np.sin(2 * math.pi * hz * t)
    return np.stack([s, s], axis=1)


class TestVolumeClamp(unittest.TestCase):
    def test_volume_is_clamped_to_0_1(self):
        b = bus()
        b.set_volume(2.5)
        self.assertEqual(b.volume_target, 1.0)       # never louder than made
        b.set_volume(-3)
        self.assertEqual(b.volume_target, 0.0)
        b.set_volume(0.4)
        self.assertEqual(b.volume_target, 0.4)

    def test_not_a_number_is_ignored(self):
        b = bus()
        b.set_volume(0.5)
        for bad in (float("nan"), float("inf"), float("-inf"), None, "loud"):
            b.set_volume(bad)
            self.assertEqual(b.volume_target, 0.5)

    def test_volume_only_turns_down(self):
        x = sine(0.5, 0.3)
        full = run(bus(), x)
        b = bus()
        b.set_volume(5.0)                            # asked for more: still as made
        self.assertTrue(np.allclose(run(b, x), full))
        b = bus()
        b.set_volume(0.5)
        b.volume = 0.5                               # already there: no ramp
        half = run(b, x)
        self.assertTrue(np.allclose(half, 0.5 * full, atol=1e-9))


class TestVolumeCeiling(unittest.TestCase):
    def test_the_ceiling_holds_at_full_volume_and_while_ramping(self):
        x = sine(1.0, 3.0)                           # +9.5 dBFS: the limiter's job
        b = bus()
        y = run(b, x[:SR // 2])
        b.set_volume(0.0)
        y = np.concatenate([y, run(b, x[SR // 2:])])
        b.set_volume(1.0)
        y = np.concatenate([y, run(b, x)])
        self.assertLessEqual(float(np.max(np.abs(y))), CEIL + 1e-9)
        self.assertFalse(b.muted)

    def test_the_ceiling_holds_in_a_render_with_volume_commands(self):
        loud = piece(lambda p: p.blip("a", 200, ms=100, amp=3.0, pan=0) if p.step_in_bar % 2 == 0 else None)
        r = render(inst(loud), 3.0, commands=[(0.7, ("volume", 1.0)), (1.2, ("volume", 0.2)),
                                              (2.0, ("volume", 7.0))])
        self.assertLessEqual(float(np.max(np.abs(r.audio))), CEIL + 1e-6)
        self.assertEqual(r.engine.bus.volume_target, 1.0)        # 7.0 clamped


class TestVolumeRamp(unittest.TestCase):
    def test_a_change_ramps_without_a_click(self):
        b = bus()
        x = sine(0.2, 0.25)
        b.set_volume(0.0)
        g = []
        for i in range(0, 4800, 300):                # 100 ms in blocks that don't divide the ramp
            ramping = b.volume != b.volume_target
            b.process(x[i:i + 300], i)
            g.append(b.vbuf[:300].copy() if ramping else np.full(300, b.volume))   # the gain, sample by sample
        g = np.concatenate([[1.0], *g])
        steps = np.abs(np.diff(g))
        self.assertLessEqual(float(steps.max()), 1.0 / (0.020 * SR) + 1e-12)   # full scale takes >= 20 ms: no click
        self.assertEqual(b.volume, 0.0)                                       # and it gets there


class TestVolumeCommand(unittest.TestCase):
    def test_the_engine_sets_the_heard_bus_only(self):
        r = render(inst(piece(lambda p: None)), 0.3, commands=[(0.1, ("volume", 0.3))])
        self.assertEqual(r.engine.bus.volume_target, 0.3)
        if r.engine.sense_bus is not None:
            self.assertEqual(r.engine.sense_bus.volume_target, 1.0)

    def test_the_page_command_reaches_the_bus_and_comes_back_in_the_status(self):
        import time
        from sonic_bin.app import Session
        cfg = defaults()
        cfg["audio"]["device"] = "none"
        cfg["osc"]["enabled"] = False
        s = Session(cfg)
        s.t_audio_start = time.perf_counter()
        s.handle(("volume", 0.3))
        s.engine.render(256)                        # the audio thread takes it at its next block
        self.assertEqual(s.engine.bus.volume_target, 0.3)
        self.assertEqual(s.snapshot([])["volume"], 0.3)


if __name__ == "__main__":
    unittest.main()
