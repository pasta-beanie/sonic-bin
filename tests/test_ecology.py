"""The ecology measures, the map (atlas), the curious offspring and the shadow regulator (7 Dec,
docs/ecology.md). Hand-made pre-listens in temporary folders: nothing is rendered, and the real
population is never touched."""
import shutil
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.config import ROOT
from sonic_bin.evo import ecology as E
from sonic_bin.evo import genome as G
from sonic_bin.evo.audition import JUDGE_WORLD
from sonic_bin.evo.breeder import DEFAULTS, atlas_of, make_child, make_curious, make_next
from sonic_bin.evo.fitness import SCORING_VERSION
from sonic_bin.evo.population import Population

FOUNDERS = ROOT / "evo" / "founders"


def desc(bright=200.0, lra=4.0, width=0.4, change=0.05, lufs=-20.0):
    return {"brightness_hz": bright, "lra_lu": lra, "width": width, "spectral_change": change, "lufs": lufs,
            "noisiness": 0.0}


def add(pop, gid, d, fitness=0.8, living=True, parents=("moss",), version=SCORING_VERSION, world=JUDGE_WORLD):
    """One organism with a hand-made pre-listen: moss's genes under a new id."""
    g = G.validate(G.load(FOUNDERS / "moss.toml"))[0]
    g["id"] = gid
    pop.record(g, list(parents), [], {"total": fitness, "descriptors": d, "version": version, "world": world}, "living")
    if living:
        pop.add_living(g)
    else:
        G.save(g, pop.archive_dir / f"{gid}.toml")
        pop.lineage[gid]["status"] = "archived"
    return gid


class Pop(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "founders").mkdir()
        shutil.copy2(FOUNDERS / "moss.toml", self.tmp / "founders" / "moss.toml")
        self.pop = Population(self.tmp, pop_max=16)
        self.pop.state["prefix"] = "t"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestMap(Pop):
    def test_cells_cut_the_four_niches_finer(self):
        """Every cell lies inside one Population niche: the map refines them, it is not a second scheme."""
        pop = self.pop
        i = 0
        for bright in (100, 200, 300, 399, 401, 900):
            for lra in (2, 4, 4.99, 5.0, 7, 12):
                gid = add(pop, f"n{i}", desc(bright, lra))
                self.assertEqual(E.niche_of(E.place(pop.latest_prelisten(gid)["descriptors"])), pop.niche(gid))
                i += 1
        self.assertEqual(E.CELLS, 96)
        self.assertIsNone(E.place({"brightness_hz": 200}))           # a measure missing: no cell
        self.assertIsNone(E.place(None))

    def test_only_todays_rules_and_world_are_placed(self):
        pop = self.pop
        add(pop, "now", desc())
        add(pop, "old_rules", desc(), version="s3")
        add(pop, "old_world", desc(), world="dark_void")
        pop.save()
        self.assertEqual([b["id"] for b in E.births(self.tmp)], ["now"])

    def test_the_best_is_by_ears_alone_and_bens_verdict_on_quality_stands(self):
        pop = self.pop
        add(pop, "good", desc(), 0.80)
        add(pop, "kicked", desc(), 0.95)
        pop.lineage["kicked"]["kicked"] = {"t": time.time(), "why": ""}
        add(pop, "disliked", desc(), 0.94)
        pop.add_fitness("disliked", "vote", -1.0)
        add(pop, "bored", desc(), 0.90)                              # liked, then "heard it enough": familiarity
        pop.add_fitness("bored", "vote", 1.0)
        pop.add_fitness("bored", "vote", -1.0)
        add(pop, "visitors", desc(), 0.85)                           # a visitor's dislike is not read here at all
        pop.add_fitness("visitors", "vote", -1.0, by="visitor", why="")
        pop.state["taste"] = {"weight": 0.8, "pred": {"good": 0.99, "bored": 0.01}}   # predicted taste: not read
        pop.save()
        at = E.Atlas.of(E.births(self.tmp))
        (cell, v), = at.cells.items()
        self.assertEqual(v["visits"], 5)
        self.assertEqual(v["best"], "bored")
        self.assertTrue(E.vetoed(pop.lineage["kicked"]) and E.vetoed(pop.lineage["disliked"]))
        self.assertFalse(E.vetoed(pop.lineage["bored"]) or E.vetoed(pop.lineage["visitors"]))

    def test_the_words_count_only_niches_with_a_scored_organism(self):
        add(self.pop, "still", desc(bright=900, lra=1.0))
        add(self.pop, "moving", desc(bright=900, lra=12.0))
        add(self.pop, "unheard", {})                    # living, with no pre-listen descriptors: no niche yet
        self.pop.save()
        niches = {n for n in self.pop.niche_counts() if n}
        self.assertEqual(len(niches), 2)
        self.assertIn(f"in {len(niches)} of 4 niches", E.words(E.measure(self.tmp, window=10)))

    def test_measure_reads_and_changes_nothing(self):
        pop = self.pop
        rng = np.random.default_rng(3)
        for i in range(30):
            add(pop, f"m{i}", desc(float(rng.uniform(100, 800)), float(rng.uniform(2, 12)), float(rng.uniform(0.1, 0.7)),
                                   float(rng.uniform(0.04, 0.1))), living=i < 8)
        add(pop, "twin", dict(pop.latest_prelisten("m3")["descriptors"]), living=False)   # the same sound again
        pop.save()
        before = {p.name: p.read_bytes() for p in self.tmp.iterdir() if p.is_file()}
        m = E.measure(self.tmp, window=10)
        self.assertEqual({p.name: p.read_bytes() for p in self.tmp.iterdir() if p.is_file()}, before)
        self.assertEqual(m["births"], 31)
        self.assertEqual(m["diversity"]["living"], 8)
        self.assertGreaterEqual(m["repetition"]["same"], 1 / 31 - 1e-9)
        self.assertEqual(m["coverage"]["reached"], len(E.Atlas.of(E.births(self.tmp)).cells))
        self.assertEqual(len(m["trend"]), 3)
        self.assertIn("births heard", E.words(m))


class TestCurious(Pop):
    def test_off_by_default_breeding_is_exactly_as_before(self):
        pop = self.pop
        for i in range(4):
            add(pop, f"l{i}", desc(150 + 100 * i, 3 + i))
        self.assertEqual(DEFAULTS["curious_every"], 0)
        c = {**DEFAULTS, "fresh_blood_every": 0}
        a = make_next(pop, np.random.default_rng(5), c, None)
        pop.state["counter"] -= 1                                    # the same id again
        b = make_child(pop, np.random.default_rng(5), c)
        self.assertEqual(a, b)

    def test_a_curious_child_comes_from_an_empty_corners_best(self):
        pop = self.pop
        add(pop, "home", desc(200, 4.0))                             # the living: dark, breathing
        add(pop, "rare", desc(600, 10.0, 0.6, 0.09), 0.9, living=False)       # heard twice, nothing lives there
        add(pop, "rare2", desc(600, 10.0, 0.6, 0.09), 0.8, living=False)
        add(pop, "weak", desc(120, 2.0, 0.2, 0.05), 0.5, living=False)        # its corner's best is under GOOD
        add(pop, "lost", desc(300, 6.0, 0.2, 0.05), 0.9, living=False)
        (pop.archive_dir / "lost.toml").unlink()                     # no genome on disk: it can't be bred from
        pop.save()
        at = atlas_of(pop)
        for seed in range(6):
            child, parents, notes = make_curious(pop, np.random.default_rng(seed), at)
            self.assertEqual(parents, ["rare"])
            self.assertTrue(notes[0].startswith("curious: from rare"))
            self.assertEqual(child["parents"], ["rare"])
            self.assertEqual(child["generation"], 1 + pop.lineage["rare"]["generation"])
            G.validate(child)
        c = {**DEFAULTS, "fresh_blood_every": 0, "curious_every": 2}
        pop.state["counter"] = 0
        kinds = []
        for _ in range(4):
            kinds.append(make_next(pop, np.random.default_rng(1), c, at)[2][0].startswith("curious"))
        self.assertEqual(kinds, [False, True, False, True])          # every 2nd
        add(pop, "settler", desc(600, 10.0, 0.6, 0.09))              # now something lives there
        self.assertIsNone(make_curious(pop, np.random.default_rng(0), atlas_of(pop)))
        self.assertFalse(make_next(pop, np.random.default_rng(1), {**c, "curious_every": 1}, atlas_of(pop))[2][0]
                         .startswith("curious"))                     # no corner left: it breeds as usual


class TestShadow(unittest.TestCase):
    def m(self, novelty=0.07, repeats=0.2, stale=50, distance=0.45):
        return {"trend": [{"novelty": novelty, "repeats": repeats}],
                "coverage": {"births_since_new_cell": stale}, "diversity": {"living_distance": distance}}

    def test_it_holds_presses_one_notch_and_eases(self):
        self.assertEqual(E.shadow(self.m(), 0)["action"], "hold")
        self.assertEqual(E.shadow(self.m(novelty=0.03), 0)["action"], "hold")             # one measure alone: hold
        s = E.shadow(self.m(novelty=0.03, repeats=0.6), 0)
        self.assertEqual((s["action"], s["curious_every"]), ("more curiosity", 50))       # one notch
        self.assertEqual(E.shadow(self.m(novelty=0.03, repeats=0.6, stale=900, distance=0.2), 50)["curious_every"], 25)
        self.assertEqual(E.shadow(self.m(novelty=0.03, repeats=0.6), 10)["action"], "hold")   # never past the bound
        s = E.shadow(self.m(novelty=0.09, repeats=0.1), 25)
        self.assertEqual((s["action"], s["curious_every"]), ("less curiosity", 50))       # healthy: do less
        self.assertEqual(E.shadow(self.m(novelty=None), 0)["action"], "hold")             # too little to judge
        self.assertEqual(E.shadow({"births": 0}, 0)["action"], "hold")

    def test_its_only_control_is_curious_every(self):
        self.assertEqual(list(E.CONTROLS), ["curious_every"])
        for case in (self.m(), self.m(0.01, 0.9, 5000, 0.1), self.m(0.2, 0.0, 0, 0.9)):
            for now in (0, 50, 25, 10):
                s = E.shadow(case, now)
                self.assertEqual(set(s) - {"was"}, {"action", "why", "curious_every"})
                self.assertIn(s["curious_every"], (0, 50, 25, 10))


if __name__ == "__main__":
    unittest.main()
