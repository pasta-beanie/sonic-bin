"""Phase 6.5: genomes, variation, fitness, population, live evolution and its guardrails.
All tests use temporary folders: the real evo/ population is never touched."""
import copy
import shutil
import tempfile
import time
import tomllib
import types
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.config import ROOT, defaults
from sonic_bin.cyber.effectors import GLOBAL_LIMITS
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.evo import genome as G
from sonic_bin.evo.breeder import DEFAULTS, breed_one, disk_over, seed_population
from sonic_bin.evo.fitness import evaluate
from sonic_bin.evo.operators import crossover, mutate
from sonic_bin.evo.organism import build_module
from sonic_bin.evo.population import Population
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = sorted((ROOT / "evo" / "founders").glob("*.toml"))


def founders():
    return [G.validate(G.load(f))[0] for f in FOUNDERS]


def play(g, secs=8.0, **kw):
    return render(PieceInstance(build_module(g), None, SR, defaults()["safety"]), secs, capture_pre=False, **kw)


class TestGenomes(unittest.TestCase):
    def test_founders_are_valid_and_play_safely(self):
        self.assertGreaterEqual(len(FOUNDERS), 6)
        for g in founders():
            r = play(g, 6.0)
            self.assertTrue(np.isfinite(r.audio).all(), g["id"])
            self.assertLessEqual(float(np.abs(r.audio).max()), 10 ** (-1 / 20) + 1e-6)
            self.assertFalse(r.engine.bus.muted)

    def test_validation_rejects_broken_genomes(self):
        base = founders()[0]
        for breakage in (lambda g: g["layer"][0].update(voice="laser"),
                         lambda g: g["cyber"]["effectors"].update(warp=[1, 0, 2, 1]),
                         lambda g: g["cyber"]["regulators"].append(["density", "nowhere", 1, 1, 0.1]),
                         lambda g: g["cyber"]["targets"].update(happiness=[0.5, 0.1]),
                         lambda g: g.update(layer=[])):
            g = copy.deepcopy(base)
            breakage(g)
            with self.assertRaises(G.GenomeError):
                G.validate(g)

    def test_validation_clamps_into_the_permanent_limits(self):
        g = copy.deepcopy(founders()[1])
        g["bpm"] = 999
        g["layer"][0]["level"] = 5.0
        g["cyber"]["effectors"]["delay_feedback"] = [0.99, 0.0, 3.0, 50.0]
        g["cyber"]["effectors"]["bpm"] = [120, 1, 9999, 999]
        v, repairs = G.validate(g)
        self.assertEqual(v["bpm"], 220.0)
        self.assertEqual(v["layer"][0]["level"], 0.6)
        self.assertLessEqual(v["cyber"]["effectors"]["delay_feedback"][2], GLOBAL_LIMITS["delay_feedback"][1])
        self.assertLessEqual(v["cyber"]["effectors"]["bpm"][2], GLOBAL_LIMITS["bpm"][1])
        self.assertTrue(repairs)

    def test_same_genome_and_seed_same_sound(self):
        g = founders()[3]
        a, b = play(g), play(g)
        self.assertTrue(np.array_equal(a.audio, b.audio))
        self.assertEqual(a.events, b.events)

    def test_any_genome_hot_swaps_on_a_bar_line(self):
        fs = founders()
        a = PieceInstance(build_module(fs[0]), None, SR, defaults()["safety"])
        b = PieceInstance(build_module(fs[2]), None, SR, defaults()["safety"])
        r = render(a, 6.0, preroll=0.0, capture_pre=False, commands=[(1.0, ("swap", b))])
        swaps = [e for e in r.events if e[1] == "piece"]
        self.assertEqual(swaps[1][2], fs[2]["id"])
        bar = 48000 * 60 * 4 / fs[0]["bpm"]
        x = swaps[1][0] / bar
        self.assertLess(abs(x - round(x)) * bar, 1.0)       # within a sample of a bar line (bars are not whole samples)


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
            v, _ = G.validate(tomllib.loads(G.dumps(g)))
            build_module(v)
            for name, (d, lo, hi, rate) in v["cyber"]["effectors"].items():
                gl = GLOBAL_LIMITS.get(name)
                if gl:
                    self.assertTrue(gl[0] <= lo <= hi <= gl[1] and rate <= gl[2], name)

    def test_harmony_evolves_by_small_steps(self):
        from sonic_bin.evo.operators import SCALE_NOTES, op_harmony
        rng = np.random.default_rng(5)
        sizes, chords = set(), set()
        for f in founders():
            g = copy.deepcopy(f)
            for i in range(60):                          # sixty generations of harmonic mutation only
                op_harmony(g, rng)
                g, _ = G.validate(g)
                if g["tuning"]["system"] in ("just", "equal"):
                    rs = g["tuning"]["ratios"]
                    self.assertEqual(rs, sorted(rs))
                    self.assertEqual(rs[0], 1.0)
                    self.assertTrue(SCALE_NOTES[0] <= len(rs) <= SCALE_NOTES[1] or i < 3, rs)
                    sizes.add(len(rs))
                chords |= {tuple(L["degrees"]) for L in g["layer"] if "degrees" in L}
            build_module(g)
        self.assertGreaterEqual(len(sizes), 4)          # scales grow and shrink, no longer only 4 or 5 notes
        self.assertGreater(len(chords), 20)

    def test_every_offspring_carries_a_beat_backbone_in_every_section(self):
        fs = founders()
        rng = np.random.default_rng(8)
        for i in range(120):
            if rng.random() < 0.4:
                a, b = rng.choice(len(fs), 2, replace=False)
                g, _ = crossover(fs[a], fs[b], rng)
            else:
                g, _ = mutate(fs[int(rng.integers(len(fs)))], rng)
            kicks = [L["name"] for L in g["layer"] if L["voice"] == "kick"]
            self.assertTrue(kicks, f"offspring {i} has no beat")
            for sec in g["form"]["sections"]:
                if sec["layers"]:
                    self.assertTrue(set(kicks) & set(sec["layers"]), f"offspring {i}: section {sec['name']} drops the beat")

    def test_groove_accents_the_metre_and_rolls_fill_the_step(self):
        base = copy.deepcopy(founders()[0])
        base["form"] = {"sections": []}
        base["cyber"]["regulators"] = []                   # nothing moves activity: every step fires
        base["cyber"]["targets"] = {}
        base["layer"] = [{"name": "hat", "voice": "click", "level": 0.2, "pan": "alternate",
                          "pattern": {"kind": "prob", "p": 1.0}}]
        plain = G.validate(dict(base, id="plain"))[0]
        grooved = copy.deepcopy(plain)
        grooved["id"] = "grooved"
        grooved["layer"][0]["groove"] = {"accent": 1.0, "roll": 0.6, "roll_n": 4}
        grooved = G.validate(grooved)[0]

        def onsets(g):
            r = play(g, 6.0)
            return [(e[0], e[3]) for e in r.events if len(e) > 3 and e[1] == "onset" and e[4] == "hat"], r

        a, ra = onsets(plain)
        b, rb = onsets(grooved)
        self.assertGreater(len(b), len(a) * 1.5)          # rolls add repeats
        step = rb.engine.transport.step_len
        gaps = np.diff([t for t, _ in b])
        self.assertTrue(np.any(gaps < step * 0.4))          # some hits sit inside one step (a roll of 4)
        self.assertTrue(np.isfinite(rb.audio).all())
        amps = {round(v, 4) for _, v in b}
        self.assertGreater(max(amps), 0.2 * 1.4)            # downbeats louder ...
        self.assertLess(min(amps), 0.2 * 0.6)              # ... weak steps and roll tails softer
        self.assertEqual(len({round(v, 4) for _, v in a}), 1)   # without a groove every hit is the same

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


class TestFitness(unittest.TestCase):
    def test_fitness_has_its_six_parts_and_a_gate(self):
        from sonic_bin.evo.fitness import WEIGHTS
        F = evaluate(founders()[1], 25.0)
        self.assertEqual(set(F["components"]), {"sound", "homeostasis", "novelty", "structure", "recovery", "form"})
        self.assertEqual(set(WEIGHTS), set(F["components"]))
        self.assertAlmostEqual(sum(WEIGHTS.values()), 1.0)
        self.assertTrue(0 < F["total"] <= 1)
        silent = copy.deepcopy(founders()[0])
        for L in silent["layer"]:
            L["level"] = 0.0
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


class FakeStream:
    xruns = 0


class TestLiveEvolution(unittest.TestCase):
    def setUp(self):
        from sonic_bin.engine.audio import Engine
        from sonic_bin.evo.live import Evolution
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "evo" / "founders", self.tmp / "founders")
        pop = Population(self.tmp, pop_max=8)
        for g in founders()[:3]:
            pop.record(g, [], ["founder"], {"total": 0.5, "components": {}}, "living")
            pop.add_living(g)
        pop.state["bookmarks"] = [founders()[1]["id"]]
        pop.save()
        sess = types.SimpleNamespace(engine=Engine(SR, 4096, defaults()["safety"]), stream=FakeStream(), sr=SR,
                                     cfg=defaults())
        self.sess = sess
        self.evo = Evolution(sess, {"lifetime_bars": 2}, root=self.tmp)
        self.evo.ready = True

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def drain(self):
        out = []
        while True:
            try:
                out.append(self.evo.inq.get(timeout=0.2))
            except Exception:
                return out

    def test_first_pick_is_the_bookmark_and_degradation_reverts(self):
        e = self.sess.engine
        self.evo.poll()
        self.assertEqual(self.evo.current, founders()[1]["id"])           # starts from the last bookmark
        for _ in range(40):
            e.render(512)
        self.evo.current = founders()[0]["id"]                             # pretend another one is playing ...
        e.bus.muted, e.bus.mute_reason = True, "runaway level"             # ... and it ran away
        self.evo.poll()
        msgs = self.drain()
        self.assertIn(("unhealthy", founders()[0]["id"], "safety mute: runaway level"), msgs)
        self.assertEqual(self.evo.current, founders()[1]["id"])            # back on the bookmark
        cmds = list(e.commands.drain())
        self.assertIn(("reset_safety",), cmds)

    def test_votes_reach_the_breeder(self):
        self.evo.poll()
        self.evo.vote(+1)
        self.evo.vote(-1)
        self.evo.bookmark()
        msgs = [m for m in self.drain() if m[0] in ("vote", "bookmark")]
        gid = self.evo.current
        self.assertEqual(msgs, [("vote", gid, 1), ("vote", gid, -1), ("bookmark", gid)])

    def test_turn_progress_follows_the_lifetime_and_votes(self):
        e = self.sess.engine
        self.evo.poll()
        self.assertIsNone(self.evo.turn())                  # chosen, not sounding yet
        for _ in range(40):
            e.render(512)
        self.evo.poll()
        done, of = self.evo.turn()
        self.assertEqual(of, self.evo.lifetime)            # the form-dependent lifetime poll() ends it by
        self.assertTrue(0 <= done <= of)
        self.evo.vote(+1)
        self.assertEqual(self.evo.turn()[1], of + 16)      # a like makes the turn longer
        self.evo.vote(-1)
        self.assertLessEqual(self.evo.turn()[1], int(done) + 2)   # a dislike cuts it short

    def test_next_moves_on_at_the_next_bar_without_a_vote(self):
        e = self.sess.engine
        self.evo.poll()
        for _ in range(40):
            e.render(512)
        self.evo.poll()
        gid = self.evo.current
        self.evo.skip()
        done, of = self.evo.turn()
        self.assertEqual(of, e.cur_bar - self.evo.started_bar + 1)          # ends on the next bar line
        self.assertFalse([m for m in self.drain() if m[0] == "vote"])     # and says nothing about taste
        while e.cur_bar - self.evo.started_bar < of:
            e.render(512)
        self.evo.poll()
        self.assertNotEqual(self.evo.current, gid)

    def test_training_mode_auditions_unheard_organisms_briefly(self):
        from sonic_bin.evo.live import TRAINING_BARS
        e = self.sess.engine
        self.evo.poll()
        first = self.evo.current
        self.evo.toggle_training()
        for _ in range(40):
            e.render(512)
        self.evo.poll()
        self.assertLessEqual(self.evo.lifetime, max(TRAINING_BARS, e.cur_bar - self.evo.started_bar + 1))
        self.evo.vote(+1)
        self.assertLessEqual(self.evo.turn()[1], TRAINING_BARS)      # a like rates, it does not extend
        heard = {first}
        for _ in range(2):                                         # the other two living, each heard once
            nxt = self.evo.choose(exclude=self.evo.current)
            self.assertNotIn(nxt, heard)
            self.evo.play(nxt, "next")
            heard.add(nxt)
            self.assertEqual(self.evo.lifetime, TRAINING_BARS)


class TestTreeSlice(unittest.TestCase):
    def test_recent_is_bounded_newest_first_and_skips_rejected(self):
        from sonic_bin.evo.tree import recent

        def r(gid, parent, born, status, parent2=""):
            return {"id": gid, "parent": parent, "parent2": parent2, "gen": born, "born": born, "status": status}
        rs = [r("a", "", 0, "archived"), r("b", "a", 1, "archived"), r("c", "b", 2, "archived"),
              r("d", "c", 3, "alive", parent2="a"), r("e", "c", 4, "alive"), r("x", "c", 5, "rejected"),
              r("old", "", 0.5, "archived")]
        full = recent(rs, playing="old")
        self.assertNotIn("x", [n[0] for n in full])
        self.assertIn(["old", "", "", 0.5, False], full)    # the playing organism always shows
        self.assertEqual([n[0] for n in full], sorted([n[0] for n in full], key=lambda g: [q for q in rs if q["id"] == g][0]["born"]))
        small = recent(rs, limit=3)
        self.assertEqual({n[0] for n in small}, {"c", "d", "e"})   # the living, then the nearest ancestors
        self.assertEqual([n for n in small if n[0] == "c"][0][1], "")      # its parent is cut off: a root
        self.assertEqual([n for n in small if n[0] == "d"][0][4], True)


if __name__ == "__main__":
    unittest.main()
