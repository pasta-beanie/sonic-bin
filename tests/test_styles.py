"""Styles as data (sonic_bin/styles/): the registry, the flat view config.toml uses, overrides,
the pulse kinds, and a style's room. The sound of each style is pinned by test_style_regression."""
import unittest

import numpy as np

from sonic_bin.nodes.group import STYLES, build_group, style_objects
from sonic_bin.styles import PULSES, REGISTRY, Style, get
from sonic_bin.styles.base import Arc

FOUNDERS = {"pulse": "chip", "bass": "chip", "harmony": "breath", "melody": "automaton", "texture": "lattice"}


class Registry(unittest.TestCase):
    def test_every_style_file_is_registered_and_chip_is_there(self):
        for name in ("chip", "idm", "ambient", "ambient_v0"):
            self.assertIsInstance(get(name), Style)
            self.assertEqual(get(name).name, name)
        with self.assertRaises(ValueError):
            get("dnb")

    def test_every_pulse_kind_a_style_names_exists(self):
        for st in REGISTRY.values():
            self.assertIn(st.rhythm.pulse, PULSES)

    def test_flat_view_round_trips(self):
        for name, st in REGISTRY.items():
            self.assertEqual(st.from_block(st.block()), st)
            self.assertEqual(STYLES[name], st.block())


class Overrides(unittest.TestCase):
    def test_config_tables_change_only_what_they_name(self):
        out = style_objects({"chip": {"bpm": [100, 110], "gains_db": {"melody": 5.0}, "space": {"depth": {"reverb_seconds": 6.0}}}})
        chip = out["chip"]
        self.assertEqual(chip.rhythm.bpm, (100, 110))
        self.assertEqual(chip.palette.gains_db, {"harmony": -4.0, "texture": -3.0, "melody": 5.0})   # merged
        self.assertEqual(chip.space.depth, {"reverb_seconds": 6.0})
        self.assertEqual(chip.harmony, REGISTRY["chip"].harmony)
        self.assertEqual(out["idm"], REGISTRY["idm"])
        self.assertEqual(REGISTRY["chip"].rhythm.bpm, (120.0, 160.0))         # the registry itself untouched

    def test_registered_styles_cannot_be_changed_by_accident(self):
        with self.assertRaises(TypeError):
            REGISTRY["chip"].palette.gains_db["melody"] = 9.0

    def test_ambient_v0_is_kept_but_not_offered(self):
        from sonic_bin.styles import playable
        self.assertIn("ambient_v0", REGISTRY)
        self.assertNotIn("ambient_v0", playable())
        self.assertEqual(playable()[:3], ("idm", "ambient", "chip"))

    def test_fit_rules_live_in_the_style(self):
        from sonic_bin.nodes.styles import fits_measure
        dense_short = {"density": 8.0, "sustain": 0.1, "brightness": 800.0}
        sparse_held = {"density": 0.5, "sustain": 0.9, "brightness": 300.0}
        self.assertFalse(fits_measure("ambient", "melody", dense_short))
        self.assertTrue(fits_measure("chip", "melody", dense_short))
        self.assertFalse(fits_measure("chip", "melody", sparse_held))
        self.assertTrue(fits_measure("idm", "melody", sparse_held))

    def test_unknown_keys_are_ignored(self):
        self.assertEqual(REGISTRY["chip"].from_block({"nonsense": 1, "space": {"nonsense": 2}}), REGISTRY["chip"])


class Hooks(unittest.TestCase):
    def test_pulse_four_adds_the_snare_heartbeat_halves(self):
        kick = [{"name": "pulse", "voice": "kick", "pattern": {"kind": "prob", "p": 0.3}}]
        four = PULSES["four"]([dict(kick[0])], 4, lambda x: x)
        self.assertEqual([L["name"] for L in four], ["pulse", "pulse2"])
        self.assertEqual(four[0]["pattern"]["n"], 4)
        self.assertEqual(PULSES["heartbeat"]([dict(kick[0])], 4, lambda x: x)[0]["pattern"]["n"], 8)
        self.assertEqual(PULSES["own"]([dict(kick[0])], 4, lambda x: x), kick)

    def test_no_arc_is_none(self):
        self.assertIsNone(Arc().at(10.0, 3))

    def test_a_style_room_applies_and_goes_back(self):
        from sonic_bin.engine.depth import Depth
        d = Depth(48000, 512, {}, seed=1)
        base_rev, base_send = d.reverb.t60, dict(d.sends["reverb_send"])
        d.set_space({"reverb_seconds": 7.0, "reverb_send": {"events": 0.6}})
        self.assertAlmostEqual(d.reverb.t60, 7.0)
        self.assertEqual(d.sends["reverb_send"]["events"], 0.6)
        self.assertEqual(d.sends["reverb_send"]["bed"], base_send["bed"])
        d.set_space({})
        self.assertAlmostEqual(d.reverb.t60, base_rev)
        self.assertEqual(d.sends["reverb_send"], base_send)

    def test_every_style_builds(self):
        for name in REGISTRY:
            with self.subTest(style=name):
                m = build_group(FOUNDERS, style=name, candidates={r: [] for r in FOUNDERS})
                self.assertEqual(m.STYLE, name)


if __name__ == "__main__":
    unittest.main()
