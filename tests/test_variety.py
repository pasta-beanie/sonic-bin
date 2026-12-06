"""Variety in the Pi's population (6 Dec, Ben): a selection bonus for sounding unlike the living,
and the worlds taking turns as the one offspring are judged in. Temporary folders only."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.evo import breeder
from sonic_bin.evo.fitness import SCORING_VERSION
from sonic_bin.evo.population import Population


def heard(pop, gid, brightness_hz, lra_lu, value=0.8, world="ambient"):
    """A living organism known only by its pre-listen (no genome on disk: no part crowding)."""
    pop.lineage[gid] = {"parents": [], "roots": [gid], "fitness": [{
        "kind": "prelisten", "value": value, "version": SCORING_VERSION, "world": world,
        "descriptors": {"brightness_hz": brightness_hz, "lra_lu": lra_lu, "width": 0.3, "noisiness": 0.05,
                        "spectral_change": 0.08, "lufs": -24.0}}]}
    pop.state["living"].append(gid)


class TestDifference(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pop = Population(Path(self.tmp.name))
        for i, hz in enumerate((150, 152, 155, 158)):        # four near-copies, dark and still
            heard(self.pop, f"dark{i}", hz, 3.0)
        heard(self.pop, "bright", 1800, 9.0)                  # one that sounds like nothing else

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_different_get_the_bigger_bonus(self):
        p = self.pop
        self.assertGreater(p.novelty("bright"), p.novelty("dark0"))
        self.assertLess(p.novelty_bonus("dark0"), 1.1)                       # a near-copy: hardly any
        self.assertAlmostEqual(p.novelty_bonus("bright"), 1 + p.NOVELTY_WEIGHT)   # far away: all of it
        self.assertEqual(p.niche("dark0"), "dark still")
        self.assertEqual(p.niche("bright"), "bright moving")

    def test_selection_lifts_a_different_sound_over_an_equally_fit_copy(self):
        p = self.pop
        self.assertGreater(p.selection("bright"), p.selection("dark0"))
        p.novelty_on = False
        bonus_off = p.selection("bright") / p.selection("dark0")
        p.novelty_on = True
        self.assertGreater(p.selection("bright") / p.selection("dark0"), bonus_off)

    def test_the_cull_keeps_the_different_one(self):
        p = self.pop
        p.pop_max = 4
        p.cull(set())
        self.assertIn("bright", p.state["living"])
        self.assertEqual(len(p.state["living"]), 4)

    def test_no_prelisten_no_bonus(self):
        self.pop.lineage["new"] = {"parents": [], "fitness": []}
        self.assertEqual(self.pop.novelty_bonus("new"), 1.0)


class TestWorldTurns(unittest.TestCase):
    CFG = {"worlds": ["ambient", "deep_space", "organic_rain", "dark_void"], "world_turn_h": 6.0}

    def test_each_world_takes_a_turn_by_the_clock(self):
        h = 3600.0
        turns = [breeder.turn_world(self.CFG, now=t * 6 * h + 60) for t in range(8)]
        self.assertEqual(turns[:4], self.CFG["worlds"])
        self.assertEqual(turns[4:], self.CFG["worlds"])                  # round again: once a day each
        self.assertEqual(breeder.turn_world(self.CFG, now=6 * h - 1), "ambient")   # a restart keeps the turn

    def test_no_worlds_means_ambient(self):
        self.assertEqual(breeder.turn_world({}), "ambient")
        self.assertEqual(breeder.turn_world({"worlds": ["dark_void"]}), "dark_void")

    def test_an_unknown_or_retired_world_is_an_error_at_start(self):
        breeder.check_worlds(self.CFG)
        for bad in ("chip", "dark_voyd"):
            with self.assertRaises(ValueError):
                breeder.check_worlds({"worlds": ["ambient", bad]})

    def test_the_living_heard_in_another_world_are_heard_again(self):
        pre = {"a": {"version": SCORING_VERSION, "world": "ambient"},
               "b": {"version": SCORING_VERSION, "world": "dark_void"},
               "c": {"version": SCORING_VERSION}}                       # before world turns: ambient
        added = []
        pop = types.SimpleNamespace(state={"living": ["a", "b", "c"]}, latest_prelisten=lambda g: pre[g],
                                    genome=lambda g: {"id": g}, save=lambda: None,
                                    add_fitness=lambda gid, kind, v, **kw: added.append((gid, kw["world"])))
        with mock.patch.object(breeder, "evaluate",
                               lambda g, s, world=None: {"total": 0.7, "version": SCORING_VERSION, "world": world}):
            self.assertEqual(breeder.relisten_stale(pop, world="dark_void"), ["a", "c"])
        self.assertEqual(added, [("a", "dark_void"), ("c", "dark_void")])

    def test_a_prelisten_records_its_world(self):
        from sonic_bin.evo import audition
        from sonic_bin.evo.fitness import evaluate
        from sonic_bin.evo import genome as G
        from sonic_bin.config import ROOT
        g = G.validate(G.load(ROOT / "evo" / "founders" / "moss.toml"))[0]
        seen = []
        real = audition.hear
        with mock.patch.object(audition, "hear", lambda *a, **kw: seen.append(kw["world"]) or real(*a, **kw)):
            F = evaluate(g, 6.0, world="organic_rain")
        self.assertEqual(F["world"], "organic_rain")
        self.assertEqual(seen, ["organic_rain"])


if __name__ == "__main__":
    unittest.main()
