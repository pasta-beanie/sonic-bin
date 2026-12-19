import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonic_bin.ears.features import loudness
from sonic_bin.tools import style_profile as SP
from sonic_bin.tools.style_profile import whole_lufs


class TestWholeLufs(unittest.TestCase):
    def test_chunked_matches_whole(self):
        """A track measured a minute at a time reads the same as measured in one piece."""
        sr = 8000
        rng = np.random.default_rng(1)
        t = np.arange(150 * sr) / sr
        x = rng.standard_normal((len(t), 2)) * 0.1 * (0.2 + np.abs(np.sin(2 * np.pi * t / 40)))[:, None]
        self.assertAlmostEqual(whole_lufs(x, sr), loudness(x, sr, sr // 10)["integrated"], places=6)


def row(**vals):
    """One window's measures: every PROFILE feature set (1.0 unless given)."""
    return {k: vals.get(k, 1.0) for k in SP.PROFILE}


class TestProfileAndCompare(unittest.TestCase):
    def test_compare_judges_a_render_on_the_same_windows_as_make(self):
        """compare takes every window of the render and the median of them, as make does."""
        prof = {"style": "ambient", "features": {"brightness_hz": {"median": 1000.0, "p10": 900.0, "p90": 1100.0,
                                                                  "unit": "Hz", "what": "x"}}}
        calls = []

        def fake_measure_file(p, seconds=SP.WINDOW_S, most=SP.MAX_WINDOWS):
            calls.append(most)
            return [row(brightness_hz=v) for v in (1000.0, 2000.0, 2000.0, 2000.0)], None

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(SP, "PROFILES", Path(tmp)), \
                mock.patch.object(SP, "measure_file", fake_measure_file):
            (Path(tmp) / "ambient.json").write_text(json.dumps(prof))
            text = SP.compare("ambient", ["render.wav"])
        self.assertEqual(calls, [SP.MAX_WINDOWS])
        self.assertIn("+4.50", text)                     # median 2000 against 900-1100: (2000 - 1100) / 200

    def test_one_reference_has_no_swell_range_and_compare_says_so(self):
        """With one track the swell range is zero-width, so swell is left out and compare says why."""
        def fake_measure_file(p, seconds=SP.WINDOW_S, most=SP.MAX_WINDOWS):
            sw = 0.90 if Path(p).name == "ref.wav" else 0.99
            return [row(brightness_hz=1000.0), row(brightness_hz=1100.0)], sw

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(SP, "PROFILES", Path(tmp)), \
                mock.patch.object(SP, "measure_file", fake_measure_file), \
                mock.patch.object(SP, "reference_loudness", lambda paths, *a, **k: {}):
            prof = SP.make("ambient", ["ref.wav"])
            text = SP.compare("ambient", ["render.wav"])
        self.assertNotIn("swell_lu", prof["features"])
        self.assertIn("left out of the ranking", text)
        self.assertNotIn("| swell_lu |", text)


if __name__ == "__main__":
    unittest.main()
