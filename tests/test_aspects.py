"""Ears' aspects (sonic_bin/ears/aspects.py) on known signals."""
import json
import unittest

import numpy as np

from sonic_bin.ears import aspects as A
from sonic_bin.ears.features import analyse
from sonic_bin.evo import fitness as Fi

from tests import s4_signals as S

SR = 48000


def clicks(times, dur, sr=SR):
    x = np.zeros((int(dur * sr), 2), np.float32)
    for t in times:
        i = int(t * sr)
        x[i:i + 48] = 0.5
    return x


class Beat(unittest.TestCase):
    def test_steady_pulse_is_strong(self):
        s, per = A.beat_strength(np.arange(0, 20, 0.5), 20)
        self.assertGreater(s, 0.9)
        self.assertAlmostEqual(per, 0.5, places=2)

    def test_small_timing_play_still_a_pulse(self):
        t = np.arange(0, 20, 0.5) + np.random.default_rng(0).normal(0, 0.006, 40)
        self.assertGreater(A.beat_strength(t, 20)[0], 0.7)

    def test_random_onsets_are_weak(self):
        t = np.sort(np.random.default_rng(1).uniform(0, 20, 80))
        self.assertLess(A.beat_strength(t, 20)[0], 0.3)

    def test_too_few_onsets(self):
        self.assertEqual(A.beat_strength([1, 2, 3], 20), (0.0, None))

    def test_heard_from_audio(self):
        """Through Ears' onset detection, not just given times."""
        pulse = A.aspects(analyse(clicks(np.arange(0.2, 12, 0.4), 12), SR), 12)["beat"]["score"]
        rnd = A.aspects(analyse(clicks(np.sort(np.random.default_rng(2).uniform(0.2, 11.8, 30)), 12), SR), 12)
        self.assertGreater(pulse, 0.8)
        self.assertLess(rnd["beat"]["score"], 0.4)


    def test_notes_played_outrank_onsets_heard(self):
        """With note events, the beat is judged on them (a soft attack can't smear the grid)."""
        ev = [{"kind": "onset", "t": t} for t in np.arange(0.2, 12, 0.5)]
        heard = np.arange(0.2, 12, 0.5) + np.random.default_rng(4).uniform(0.0, 0.025, 24)   # soft attacks
        F = {"onsets": [{"t": t} for t in heard]}
        s, per, src = A.beat(F, 12, ev)
        self.assertEqual(src, "notes heard")
        self.assertGreater(s, 0.95)
        self.assertEqual(A.beat(F, 12, [])[2], "onsets heard")


    def test_held_tones_and_silence_mark_no_beat(self):
        """A note every 3 s (a held tone moving), or a pulse that stops after 4 s, is not a beat."""
        self.assertLess(A.beat_strength(np.arange(0, 24, 3.0), 24)[0], 0.2)
        self.assertLess(A.beat_strength(np.arange(0, 4, 0.5), 24)[0], 0.3)

    def test_groove_with_rests_is_a_beat(self):
        """A kick on most beats with busy 16ths around it is a beat; the same notes scattered aren't."""
        rng = np.random.default_rng(5)
        beats = np.arange(0, 24, 0.5)
        kick = beats[rng.random(len(beats)) < 0.85]
        sx = np.arange(0, 24, 0.125)
        hats = sx[rng.random(len(sx)) < 0.4]
        groove = np.unique(np.r_[kick, hats])
        self.assertGreater(A.beat_strength(groove, 24)[0], 0.7)
        self.assertLess(A.beat_strength(np.sort(rng.uniform(0, 24, len(groove))), 24)[0], 0.35)


class Report(unittest.TestCase):
    def test_all_aspects_and_lines(self):
        x = clicks(np.arange(0.2, 12, 0.4), 12) * 0.3 + S.pad(12, period=6.0)
        R = A.aspects(analyse(x, SR), 12, [], x, SR)
        self.assertEqual(set(R), set(A.ORDER))
        self.assertEqual(R["health"]["score"], 1.0)
        self.assertIsNone(R["audibility"]["score"])          # no note events: not judged
        self.assertEqual(len(A.lines(R)), len(A.ORDER))
        json.dumps(R)

    def test_deltas_only_meaningful_moves(self):
        a = {k: {"score": 0.5, "why": ""} for k in A.ORDER}
        b = dict(a, beat={"score": 0.9, "why": "a pulse"}, sound={"score": 0.55, "why": ""})
        d = A.deltas(a, b)
        self.assertEqual(len(d), 1)
        self.assertIn("beat", d[0])
        self.assertIn("up", d[0])


class Audibility(unittest.TestCase):
    """The motif test clips: B's notes are clear; D's melody is 20 dB under noise (you confirmed: buried)."""
    def test_clear_vs_buried(self):
        from sonic_bin.tools.motif_test import render_clip
        got = {}
        for clip in "BD":
            cap, st = render_clip(clip)
            got[clip] = A.audibility(cap.events, cap.audio, cap.sr, st)[0]
        self.assertGreater(got["B"], 0.9)
        self.assertLess(got["D"], 0.5)


class S4(unittest.TestCase):
    """The s4 critic (sonic_bin/evo/fitness.py) on known signals: what Ears' aspects report."""
    @staticmethod
    def judge(x):
        return Fi.score(analyse(x.astype(np.float32), SR))

    def test_mono_low_end_under_a_wide_top_has_space_and_inverted_bass_loses_it(self):
        t, n = S.t_(20), int(20 * SR)
        low = 0.1 * np.sin(2 * np.pi * 80 * t)
        wide = np.column_stack([0.3 * S.band_noise(20, 1500, 2500, 1), 0.3 * S.band_noise(20, 1500, 2500, 2)])
        good = self.judge(wide + np.column_stack([low, low]))
        bad = self.judge(wide + np.column_stack([low, -low]))
        self.assertGreater(good["metrics"]["low_correlation"], 0.9)
        self.assertGreater(good["metrics"]["width"], 0.4)
        self.assertLess(bad["metrics"]["low_correlation"], -0.8)
        self.assertLess(bad["components"]["space"], good["components"]["space"] - 0.3)
        self.assertEqual(n, len(t))

    def test_a_swelling_pad_swells_and_a_static_sine_is_frozen(self):
        p = self.judge(S.pad(60, swell_db=10.0))
        self.assertEqual(p["gate"], 1.0, p["notes"])
        self.assertGreater(p["components"]["swell"], 0.8)
        self.assertLess(p["metrics"]["max_jump_db"], 2.0)
        s = 0.2 * np.sin(2 * np.pi * 220 * S.t_(60))
        q = self.judge(np.column_stack([s, s]))
        self.assertEqual(q["gate"], 0.0)
        self.assertTrue(any("frozen" in n for n in q["notes"]), q["notes"])

    def test_air_over_10k_fails_health(self):
        x = S.pad(60) + 0.05 * S.band_noise(60, 11000, 20000, 9)[:, None]
        r = self.judge(x)
        self.assertGreater(r["metrics"]["air10k_share"], 0.035)
        self.assertEqual(r["gate"], 0.0)
        R = A.aspects(analyse(x.astype(np.float32), SR), 60, [], x, SR)
        self.assertEqual(R["health"]["score"], 0.0)

    def test_a_click_track_is_not_calm_and_sparse_bells_are(self):
        c = S.clicks(60, 120)
        b = S.bells(60) + 0.02 * np.sin(2 * np.pi * 110 * S.t_(60))
        clicks_ = self.judge(np.column_stack([c, c]))["components"]["calm"]
        bells = self.judge(np.column_stack([b, 0.9 * b]))["components"]["calm"]
        self.assertLess(clicks_, 0.45)
        self.assertGreater(bells, 0.85)


if __name__ == "__main__":
    unittest.main()
