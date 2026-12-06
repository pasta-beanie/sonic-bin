"""The /sound command's helper (sonic_bin/tools/describe_render.py): its settings and its log,
without rendering."""
import json
import tempfile
import unittest
from pathlib import Path

from sonic_bin.tools import describe_render as dr

CFG = {"nodes": {"donors": {"drone": "nebula", "pad": "lumen", "texture": "moss", "accents": "frost"},
                 "gains_db": {"drone": 0.0}}}


class Plan(unittest.TestCase):
    def test_fills_donors_and_opens_all_four_at_once(self):
        p = dr.plan({"world": "deep_space", "donors": {"pad": "frost"}, "settings": {"bright": 0.2}}, CFG)
        self.assertEqual(p["donors"], {"drone": "nebula", "pad": "frost", "texture": "moss", "accents": "frost"})
        block = p["styles"]["deep_space"]
        self.assertEqual(block["enter"], {"drone": 0, "pad": 0, "texture": 0, "accents": 0})
        self.assertEqual(block["bright"], 0.2)

    def test_the_spec_can_still_set_its_own_entries(self):
        p = dr.plan({"world": "ambient", "settings": {"enter": {"accents": 1}}}, CFG)
        self.assertEqual(p["styles"]["ambient"]["enter"], {"accents": 1})

    def test_unknown_world_or_component_is_an_error(self):
        with self.assertRaises(ValueError):
            dr.plan({"world": "chip"}, CFG)
        with self.assertRaises(ValueError):
            dr.plan({"world": "ambient", "donors": {"bass": "abyss"}}, CFG)

    def test_misspelt_setting_is_caught_before_rendering(self):
        from sonic_bin.nodes.group import style_objects
        p = dr.plan({"world": "ambient", "settings": {"brightness": 0.2}}, CFG)
        with self.assertRaises(ValueError):
            style_objects(p["styles"])

    def test_slug(self):
        self.assertEqual(dr.slugify("Cold, glassy rain at night!"), "cold-glassy-rain-at-night")


class Log(unittest.TestCase):
    def test_appends_words_settings_and_votes(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            res = {"donors": {"drone": "abyss", "pad": "frost", "texture": "moss", "accents": "frost"},
                   "ears": {"one_breath": "A quiet hum.", "numbers": {"brightness_hz": 300}}}
            info = {"description": "cold rain", "folder": "renders/describe/2026-12-06-cold-rain", "seconds": 10,
                    "variations": [{"label": "a", "world": "dark_void", "settings": {"bright": -0.2}, "seed": 1},
                                   {"label": "b", "world": "ambient", "seed": 2}],
                    "results": [res, res]}
            (d / "settings.json").write_text(json.dumps(info))
            old = dr.LOG
            dr.LOG = d / "log.md"
            try:
                self.assertEqual(dr.cmd_log(str(d), "+ -", "nice", ["dark hum", "warm hum"]), 0)
                self.assertEqual(dr.cmd_log(str(d), "+"), 1)            # one vote for two clips
                text = dr.LOG.read_text()
            finally:
                dr.LOG = old
            self.assertIn("cold rain", text)
            self.assertIn("### v1 + a", text)
            self.assertIn("### v2 − b", text)
            self.assertIn("drone abyss", text)
            self.assertIn('{"bright": -0.2}', text)
            self.assertIn("Heard as: dark hum", text)
            self.assertIn("nice", text)
            self.assertEqual(json.loads((d / "settings.json").read_text())["votes"], ["+", "−"])


if __name__ == "__main__":
    unittest.main()
