"""Variety in the Pi's population (6 Dec, Ben): the worlds take turns as the one offspring are
judged in. (A selection bonus for sounding unlike the living was trialled and left out: no effect.)"""
import types
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.evo import breeder
from sonic_bin.evo.fitness import SCORING_VERSION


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
