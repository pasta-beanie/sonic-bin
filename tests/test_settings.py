"""Settings (sonic_bin/config.py, GLOSSARY): the one way code reads config.toml. Every default once, the
file's value over it, and a name or a kind of value it doesn't know stops the start with one plain line."""
import tempfile
import unittest
from pathlib import Path

from sonic_bin import config as C


def load_text(text: str, local: str | None = None) -> dict:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "config.toml"
        p.write_text(text)
        q = None
        if local is not None:
            q = Path(d) / "config.local.toml"
            q.write_text(local)
        return C.load(p, q)


class TheCommittedFile(unittest.TestCase):
    """A typo can't reach the Pi: the config.toml in git must load."""

    def test_config_toml_holds_only_settings_that_exist(self):
        cfg = C.load(C.CONFIG_PATH)
        self.assertEqual(sorted(cfg), sorted(C.DEFAULTS))

    def test_every_default_passes_its_own_check(self):
        C.check({k: v for k, v in C.defaults().items()
                 if k != "nodes"} | {"nodes": {k: v for k, v in C.DEFAULTS["nodes"].items() if v is not None}})


class TheFileWins(unittest.TestCase):
    def test_a_missing_or_partial_file_still_works(self):
        self.assertEqual(load_text(""), C.defaults())
        cfg = load_text("[evolution]\npopulation = 8\n")
        self.assertEqual(cfg["evolution"]["population"], 8)
        self.assertEqual(cfg["evolution"]["prelisten_s"], 70.0)

    def test_this_machines_file_wins_over_config_toml(self):
        cfg = load_text('[nursery]\nntfy_topic = ""\n', '[nursery]\nntfy_topic = "private"\n')
        self.assertEqual(cfg["nursery"]["ntfy_topic"], "private")

    def test_a_whole_number_is_fine_where_a_number_belongs(self):
        self.assertEqual(load_text("[evolution]\nquick_s = 10\n")["evolution"]["quick_s"], 10)

    def test_a_worlds_table_is_the_worlds_to_check(self):
        cfg = load_text("[nodes.styles.ambient]\nbright = 0.3\n")
        self.assertEqual(cfg["nodes"]["styles"], {"ambient": {"bright": 0.3}})


class WhatItRefuses(unittest.TestCase):
    def refused(self, text: str) -> str:
        with self.assertRaises(C.SettingsError) as e:
            load_text(text)
        return str(e.exception)

    def test_a_misspelt_setting_names_itself_and_the_near_one(self):
        why = self.refused("[nodes]\nevolutoin_rate = 0.7\n")
        self.assertIn('[nodes] has no setting "evolutoin_rate"', why)
        self.assertIn('did you mean "evolution_rate"', why)
        self.assertIn("config.toml", why)

    def test_a_misspelt_section(self):
        self.assertIn("no section [nursry]", self.refused("[nursry]\nworkers = 2\n"))

    def test_the_wrong_kind_of_value(self):
        self.assertIn("must be a number", self.refused('[nodes]\nevolution_rate = "fast"\n'))
        self.assertIn("must be a whole number", self.refused("[web]\nport = 8765.5\n"))
        self.assertIn("must be true or false", self.refused("[nodes]\nevolve = 1\n"))
        self.assertIn("must be a number", self.refused("[evolution]\nduty = true\n"))

    def test_a_breeder_that_is_neither(self):
        self.assertIn('must be "pi" or "local"', self.refused('[nodes]\nbreeder = "cloud"\n'))

    def test_ranges_are_not_checked(self):
        self.assertEqual(load_text("[nodes]\nevolution_rate = 7\n")["nodes"]["evolution_rate"], 7)

    def test_this_machines_file_is_checked_too_and_named(self):
        with self.assertRaises(C.SettingsError) as e:
            load_text("", "[nursery]\nntfy = 1\n")
        self.assertIn("config.local.toml", str(e.exception))


class Sections(unittest.TestCase):
    def tearDown(self):
        C.use(None)

    def test_a_tests_own_table_never_reads_the_file(self):
        self.assertEqual(C.filled("nodes", {})["breeder"], C.DEFAULTS["nodes"]["breeder"])
        self.assertEqual(C.filled("web", {"port": 0})["port"], 0)
        self.assertEqual(C.complete({"web": {"port": 0}})["osc"], C.DEFAULTS["osc"])

    def test_this_runs_settings_reach_everyone_who_asks(self):
        s = C.defaults()
        s["nodes"]["evolution_rate"] = 0.25                  # as --rate lays it over the file
        s["nursery"]["root"] = "evo/elsewhere"
        s["nodes"]["breeder"] = "local"
        C.use(s)
        self.assertEqual(C.section("nodes")["evolution_rate"], 0.25)
        self.assertEqual(C.population_root(), C.ROOT / "evo/elsewhere")
        self.assertFalse(C.pi_breeds())
        from sonic_bin.evo.view import home
        self.assertEqual(home(), C.ROOT / "evo/elsewhere")

    def test_who_breeds_and_where_from_whole_settings(self):
        self.assertTrue(C.pi_breeds({"nodes": {"breeder": "pi"}}))
        self.assertFalse(C.pi_breeds({"nodes": {"breeder": "local"}}))
        self.assertEqual(C.population_root({}), C.ROOT / "evo/styles/ambient")

    def test_the_breeder_and_the_room_take_their_defaults_from_here(self):
        from sonic_bin.engine import depth
        from sonic_bin.evo import breeder, radio
        self.assertEqual(breeder.DEFAULTS, C.DEFAULTS["evolution"])
        self.assertIs(depth.DEFAULTS, C.DEFAULTS["depth"])
        self.assertEqual((radio.TARGET, radio.PER_RUN), (10, 1))           # ADR 0002: the radio's numbers, unchanged


if __name__ == "__main__":
    unittest.main()
