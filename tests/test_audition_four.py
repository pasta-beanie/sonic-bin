"""Audition hears any four, and each world carries its own loudness (6 Dec 2026, architecture candidate 2):
world renders, /sound clips and the Workbench all audition, and master to the world's own number,
which a new reference track never moves."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonic_bin.evo import audition as A

FOUR = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}


class TestWorldLoudness(unittest.TestCase):
    def test_each_world_has_its_own_fixed_loudness(self):
        self.assertEqual({w: A.loudness(w, {}) for w in ("ambient", "deep_space", "organic_rain", "dark_void")},
                         {"ambient": -16.17, "deep_space": -15.0, "organic_rain": -15.0, "dark_void": -15.0})

    def test_a_new_reference_track_never_moves_it(self):
        from sonic_bin.tools import style_profile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ambient.json").write_text(json.dumps({"loudness": {"median": -9.0}}))
            with mock.patch.object(style_profile, "PROFILES", Path(d)):
                self.assertEqual(A.loudness("ambient", {}), -16.17)

    def test_config_or_a_variation_can_set_it_and_a_misspelling_is_an_error(self):
        self.assertEqual(A.loudness("ambient", {"ambient": {"loudness": -18.8}}), -18.8)
        with self.assertRaises(ValueError):
            A.loudness("ambient", {"ambient": {"loudnes": -18.8}})

    def test_clips_stay_at_minus_15_on_purpose(self):
        from sonic_bin.evo import clips
        self.assertEqual(clips.CLIP_LUFS, -15.0)


class TestHearFour(unittest.TestCase):
    def test_any_four_is_heard_in_a_world_the_same_way_each_time(self):
        from sonic_bin.config import load
        cfg = load()
        a = A.hear_four(FOUR, 3.0, "deep_space", 2, cfg)
        b = A.hear_four(FOUR, 3.0, "deep_space", 2, cfg)
        self.assertEqual(a.sr, cfg["audio"]["samplerate"])
        self.assertTrue(a.healthy)
        self.assertGreater(float(np.abs(a.audio).max()), 0.0)
        self.assertTrue(np.array_equal(a.audio, b.audio))

    def test_the_world_render_tool_is_an_audition(self):
        from sonic_bin.config import load
        from sonic_bin.tools import render_styles
        cfg = load()
        x, sr, _ = render_styles.render("dark_void", 3, 2.0)
        h = A.hear_four(dict(cfg["nodes"]["donors"]), 2.0, "dark_void", 3, cfg)
        self.assertEqual(sr, h.sr)
        self.assertTrue(np.array_equal(x, h.audio))


if __name__ == "__main__":
    unittest.main()
