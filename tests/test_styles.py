"""The ambient world (sonic_bin/styles/, 5 Dec; one since 6 Dec evening): the registry, config.toml overrides, and what a
world changes (levels, room, mode, the pad's brightness, a field bed). Each world's sound is pinned
by test_style_regression."""
import unittest

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.nodes.group import ROLES, build_group, style_objects
from sonic_bin.styles import ORDER, REGISTRY, Style, get, playable
from sonic_bin.tools.offline import render

FOUNDERS = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}   # no bed of their own


class Registry(unittest.TestCase):
    def test_one_world_and_nothing_retired(self):
        self.assertEqual(playable(), ORDER)
        self.assertEqual(ORDER, ("ambient",))
        for name in ORDER:
            self.assertIsInstance(get(name), Style)
            self.assertEqual(set(get(name).gains_db) <= set(ROLES), True)
        for gone in ("chip", "idm", "ambient_v0", "deep_space", "organic_rain", "dark_void"):
            self.assertNotIn(gone, REGISTRY)
            with self.assertRaises(ValueError):
                get(gone)

    def test_config_tables_change_only_what_they_name(self):
        out = style_objects({"ambient": {"chord_s": [40, 80], "gains_db": {"accents": -3.0},
                                         "space": {"reverb_seconds": 6.0, "reverb_send": {"pad": 0.1}}}})
        a = out["ambient"]
        self.assertEqual(a.weather.chord_s, (40, 80))
        self.assertEqual(a.weather.swell_s, REGISTRY["ambient"].weather.swell_s)
        self.assertEqual(a.gains_db["accents"], -3.0)
        self.assertEqual(a.space.depth["reverb_seconds"], 6.0)
        self.assertEqual(a.space.depth["reverb_send"]["pad"], 0.1)
        self.assertEqual(a.space.depth["reverb_send"]["texture"], REGISTRY["ambient"].space.depth["reverb_send"]["texture"])
        with self.assertRaises(TypeError):
            REGISTRY["ambient"].gains_db["pad"] = 9.0       # the registry cannot be changed by accident


class Worlds(unittest.TestCase):
    def play(self, style, seconds=12.0):
        inst = PieceInstance(build_group(FOUNDERS, style=style, candidates={r: [] for r in ROLES}), 1, 48000,
                             defaults()["safety"])
        render(inst, seconds, sr=48000, capture_pre=False, depth=True)
        return inst.ctx.state.group

    def test_the_world_lays_its_bed_and_brightness(self):
        amb = self.play("ambient")
        self.assertIsNotNone(amb.beds.bed)                   # frost brings no recording: the world's forest
        self.assertEqual(amb.beds.bed_spec.name, "forest")
        self.assertEqual(amb.seats["pad"].node.part.world.bright, REGISTRY["ambient"].bright)

    def test_each_part_hears_its_world_through_one_record(self):
        from sonic_bin.styles.base import Bell, Ceiling, PartWorld
        amb = REGISTRY["ambient"]
        acc = amb.for_part("accents", -1.0)
        self.assertIsInstance(acc, PartWorld)
        self.assertAlmostEqual(acc.gain, 10 ** ((amb.gains_db["accents"] - 1.0) / 20))
        self.assertEqual(acc.bell, amb.bell)
        self.assertEqual(acc.ceiling.texture_hz, 800.0)
        plain = Style(name="plain").for_part("accents")
        self.assertEqual((plain.bell, plain.ceiling, plain.throb), (Bell(), Ceiling(), None))   # as bred

    def test_a_world_can_give_pads_without_a_voice_one(self):
        from sonic_bin.styles import ambient
        bowed = {"family": "resonator", "ring_s": 1.5, "spacing": 1.0, "colour": 0.5, "air": 0.2}
        from sonic_bin.styles.base import Style
        self.assertIsNone(Style(name="bare").for_part("pad").pad_source)   # a world that says nothing: the pad's own wash
        self.assertEqual(dict(ambient.STYLE.pad_source), bowed)           # the ambient world's pick (Ben, 8 Dec)
        w = Style(name="bare").from_block({"pad_source": bowed, "gains_db": {"pad": -10.0}})
        self.assertEqual(dict(w.for_part("pad").pad_source), bowed)
        self.assertIsNone(w.for_part("drone").pad_source)                # only the pad hears it
        self.assertEqual(w.influence("pad", {"pad": {"level": 1.0}}), "direct")
        with self.assertRaises(ValueError):
            ambient.STYLE.from_block({"pad_source": {"family": "kazoo"}})

    def test_a_mistyped_world_setting_is_an_error_not_a_silent_default(self):
        for block in ({"ceiling": {"texure_hz": 500.0}}, {"bell": {"dB": -3.0}},
                      {"stretch": [{"with": "pad", "levl": 0.2}]}, {"throb": {"rate_hz": 1.0}}):
            with self.assertRaises((ValueError, TypeError), msg=block):
                style_objects({"ambient": block})
        w = style_objects({"ambient": {"stretch": [{"with": "pad", "level": 0.1, "band": [80, 900]}]}})["ambient"]
        self.assertEqual((w.stretch[0].with_, w.stretch[0].band), ("pad", (80.0, 900.0)))

    def test_a_mistyped_name_anywhere_in_a_worlds_table_is_an_error(self):
        """6 Dec review: config.toml's [nodes.styles.<world>] dropped a name it didn't know."""
        for block in ({"chords_s": [40, 80]}, {"gain_db": {"pad": -3.0}}, {"weather": {"swel_s": [1, 2]}},
                      {"space": {"reverb_second": 6.0}}, {"space": {"reverb_send": {"pads": 0.1}}},
                      {"depth": {"reverb_seconds": 6.0}}):
            with self.assertRaises(ValueError, msg=block):
                style_objects({"ambient": block})
        w = style_objects({"ambient": {"weather": {"swell_s": [200, 300]}, "depth": 0.5,
                                       "space": {"depth": {"delay_beats": [0.3, 0.4]}}}})["ambient"]
        self.assertEqual((w.weather.swell_s, w.weather.depth), ((200.0, 300.0), 0.5))
        self.assertEqual(w.space.depth["delay_beats"], (0.3, 0.4))


if __name__ == "__main__":
    unittest.main()


class FieldCeiling(unittest.TestCase):
    def test_the_ambient_world_keeps_a_field_bed_under_its_ceiling(self):
        """6 Dec night: a field bed up to 3.5 kHz was what kept a texture bright after the ceiling;
        in the ambient world it stays under 1.2 kHz (its bottom moves down if it must)."""
        from types import SimpleNamespace
        from sonic_bin.evo import genome as G
        from sonic_bin.evo.organism import TexturePart
        from sonic_bin.config import ROOT
        g = G.validate(G.load(ROOT / "evo" / "founders" / "frost.toml"))[0]
        g["texture"].update(field="suburban", field_level=0.2, field_band=[1500.0, 4000.0])
        bands = []
        p = SimpleNamespace(sr=48000, now=0, field=lambda layer, name, amp, band, attack_ms, level: bands.append(band))
        sc = SimpleNamespace(knob=lambda t, role: 1.0)
        part = TexturePart(g)
        part.world = get("ambient").for_part("texture")
        part.begin(p, sc, 4.0)
        lo, hi = bands[-1]
        self.assertLessEqual(hi, 1200.0)
        self.assertLess(lo, hi)
        part.world = Style(name="plain").for_part("texture")             # a world without one: the old top
        part.begin(p, sc, 4.0)
        self.assertEqual(bands[-1], (1500.0, 3500.0))
