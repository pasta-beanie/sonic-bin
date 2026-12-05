"""The engine, DSP and bus safety. Run all tests: .venv/bin/python -m unittest discover -s tests"""
import math
import types
import unittest

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.engine.audio import Engine
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.tools import analyse
from sonic_bin.tools.offline import render

SR = 48000
CEIL = 10 ** (-1 / 20)


def piece(step=None, **attrs):
    m = types.ModuleType("testpiece")
    m.NAME = attrs.pop("NAME", "t")
    m.BPM = attrs.pop("BPM", 120)
    m.LAYERS = attrs.pop("LAYERS", ["a", "b"])
    if step:
        m.step = step
    for k, v in attrs.items():
        setattr(m, k, v)
    return m


def inst(mod, seed=0):
    return PieceInstance(mod, seed, SR, defaults()["safety"])


class TestTestPattern(unittest.TestCase):
    def test_full_report_passes(self):
        self.assertTrue(analyse.report("test_pattern", 12.0))


class TestTiming(unittest.TestCase):
    def test_step_grid_is_exact(self):
        r = render(inst(piece(lambda p: p.click("a", 0.5))), 5.0, preroll=0.0)
        steps = [e[0] for e in r.events if e[1] == "step"]
        expected = [int(round(k * 6000)) for k in range(len(steps))]
        self.assertEqual(steps, expected)      # 120 BPM, 16 steps/bar -> 6000 samples per step

    def test_bpm_change_lands_on_bar(self):
        def step(p):
            p.click("a", 0.5)
            if p.bar == 0 and p.step_in_bar == 3:
                p.set_bpm(90)
        r = render(inst(piece(step)), 6.0, preroll=0.0)
        steps = [e[0] for e in r.events if e[1] == "step"]
        self.assertEqual(steps[16], 96000)              # bar 1 starts on time
        self.assertEqual(steps[17] - steps[16], 8000)   # then 90 BPM steps

    def test_extra_grid_polyrhythm(self):
        m = piece(lambda p: None, GRIDS={"five": 5})
        hits = []
        m.on_five = lambda p: hits.append(p.now)
        render(inst(m), 2.5, preroll=0.0)
        self.assertEqual(hits[:6], [0, 19200, 38400, 57600, 76800, 96000])

    def test_channel_offset_is_exact(self):
        r = render(inst(piece(lambda p: p.click("a", 0.5, offset=7) if p.step_in_bar == 0 else None)), 1.0,
                   preroll=0.0)
        l = np.flatnonzero(r.pre[:, 0])
        rr = np.flatnonzero(r.pre[:, 1])
        self.assertEqual(rr[0] - l[0], 7)

    def test_train_pitch(self):
        r = render(inst(piece(lambda p: p.train("a", 1000, ms=100, amp=0.5) if p.step_in_bar == 0 else None)),
                   1.0, preroll=0.0)
        idx = np.flatnonzero(r.pre[:, 0])
        self.assertEqual(len(idx), 100)
        self.assertTrue(np.all(np.diff(idx) == 48))

    def test_tone_frequency_step_is_phase_continuous(self):
        def step(p):
            if p.step == 0:
                p.tone("a", hz=440, amp=0.3, ramp=0)
            if p.step == 3:
                p.tone("a", hz=1500)
        r = render(inst(piece(step)), 1.0, preroll=0.0)
        x = r.pre[:, 0]
        # the largest sample-to-sample jump is bounded by the higher frequency's slope
        bound = 0.3 * 2 * math.pi * 1500 / SR * 0.71 * 1.01
        self.assertLessEqual(np.max(np.abs(np.diff(x[10:30000]))), bound)


class TestSafety(unittest.TestCase):
    def test_limiter_ceiling(self):
        r = render(inst(piece(lambda p: p.blip("a", 200, ms=100, amp=3.0, pan=0) if p.step_in_bar % 4 == 0 else None)),
                   3.0)
        self.assertLessEqual(float(np.max(np.abs(r.audio))), CEIL + 1e-6)
        self.assertFalse(r.engine.bus.muted)      # 3.0 is loud but below the runaway threshold

    def test_nan_mutes(self):
        def step(p):
            if p.step == 4:
                p.blip("a", float("nan"), ms=10, amp=0.5)
            else:
                p.click("a", 0.5)
        r = render(inst(piece(step)), 2.0, preroll=0.0)
        self.assertTrue(r.engine.bus.muted)
        self.assertIn("NaN", r.engine.bus.mute_reason)
        self.assertTrue(np.isfinite(r.audio).all())
        self.assertEqual(float(np.max(np.abs(r.audio[4 * 6000 + 48:]))), 0.0)

    def test_runaway_mutes(self):
        r = render(inst(piece(lambda p: p.blip("a", 100, ms=50, amp=20.0) if p.step == 2 else p.click("a", 0.3))),
                   1.0, preroll=0.0)
        self.assertTrue(r.engine.bus.muted)
        self.assertIn("runaway", r.engine.bus.mute_reason)
        self.assertEqual(float(np.max(np.abs(r.audio[2 * 6000:]))), 0.0)

    def test_panic_silences_within_20ms(self):
        m = piece(lambda p: p.tone("a", hz=500, amp=0.5) if p.step == 0 else p.noise("b", steps=1, amp=0.3))
        r = render(inst(m), 2.0, preroll=0.0, commands=[(1.0, ("panic",))])
        at = SR * 1 + 48                 # panic block + bus latency
        after = r.audio[at + int(0.020 * SR):]
        self.assertEqual(float(np.max(np.abs(after))), 0.0)
        self.assertGreater(float(np.max(np.abs(r.audio[at - 2000:at]))), 0.05)
        self.assertFalse(r.engine.playing)

    def test_startup_fade_in(self):
        r = render(inst(piece(lambda p: p.tone("a", hz=500, amp=0.5, ramp=0) if p.step == 0 else None)),
                   0.5, preroll=0.0)
        env = np.abs(r.audio[:, 0])
        self.assertLess(env[48 + 240:48 + 260].max(), 0.5 * 0.71 * 0.15)   # ~5 ms in: still quiet
        self.assertGreater(env[48 + 2400:48 + 2600].max(), 0.5 * 0.71 * 0.95)

    def test_extreme_frequencies_are_reduced(self):
        def step(p):
            if p.step == 0:
                p.blip("a", 1000, ms=100, amp=0.4)
                p.blip("b", 17000, ms=100, amp=0.4, delay=p.ms(200))
                p.tone("c", hz=25, amp=0.4, delay=p.ms(400))
        m = piece(step, LAYERS=["a", "b", "c"])
        r = render(inst(m), 1.0, preroll=0.0)
        g = 10 ** (-12 / 20)
        a = np.max(np.abs(r.pre[0:4800, 0]))
        b = np.max(np.abs(r.pre[9600:14400, 0]))
        self.assertAlmostEqual(b / a, g, places=2)
        self.assertTrue(np.max(np.abs(r.pre[30000:, 0])) < 0.4 * 0.71 * g * 1.01)

    def test_silence_cut_is_digital_zero(self):
        def step(p):
            p.noise("a", steps=1, amp=0.3)
            if p.step == 4:
                p.cut(steps=4)
        r = render(inst(piece(step)), 2.0, preroll=0.0)
        a = 4 * 6000 + 48
        self.assertEqual(float(np.max(np.abs(r.audio[a:a + 4 * 6000]))), 0.0)
        self.assertGreater(float(np.max(np.abs(r.audio[a + 4 * 6000:a + 5 * 6000]))), 0.01)
        cuts = [e for e in r.events if e[1] == "cut"]
        self.assertEqual(cuts[:2], [(24000, "cut", 1), (48000, "cut", 0)])

    def test_piece_error_keeps_previous_piece(self):
        good = inst(piece(lambda p: p.click("a", 0.5), NAME="good"))

        def bad_step(p):
            if p.step == 2:
                raise ValueError("boom")
            p.click("a", 0.5)
        bad = inst(piece(bad_step, NAME="bad"))
        r = render(good, 5.0, preroll=0.0, commands=[(0.5, ("swap", bad))])
        pieces = [e for e in r.events if e[1] == "piece"]
        self.assertEqual([e[2] for e in pieces], ["good", "bad", "good"])
        self.assertEqual(pieces[2][0], 2 * 96000)     # fallback resumes on the next bar line
        steps = [e for e in r.events if e[1] == "step" and e[0] == 2 * 96000]
        self.assertEqual(steps[0][3], 1)              # ... continuing the bad piece's bar count
        self.assertIn("boom", r.engine.piece_error)
        self.assertTrue(r.engine.playing)

    def test_swap_happens_on_bar_line(self):
        a = inst(piece(lambda p: p.click("a", 0.5), NAME="A"))
        b = inst(piece(lambda p: p.click("a", 0.5), NAME="B", BPM=100))
        r = render(a, 4.0, preroll=0.0, commands=[(0.3, ("swap", b))])
        swap = [e for e in r.events if e[1] == "piece"][1]
        self.assertEqual(swap[0], 96000)    # bar 1 of piece A


if __name__ == "__main__":
    unittest.main()
