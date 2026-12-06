"""The Pi judges in one world (6 Dec evening: the four worlds merged into ambient; the world turns
between them went too). The living last heard in an old world are heard again in ambient."""
import types
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.evo import breeder
from sonic_bin.evo.fitness import SCORING_VERSION


class TestOneWorld(unittest.TestCase):
    def test_the_living_heard_in_an_old_world_are_heard_again(self):
        pre = {"a": {"version": SCORING_VERSION, "world": "ambient"},
               "b": {"version": SCORING_VERSION, "world": "dark_void"},       # a world merged away
               "c": {"version": SCORING_VERSION}}                       # before world turns: ambient
        added = []
        pop = types.SimpleNamespace(state={"living": ["a", "b", "c"]}, latest_prelisten=lambda g: pre[g],
                                    genome=lambda g: {"id": g}, save=lambda: None,
                                    add_fitness=lambda gid, kind, v, **kw: added.append((gid, kw["world"])))
        with mock.patch.object(breeder, "evaluate",
                               lambda g, s, world=None: {"total": 0.7, "version": SCORING_VERSION, "world": world}):
            self.assertEqual(breeder.relisten_stale(pop), ["b"])
        self.assertEqual(added, [("b", "ambient")])

    def test_a_prelisten_records_its_world(self):
        from sonic_bin.evo import audition
        from sonic_bin.evo.fitness import evaluate
        from sonic_bin.evo import genome as G
        from sonic_bin.config import ROOT
        g = G.validate(G.load(ROOT / "evo" / "founders" / "moss.toml"))[0]
        seen = []
        real = audition.hear
        with mock.patch.object(audition, "hear", lambda *a, **kw: seen.append(kw["world"]) or real(*a, **kw)):
            F = evaluate(g, 6.0)
        self.assertEqual(F["world"], "ambient")
        self.assertEqual(seen, ["ambient"])


if __name__ == "__main__":
    unittest.main()
