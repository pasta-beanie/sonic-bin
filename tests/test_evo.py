"""Ambient genomes, variation, fitness and the population (5 Dec; the chip-era tests are at git tag
before-retire-chip). All tests use temporary folders: the real evo/ population is never touched."""
import copy
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.config import ROOT
from sonic_bin.evo import genome as G
from sonic_bin.evo.breeder import DEFAULTS, breed_one, disk_over, seed_population
from sonic_bin.evo.fitness import evaluate
from sonic_bin.evo.operators import crossover, mutate
from sonic_bin.evo import audition
from sonic_bin.evo.population import Population
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = sorted((ROOT / "evo" / "founders").glob("*.toml"))
CEILING = 10 ** (-1 / 20) + 1e-6


def founders():
    return [G.validate(G.load(f))[0] for f in FOUNDERS]


def play(g, secs=8.0, **kw):
    return render(audition.instance(g), secs, capture_pre=False, **kw)


class TestGenomes(unittest.TestCase):
    def test_founders_are_valid_and_play_safely(self):
        self.assertGreaterEqual(len(FOUNDERS), 6)
        for g in founders():
            r = play(g, 6.0)
            self.assertTrue(np.isfinite(r.audio).all(), g["id"])
            self.assertLessEqual(float(np.abs(r.audio).max()), CEILING)
            self.assertFalse(r.engine.bus.muted)

    def test_validation_rejects_broken_genomes(self):
        base = founders()[0]
        for breakage in (lambda g: g["pad"].update(wave="laser"),
                         lambda g: g["tuning"].update(mode="locrian-ish"),
                         lambda g: g["texture"].update(pitch_ratios=[]),
                         lambda g: g.update(drone=[1, 2]),
                         lambda g: g.update(layer=[{"voice": "kick"}]),          # a retired chip genome
                         lambda g: [g[c].update(level=0.0, **({"field_level": 0.0} if c == "texture" else {}))
                                    for c in G.COMPONENTS]):                     # silent
            g = copy.deepcopy(base)
            breakage(g)
            with self.assertRaises(G.GenomeError):
                G.validate(g)

    def test_validation_clamps_into_the_permanent_limits(self):
        g = copy.deepcopy(founders()[1])
        g["tuning"]["root_hz"] = 999
        g["pad"]["level"] = 5.0
        g["space"]["feedback"] = 0.99
        g["pad"]["copies"] = 40
        v, repairs = G.validate(g)
        self.assertEqual(v["tuning"]["root_hz"], 82.0)
        self.assertEqual(v["pad"]["level"], 0.6)
        self.assertEqual(v["space"]["feedback"], 0.8)
        self.assertEqual(v["pad"]["copies"], 4)
        self.assertTrue(repairs)

    def test_same_genome_and_seed_same_sound(self):
        g = founders()[3]
        a, b = play(g), play(g)
        self.assertTrue(np.array_equal(a.audio, b.audio))

    def test_it_is_judged_as_it_is_heard_live(self):
        """6 Dec (s4w): the pre-listen plays the organism in the ambient world, as the live group does:
        the world's levels (the pad at the world's -10 dB), its ceiling, all four parts from the first bar."""
        from sonic_bin.nodes.group import db
        from sonic_bin.styles import REGISTRY
        world = REGISTRY["ambient"]
        inst = audition.instance(founders()[0])
        render(inst, 2.0, capture_pre=False)
        grp = inst.ctx.state.group
        self.assertEqual(grp.style_name, "ambient")
        self.assertEqual({s.entered for s in grp.seats.values()}, {0})                          # all in, no opening build
        self.assertAlmostEqual(grp.seats["pad"].node.part.gain, db(world.gains_db["pad"]))
        self.assertEqual(grp.seats["texture"].node.part.world.ceiling, world.ceiling)
        self.assertEqual(list(grp.spec.styles), ["ambient"])                     # only its world's washes are made

    def test_the_judge_hears_configs_world_overrides_as_live_does(self):
        """config.toml's [nodes] gains_db and [nodes.styles] reach the audition, as they reach the live set."""
        from sonic_bin.nodes.group import db
        from sonic_bin.styles import REGISTRY
        cfg = {"nodes": {"gains_db": {"pad": -2.0}, "styles": {"ambient": {"gains_db": {"pad": -5.0}, "bright": 0.3}}}}
        inst = audition.instance(founders()[0], cfg=cfg)
        render(inst, 1.0, capture_pre=False)
        grp = inst.ctx.state.group
        self.assertAlmostEqual(grp.seats["pad"].node.part.gain, db(-5.0 - 2.0))
        self.assertEqual(grp.style.bright, 0.3)
        self.assertNotEqual(REGISTRY["ambient"].bright, 0.3)

    def test_any_genome_hot_swaps_on_a_bar_line(self):
        fs = founders()
        a = audition.instance(fs[0])
        b = audition.instance(fs[2])
        r = render(a, 10.0, preroll=0.0, capture_pre=False, commands=[(1.0, ("swap", b))])
        swaps = [e for e in r.events if e[1] == "piece"]
        self.assertEqual(swaps[1][2], fs[2]["id"])
        bar = SR * 4                                         # the ambient clock: 60 bpm, 4 s bars
        x = swaps[1][0] / bar
        self.assertLess(abs(x - round(x)) * bar, 1.0)
        self.assertTrue(np.isfinite(r.audio).all())


class TestRelisten(unittest.TestCase):
    def test_the_living_judged_under_older_rules_are_listened_to_again_once(self):
        import types
        from unittest import mock
        from sonic_bin.evo import breeder
        from sonic_bin.evo.fitness import SCORING_VERSION
        pre = {"a": {"version": "s4"}, "b": {"version": SCORING_VERSION}, "c": {}}
        added = []
        pop = types.SimpleNamespace(state={"living": ["a", "b", "c"]}, latest_prelisten=lambda g: pre[g],
                                    genome=lambda g: {"id": g}, save=lambda: None,
                                    add_fitness=lambda gid, kind, v, **kw: added.append((gid, kind, v, kw["version"])))
        F = {"total": 0.7, "components": {}, "descriptors": {}, "notes": [], "version": SCORING_VERSION}
        with mock.patch.object(breeder, "evaluate", lambda g, s, world=None: F):
            self.assertEqual(breeder.relisten_stale(pop), ["a", "c"])
        self.assertEqual(added, [("a", "prelisten", 0.7, SCORING_VERSION), ("c", "prelisten", 0.7, SCORING_VERSION)])


class TestVariation(unittest.TestCase):
    def test_offspring_are_always_valid_and_playable(self):
        fs = founders()
        rng = np.random.default_rng(3)
        for i in range(200):
            if rng.random() < 0.4:
                a, b = rng.choice(len(fs), 2, replace=False)
                g, _ = crossover(fs[a], fs[b], rng)
            else:
                g, _ = mutate(fs[int(rng.integers(len(fs)))], rng)
            g["id"] = f"t{i}"
            v, rep = G.validate(tomllib.loads(G.dumps(g)))
            self.assertEqual(rep, [], f"offspring {i} needed repair: {rep}")
            audition.piece(v)

    def test_mutation_takes_small_steps(self):
        rng = np.random.default_rng(5)
        keys = set()
        for f in founders():
            g = copy.deepcopy(f)
            for _ in range(40):
                old = g
                g, notes = mutate(g, rng, 1)
                self.assertTrue(notes)
                changed = [s for s in G.SCHEMA if g[s] != old[s]]
                self.assertLessEqual(len(changed), 2, notes)          # one change (and its repair) at a time
                keys.add(round(g["tuning"]["root_hz"], 1))
            audition.piece(g)
        self.assertGreater(len(keys), 5)                               # keys wander by fourths and fifths

    def test_a_single_change_always_changes_the_genome(self):
        # a nudge at its bound used to come back unchanged (about 1 child in 20): such draws are redrawn now
        for g0 in founders():
            text = G.dumps(g0)
            for s in range(60):
                g, _ = mutate(g0, np.random.default_rng(s), 1)
                self.assertNotEqual(G.dumps(g), text, f"seed {s} returned the parent unchanged")

    def test_crossover_takes_whole_sections_from_each_parent(self):
        fs = founders()
        rng = np.random.default_rng(8)
        for _ in range(50):
            a, b = rng.choice(len(fs), 2, replace=False)
            g, notes = crossover(fs[a], fs[b], rng)
            src = ["a" if g[s] == fs[a][s] else "b" if g[s] == fs[b][s] else "?" for s in G.SCHEMA]
            self.assertNotIn("?", src, notes)                          # never half one, half the other
            self.assertTrue(notes[0].startswith("crossover:"))

    def test_the_best_parents_take_small_steps_and_the_weakest_bold_ones(self):
        from unittest import mock
        from sonic_bin.evo import breeder as B
        tmp = Path(tempfile.mkdtemp())
        try:
            pop = Population(tmp)
            for i, g in enumerate(founders()[:6]):
                g = {**g, "id": f"g{i:05d}"}
                pop.record(g, [], [], {"total": 0.4 + 0.1 * i}, "living")
                pop.add_living(g)
            score = {f"g{i:05d}": 0.4 + 0.1 * i for i in range(6)}
            asked = []
            real = B.mutate
            with mock.patch.object(Population, "selection", lambda self, gid: score[gid]), \
                    mock.patch.object(B, "mutate", lambda g, rng, n=None: (asked.append(n), real(g, rng, n))[1]):
                cfg = {**DEFAULTS, "crossover": 0.0}
                for best in (True, False):
                    asked.clear()
                    with mock.patch.object(B, "pick_parent", lambda *a, **k: "g00005" if best else "g00000"):
                        rng = np.random.default_rng(3)
                        notes = [B.make_child(pop, rng, cfg)[2][0] for _ in range(40)]
                    if best:
                        self.assertTrue(set(asked) <= {1, 2})
                        top_mean = sum(asked) / len(asked)
                        self.assertEqual(notes[0], "small steps: a parent in the top third of the pool")
                    else:
                        self.assertGreater(sum(asked) / len(asked), top_mean + 1.0)
                        self.assertEqual(notes[0], "bold steps: a parent in the bottom third of the pool")
                self.assertEqual(B.standing(pop, "g00002"), "middle")
                B.make_child(pop, np.random.default_rng(1), {**cfg, "adaptive_mutation": False})
                self.assertIsNone(asked[-1])                                  # switched off: the old mix
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_adaptive_steps_keep_the_old_average_under_the_tournament(self):
        """Tournament of 3 from 16 (no repeats): how often the winner is in each third, and the
        average number of changes a mutated child gets; it was 1.75 before adaptive mutation."""
        from math import comb
        from sonic_bin.evo import breeder as B
        n, k = 16, DEFAULTS["tournament"]
        third = {i: "top" if i / (n - 1) > 2 / 3 else "bottom" if i / (n - 1) < 1 / 3 else "middle" for i in range(n)}
        p_win = {i: comb(i, k - 1) / comb(n, k) for i in range(n)}             # i is the best of the k drawn
        mean = sum(p * np.mean(B.STEPS[third[i]]) for i, p in p_win.items())
        self.assertAlmostEqual(sum(p_win.values()), 1.0)
        self.assertAlmostEqual(mean, 1.75, delta=0.03)
        self.assertLess(np.mean(B.STEPS["top"]), np.mean(B.STEPS["middle"]))
        self.assertLess(np.mean(B.STEPS["middle"]), np.mean(B.STEPS["bottom"]))

    def test_an_offspring_still_sounds_safe(self):
        rng = np.random.default_rng(9)
        g, _ = mutate(founders()[4], rng, 3)
        g["id"] = "child"
        r = play(g, 6.0)
        self.assertTrue(np.isfinite(r.audio).all())
        self.assertLessEqual(float(np.abs(r.audio).max()), 10 ** (-1 / 20) + 1e-6)

    def test_a_living_organism_whose_genome_file_is_gone_is_never_a_parent(self):
        from sonic_bin.evo import breeder as B
        from sonic_bin.evo.population import genome_path
        tmp = Path(tempfile.mkdtemp())
        try:
            pop = Population(tmp)
            for i, g in enumerate(founders()[:5]):
                g = {**g, "id": f"g{i:05d}"}
                pop.record(g, [], [], {"total": 0.4 + 0.1 * i}, "living")
                pop.add_living(g)
            genome_path(tmp, "g00003").unlink()
            rng = np.random.default_rng(5)
            cfg = {**DEFAULTS, "crossover": 0.0}
            for _ in range(60):
                child, parents, _ = B.make_child(pop, rng, cfg)
                self.assertNotIn("g00003", parents)
            self.assertIn("g00003", pop.state["living"])      # skipped, not deleted
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_crossover_with_no_second_parent_left_falls_back_to_mutation(self):
        from sonic_bin.evo import breeder as B
        from sonic_bin.evo.population import genome_path
        tmp = Path(tempfile.mkdtemp())
        try:
            pop = Population(tmp)
            for i, g in enumerate(founders()[:2]):
                g = {**g, "id": f"g{i:05d}"}
                pop.record(g, [], [], {"total": 0.4 + 0.1 * i}, "living")
                pop.add_living(g)
            genome_path(tmp, "g00001").unlink()           # only g00000 is left with a genome file
            rng = np.random.default_rng(3)
            cfg = {**DEFAULTS, "crossover": 1.0}
            for _ in range(20):
                child, parents, _ = B.make_child(pop, rng, cfg)
                self.assertEqual(parents, ["g00000"])
            self.assertIn("g00001", pop.state["living"])      # skipped, not deleted
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

class TestFitness(unittest.TestCase):
    def test_fitness_has_its_six_parts_and_a_gate(self):
        from sonic_bin.evo.fitness import WEIGHTS
        F = evaluate(founders()[1], 25.0)
        self.assertEqual(set(F["components"]), {"warmth", "swell", "drift", "space", "calm", "cohesion"})
        self.assertEqual(set(WEIGHTS), set(F["components"]))
        self.assertAlmostEqual(sum(WEIGHTS.values()), 1.0)
        self.assertTrue(0 < F["total"] <= 1)
        silent = copy.deepcopy(founders()[0])
        for c in G.COMPONENTS:
            silent[c]["level"] = 0.0
        silent["texture"]["field_level"] = 0.0
        self.assertEqual(evaluate(silent, 12.0)["total"], 0.0)      # nothing to hear -> gated out


class TestPopulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "evo" / "founders", cls.tmp / "founders")
        cls.pop = Population(cls.tmp, pop_max=5)
        seed_population(cls.pop, cls.tmp / "founders", seconds=12.0)
        rng = np.random.default_rng(2)
        cls.births = [breed_one(cls.pop, rng, dict(DEFAULTS, prelisten_s=12.0, min_fitness=0.2), set()) for _ in range(6)]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_population_is_bounded_and_nothing_is_deleted(self):
        p = self.pop
        self.assertLessEqual(len(p.state["living"]), 5)
        on_disk = {f.stem for d in ("genomes", "archive") for f in (self.tmp / d).glob("*.toml")}
        self.assertEqual(set(p.lineage), on_disk)               # every genome ever made still has its file
        for gid in p.state["living"]:
            self.assertTrue((self.tmp / "genomes" / f"{gid}.toml").exists())

    def test_lineage_records_parents_mutations_generation_fitness(self):
        p = self.pop
        for gid, fit, parents, notes, status in self.births:
            L = p.lineage[gid]
            self.assertEqual(L["parents"], parents)
            self.assertTrue(L["mutations"])
            self.assertEqual(L["generation"], 1 + max(p.lineage[x]["generation"] for x in parents))
            self.assertEqual(L["fitness"][0]["kind"], "prelisten")
            self.assertIn(L["status"], ("living", "archived", "rejected"))

    def test_taste_and_health_change_fitness(self):
        p = self.pop
        gid = p.state["living"][0]
        f0 = p.fitness(gid)
        p.state["votes"][gid] = 1
        self.assertAlmostEqual(p.fitness(gid), min(1.5, f0 + 0.15), places=6)
        p.state["votes"][gid] = -1
        self.assertAlmostEqual(p.fitness(gid), max(0.0, f0 - 0.25), places=6)
        p.state["votes"][gid] = 0
        p.state["unhealthy"].append(gid)
        self.assertEqual(p.fitness(gid), 0.0)
        p.state["unhealthy"].remove(gid)

    def test_bookmarks_are_permanent_copies(self):
        gid = self.pop.state["living"][-1]
        self.pop.bookmark(gid)
        self.assertTrue((self.tmp / "bookmarks" / f"{gid}.toml").exists())
        self.assertIn(gid, self.pop.state["bookmarks"])

    def test_disk_cap_pauses_breeding(self):
        self.assertTrue(disk_over(self.pop, {"max_disk_mb": 0.001}))
        self.assertFalse(disk_over(self.pop, {"max_disk_mb": 10_000}))


class TestDamagedRecord(unittest.TestCase):
    def test_a_torn_lineage_is_kept_aside_and_never_saved_over(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "lineage.json").write_text('{"g00001": {"parents": [], "fitn')
            with self.assertRaises(RuntimeError):
                Population(tmp)
            self.assertEqual((tmp / "lineage.json").read_text(), '{"g00001": {"parents": [], "fitn')
            self.assertEqual(len(list(tmp.glob("lineage.json.damaged-*"))), 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_torn_state_does_not_restart_the_id_counter(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "state.json").write_text('{"counter": 7, "li')
            with self.assertRaises(RuntimeError):
                Population(tmp)
            self.assertEqual((tmp / "state.json").read_text(), '{"counter": 7, "li')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_next_id_skips_an_id_already_on_disk(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "genomes").mkdir()
            (tmp / "genomes" / "g00001.toml").write_text("")
            self.assertEqual(Population(tmp).next_id(), "g00002")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
