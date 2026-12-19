"""Breeding (ambient genomes since 5 Dec): faster evolution, the taste model, diversity, records,
learning taste. Temporary folders only: the real evo/ population is never touched."""
import copy
import json
import multiprocessing as mp
import shutil
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.config import ROOT
from sonic_bin.evo import genome as G
from sonic_bin.evo.breeder import DEFAULTS, evaluate_staged, make_fresh, seed_population
from sonic_bin.evo.operators import mutate
from sonic_bin.evo import audition
from sonic_bin.evo.population import Population
from sonic_bin.evo.taste import (CLAUDE_WEIGHT, FEATURES, MAX_WEIGHT, MIN_ACCURACY, TasteModel, factor,
                                  gate, refresh, votes)
from sonic_bin.tools.offline import render


def twin(pop, gid: str, suffix: str) -> str:
    """A copy of an organism under a new id with the same pre-listen (so the same features):
    the taste model counts one vote per voter per organism, so a test that needs many votes
    needs many organisms."""
    cid = f"{gid}_{suffix}"
    pop.lineage[cid] = copy.deepcopy({**pop.lineage[gid], "fitness": [pop.latest_prelisten(gid)]})
    g = pop.genome(gid)
    g["id"] = cid
    G.save(g, pop.archive_dir / f"{cid}.toml")
    return cid

SR = 48000
FOUNDERS = ROOT / "evo" / "founders"
FEW = ("abyss", "frost", "moss", "nebula")       # four founders, one per family: quick to seed


def founder(name):
    return G.validate(G.load(FOUNDERS / f"{name}.toml"))[0]


def few_founders(dest: Path) -> Path:
    (dest / "founders").mkdir(parents=True, exist_ok=True)
    for n in FEW:
        shutil.copy2(FOUNDERS / f"{n}.toml", dest / "founders" / f"{n}.toml")
    return dest / "founders"


def play(g, secs, **kw):
    return render(audition.instance(g), secs, capture_pre=False, **kw)


class TestFaster(unittest.TestCase):
    def test_quick_listen_rejects_early(self):
        g = founder("moss")
        for sec in ("drone", "pad", "texture", "accents"):
            g[sec]["level"] = 0.0
        g["texture"]["field_level"] = 0.0
        t = time.time()
        F = evaluate_staged(g, 4.0, 30.0, 0.3)
        self.assertEqual(F["stage"], "quick")
        self.assertLess(time.time() - t, 8.0)                 # never ran the full 30 s listen

    def test_parallel_helpers_breed_continuously(self):
        from sonic_bin.evo.breeder import main
        tmp = Path(tempfile.mkdtemp())
        few_founders(tmp)
        cfg = dict(DEFAULTS, workers=2, prelisten_s=10.0, quick_s=4.0, duty=1.0, interval_s=0.2, population=8)
        ctx = mp.get_context("spawn")
        inq, outq = ctx.Queue(), ctx.Queue()
        p = ctx.Process(target=main, args=(inq, outq, cfg, str(tmp)))
        p.start()
        try:
            while outq.get(timeout=120)[0] != "ready":
                pass
            t0, born = time.time(), 0
            while time.time() - t0 < 25:
                try:
                    if outq.get(timeout=1)[0] == "born":
                        born += 1
                except Exception:
                    pass
            self.assertGreaterEqual(born, 5)
            st = json.loads((tmp / "state.json").read_text())
            self.assertLessEqual(len(st["living"]), 8)
        finally:
            inq.put(("quit",))
            p.join(15)
            if p.is_alive():
                p.terminate()
            shutil.rmtree(tmp, ignore_errors=True)


    def test_live_session_breeder_actually_breeds(self):
        """The live path (Evolution.start) must breed too: a daemon breeder cannot start helpers."""
        import types
        from sonic_bin.evo.live import Evolution
        tmp = Path(tempfile.mkdtemp())
        few_founders(tmp)
        evo = Evolution(types.SimpleNamespace(), dict(workers=2, prelisten_s=10.0, quick_s=4.0, duty=1.0,
                                                      interval_s=0.2, population=8), root=tmp)
        evo.start()
        try:
            born, logs, ready, t0 = 0, [], False, time.time()
            while time.time() - t0 < 150 and born < 3:
                try:
                    m = evo.outq.get(timeout=1)
                except Exception:
                    continue
                ready = ready or m[0] == "ready"
                born += ready and m[0] == "born"          # offspring only, not the founders being set up
                if m[0] == "log":
                    logs.append(m[1])
            self.assertGreaterEqual(born, 3, logs[-3:])
            import os
            import subprocess
            helpers = [int(x) for x in subprocess.run(["pgrep", "-P", str(evo.proc.pid)], capture_output=True,
                                                      text=True).stdout.split()]
            self.assertTrue(helpers)                       # mid-listen right now
        finally:
            evo.stop()
            shutil.rmtree(tmp, ignore_errors=True)
        time.sleep(1.5)                                    # helpers leave once the breeder is gone
        for h in helpers:
            with self.assertRaises(ProcessLookupError):
                os.kill(h, 0)


class TestReseed(unittest.TestCase):
    def test_no_founder_is_listened_to_when_every_niche_is_full(self):
        from unittest import mock
        from sonic_bin.evo import breeder as B
        tmp = Path(tempfile.mkdtemp())
        try:
            founders_dir = few_founders(tmp)
            pop = Population(tmp, pop_max=8)
            with mock.patch.object(Population, "niche_counts", lambda self: {n: 2 for n in self.NICHES}), \
                    mock.patch.object(B, "evaluate", return_value={"gate": 1, "total": 0.5}) as ev:
                self.assertEqual(B.reseed_niches(pop, founders_dir, seconds=5.0), [])
            self.assertEqual(ev.call_count, 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

class TestTaste(unittest.TestCase):
    def test_learns_a_synthetic_listener(self):
        rng = np.random.default_rng(0)
        X = rng.uniform(0, 1, (60, len(FEATURES)))
        y = ((-2.5 * (X[:, 0] - 0.5) + 2.0 * (X[:, 2] - 0.5) + rng.normal(0, 0.5, 60)) > 0).astype(float)
        m = TasteModel().fit(X[:30], y[:30])
        acc = np.mean([(m.predict(x) >= 0.5) == (t >= 0.5) for x, t in zip(X[30:], y[30:])])
        self.assertGreater(acc, 0.7)
        self.assertIn("darker", m.explain())
        self.assertIn("loudness that swells more", m.explain())

    def test_no_votes_no_influence_and_votes_lean_selection(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            few_founders(tmp)
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            refresh(pop)
            self.assertTrue(all(abs(factor(pop, g) - 1.0) < 1e-9 for g in pop.state["living"]))
            ids = sorted(pop.state["living"], key=lambda g: pop.descriptor(g)[0])     # by brightness
            for g in ids[:2]:
                pop.add_fitness(g, "vote", 1.0)          # likes the two darkest
            for g in ids[-2:]:
                pop.add_fitness(g, "vote", -1.0)         # dislikes the two brightest
            info = refresh(pop)
            self.assertEqual(info["votes"], 4)
            self.assertEqual(info["weight"], 0.0)        # too few votes: the gate stays shut
            self.assertTrue(all(factor(pop, g) == 1.0 for g in pop.state["living"]))
            for k in range(2):                           # the same consistent listener, 12 votes in all
                for g in ids[:2]:                        # (on twins: one vote per organism counts)
                    pop.add_fitness(twin(pop, g, str(k)), "vote", 1.0)
                for g in ids[-2:]:
                    pop.add_fitness(twin(pop, g, str(k)), "vote", -1.0)
            info = refresh(pop)
            self.assertEqual(info["votes"], 12)
            self.assertGreater(info["loo_accuracy"], MIN_ACCURACY)
            self.assertGreater(info["weight"], 0.0)
            self.assertGreater(factor(pop, ids[0]), 1.0)
            self.assertLess(factor(pop, ids[-1]), 1.0)
            self.assertIn("Influence on breeding: weight", (tmp / "taste.md").read_text())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_model_no_better_than_chance_steers_nothing(self):
        """Today's real state (18 votes, 33 % predicted correctly) must not change selection."""
        self.assertEqual(gate(18, 0.33), 0.0)
        self.assertEqual(gate(18, 0.60), 0.0)
        self.assertEqual(gate(11, 0.95), 0.0)
        self.assertEqual(gate(12, None), 0.0)
        self.assertAlmostEqual(gate(12, 1.0), MAX_WEIGHT)
        self.assertAlmostEqual(gate(20, 0.8), MAX_WEIGHT / 2)
        tmp = Path(tempfile.mkdtemp())
        try:
            few_founders(tmp)
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            ids = sorted(pop.state["living"])
            before = {g: pop.selection(g) for g in ids}
            for k in range(18):                          # contradictory votes: each sound liked once, disliked once
                pop.add_fitness(twin(pop, ids[(k // 2) % len(ids)], str(k)), "vote", 1.0 if k % 2 == 0 else -1.0)
            for g in ids:                                # direct votes are a separate signal; hold them out
                pop.state["votes"][g] = 0
            info = refresh(pop)
            self.assertEqual(info["votes"], 18)
            self.assertLessEqual(info["loo_accuracy"], MIN_ACCURACY)
            self.assertEqual(info["weight"], 0.0)
            for g in ids:
                self.assertEqual(factor(pop, g), 1.0)
                self.assertAlmostEqual(pop.selection(g), before[g], places=9)
            self.assertIn("Influence on breeding: none", (tmp / "taste.md").read_text())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_only_each_voters_first_vote_counts(self):
        """A second-hearing dislike means "heard it enough", not "bad": later votes are left out."""
        tmp = Path(tempfile.mkdtemp())
        try:
            few_founders(tmp)
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            a, b = sorted(pop.state["living"])[:2]
            pop.add_fitness(a, "vote", 1.0)
            pop.add_fitness(a, "vote", -1.0)                       # bored on the second turn
            pop.add_fitness(a, "vote", 1.0, by="claude", why="test")  # another voter still counts
            pop.add_fitness(b, "vote", -1.0)
            X, y, sw, ids = votes(pop)
            self.assertEqual(sorted(zip(ids, y, sw)), [(a, 1.0, CLAUDE_WEIGHT), (a, 1.0, 1.0), (b, 0.0, 1.0)])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_your_votes_outweigh_claudes(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            few_founders(tmp)
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            a, b = sorted(pop.state["living"])[:2]
            pop.add_fitness(a, "vote", 1.0)
            pop.add_fitness(b, "vote", -1.0, by="claude", why="test")
            X, y, sw, ids = votes(pop)
            self.assertEqual(dict(zip(ids, sw)), {a: 1.0, b: CLAUDE_WEIGHT})
            self.assertLess(CLAUDE_WEIGHT, 1.0)
            info = refresh(pop)
            self.assertEqual((info["votes_yours"], info["votes_claude"]), (1, 1))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_visitors_vote_is_not_counted_as_claudes(self):
        """Claude and a radio visitor weigh the same (0.5): the summary still tells them apart."""
        tmp = Path(tempfile.mkdtemp())
        try:
            few_founders(tmp)
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            a, b = sorted(pop.state["living"])[:2]
            pop.add_fitness(a, "vote", 1.0)
            pop.add_fitness(a, "vote", 1.0, by="visitor", why="+ on the bnsh.io radio (drone)")
            pop.add_fitness(b, "vote", -1.0, by="visitor", why="- on the bnsh.io radio (pad)")
            info = refresh(pop)
            self.assertEqual((info["votes_yours"], info["votes_claude"], info["votes_visitors"]), (1, 0, 2))
            self.assertIn("1 yours (full weight), 0 Claude's (weight 0.5), 2 radio visitors' (weight 0.5)",
                          (tmp / "taste.md").read_text())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestDiversity(unittest.TestCase):
    def test_family_cap_and_fresh_blood(self):
        """No founder line may hold more than half the living; fresh blood comes from the smallest line."""
        tmp = Path(tempfile.mkdtemp())
        try:
            few_founders(tmp)
            pop = Population(tmp, pop_max=6)
            seed_population(pop, tmp / "founders", seconds=10.0)
            founders = sorted(pop.state["living"])
            big = founders[0]
            pre = pop.latest_prelisten(big)
            F = {"total": pre["value"], "components": pre["components"], "descriptors": pre["descriptors"]}
            for i in range(5):                                   # one line breeds 5 more: 6 of 9
                g = pop.genome(big)
                g["id"] = f"kid{i}"
                pop.record(g, [big], [], F, "living")
                pop.add_living(g)
            pop.cull(set())
            self.assertEqual(len(pop.state["living"]), 6)
            self.assertLessEqual(pop.family_counts()[big], 3)   # the cap: at most half
            self.assertTrue(all(f in pop.state["living"] for f in founders[1:]))   # the other lines all stay
            child, parents, notes = make_fresh(pop, np.random.default_rng(1), tmp / "founders")
            self.assertNotEqual(parents[0], big)                 # from a smallest line, not the big one
            self.assertTrue(notes[0].startswith("fresh blood from"))
            self.assertEqual(child["parents"], parents)
            from unittest import mock                            # every recording gets its turn (6 Dec)
            with mock.patch("sonic_bin.dsp.field.available", lambda: ["forest", "ice_breaks"]), \
                    mock.patch.object(pop, "genome", lambda gid: {"texture": {"field": "forest", "field_level": 0.2}}):
                child, _, notes = make_fresh(pop, np.random.default_rng(1), tmp / "founders")
            self.assertEqual(child["texture"]["field"], "ice_breaks")
            self.assertGreaterEqual(child["texture"]["field_level"], 0.15)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_copies_of_a_part_crowd_each_other(self):
        """6 Dec night: 16 living held ~5 different textures. Two organisms with the same part
        genes share that part's place, so a copy of a part scores lower than a distinct one."""
        a, b = founder("abyss"), founder("frost")
        self.assertEqual(G.part_distance(a, a, "texture"), 0.0)
        self.assertGreater(G.part_distance(a, b, "texture"), 0.12)
        tmp = Path(tempfile.mkdtemp())
        try:
            pop = Population(tmp)
            c = copy.deepcopy(a)
            c["texture"] = copy.deepcopy(b["texture"])                   # abyss with frost's texture
            for gid, g in (("a", a), ("b", b), ("c", c)):
                g = {**copy.deepcopy(g), "id": gid}
                G.save(g, pop.living_dir / f"{gid}.toml")
            living = ["a", "b", "c"]
            self.assertAlmostEqual(pop.part_crowd("b", living), 0.25)    # c copies b's texture: one part of four
            self.assertAlmostEqual(pop.part_crowd("a", living), 0.75)    # c copies a's other three parts
            self.assertEqual(pop.part_crowd("b", ["a", "b"]), 0.0)       # nothing in common (bar near-copies)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bookmarks_free_their_living_place_but_stay_playable(self):
        """A bookmark no longer holds a place among the living (3 December): only the one playing
        and the elite are protected; the bookmarked genome still loads from evo/bookmarks/."""
        from sonic_bin.evo.breeder import _protected
        tmp = Path(tempfile.mkdtemp())
        try:
            few_founders(tmp)
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            weakest = min(pop.state["living"], key=pop.fitness)
            pop.bookmark(weakest)
            pop.state["playing"] = None
            self.assertNotIn(weakest, _protected(pop))
            pop.archive(weakest)
            self.assertNotIn(weakest, pop.state["living"])
            self.assertIn(weakest, pop.state["bookmarks"])
            self.assertEqual(pop.genome(weakest)["id"], weakest)
            pop.state["playing"] = weakest
            self.assertIn(weakest, _protected(pop))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestReview(unittest.TestCase):
    def test_claudes_verdicts_become_votes_the_taste_model_learns(self):
        from sonic_bin.evo.breeder import _handle
        from sonic_bin.evo.review import judge, take_inbox
        tmp = Path(tempfile.mkdtemp())
        try:
            few_founders(tmp)
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            ids = sorted(pop.state["living"])
            judge(ids[0], +1, "goes somewhere", root=tmp)
            judge(ids[1], -1, "a loop in place", root=tmp)
            msgs = take_inbox(tmp)
            self.assertEqual([m[:3] for m in msgs], [("vote", ids[0], 1), ("vote", ids[1], -1)])
            self.assertEqual(take_inbox(tmp), [])                 # taken exactly once
            for m in msgs:
                _handle(pop, m)
            v = [f for f in pop.lineage[ids[1]]["fitness"] if f["kind"] == "vote"][0]
            self.assertEqual((v["by"], v["why"]), ("claude", "a loop in place"))
            self.assertEqual(pop.state["taste"]["votes"], 2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


    def test_a_verdict_with_no_root_goes_to_the_nursery_population(self):
        from unittest import mock
        from sonic_bin.evo import review
        tmp = Path(tempfile.mkdtemp())
        try:
            with mock.patch.object(review, "population_root", lambda: tmp):
                review.judge("g00001", -1, "a loop in place")
            self.assertEqual([m[:3] for m in review.take_inbox(tmp)], [("vote", "g00001", -1)])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_the_judge_command_takes_only_a_plus_or_minus_one(self):
        from unittest import mock
        from sonic_bin.evo import review
        tmp = Path(tempfile.mkdtemp())
        try:
            with mock.patch.object(review, "population_root", lambda: tmp):
                self.assertEqual(review.main(["judge", "g00001", "5", "why"]), 1)
                self.assertEqual(review.take_inbox(tmp), [])          # nothing recorded for a bad value
                self.assertEqual(review.main(["judge", "g00001", "-1", "a loop"]), 0)
            self.assertEqual([m[:3] for m in review.take_inbox(tmp)], [("vote", "g00001", -1)])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_review_after_one_birth_has_no_second_half(self):
        from unittest import mock
        from sonic_bin.evo import review
        tmp = Path(tempfile.mkdtemp())
        try:
            lin = {"g00002": {"born": time.time(), "parents": ["g00001"], "status": "accepted", "generation": 1,
                              "fitness": [{"kind": "prelisten", "value": 0.6, "components": {"sound": 0.5}}]}}
            with mock.patch.object(review, "Population", lambda root: mock.Mock(state={"living": []})), \
                    mock.patch.object(review, "history", lambda root: lin):
                text = review.report(root=tmp, listen=0)
            self.assertIn("Offspring fitness: median 0.60; sound median 0.50.", text)
            self.assertNotIn("second half", text)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

class TestRecords(unittest.TestCase):
    """Learning records stay trustworthy: selection reads the latest evidence, and what a
    controller learned live is inherited."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        few_founders(cls.tmp)
        cls.pop = Population(cls.tmp, pop_max=10)
        seed_population(cls.pop, cls.tmp / "founders", seconds=10.0)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_a_rescore_replaces_the_evidence_selection_reads(self):
        pop = self.pop
        gid = sorted(pop.state["living"])[0]
        before = pop.descriptor(gid)
        d = dict(pop.latest_prelisten(gid)["descriptors"], lufs=-21.0, brightness_hz=3200.0)
        pop.add_fitness(gid, "prelisten", 0.5, components={"warmth": 0.9, "drift": 0.7, "calm": 0.6},
                        descriptors=d)
        after = pop.descriptor(gid)
        self.assertNotEqual(before[0], after[0])
        self.assertAlmostEqual(after[0], 6 / 7)                          # log2(3200 / 50) / 7
        self.assertAlmostEqual(after[-1], (-21 + 42) / 30)
        x = __import__("sonic_bin.evo.taste", fromlist=["features"]).features(pop, gid)
        self.assertEqual(x[-3:], [0.9, 0.7, 0.6])                       # warmth, drift, calm: all latest

    def test_a_live_report_is_recorded(self):
        from sonic_bin.evo.breeder import _handle
        pop = self.pop
        gid = sorted(pop.state["living"])[1]
        _handle(pop, ("live", gid, {"score": 0.6, "healthy": True}))
        entry = [f for f in pop.lineage[gid]["fitness"] if f["kind"] == "live"][-1]
        self.assertEqual((entry["value"], entry["healthy"]), (0.6, True))


class TestGuardrails(unittest.TestCase):
    def test_genes_are_bounded_and_old_genomes_refused(self):
        g = founder("moss")
        g["pad"].update(level=5.0, copies=40, wave="square")
        g["weather"]["chord_s"] = [1.0, 900.0]
        g["tuning"]["root_hz"] = 2000.0
        with self.assertRaises(G.GenomeError):           # a choice outside the schema
            G.validate(g)
        g["pad"]["wave"] = "saw"
        v, rep = G.validate(g)
        self.assertEqual((v["pad"]["level"], v["pad"]["copies"], v["tuning"]["root_hz"]), (0.6, 4, 82.0))
        self.assertEqual(v["weather"]["chord_s"], [25.0, 90.0])
        self.assertTrue(rep)
        with self.assertRaises(G.GenomeError):           # a chip genome (layers) is not an ambient one
            G.validate({"id": "c00001", "bpm": 140, "layer": [{"voice": "kick"}]})

    def test_offspring_with_all_new_genes_still_sound_safe(self):
        rng = np.random.default_rng(12)
        g = founder("nebula")
        for _ in range(6):
            g, _ = mutate(g, rng, 3)
        g["id"] = "x"
        r = play(g, 30.0)
        self.assertTrue(np.isfinite(r.audio).all())
        self.assertLessEqual(float(np.abs(r.audio).max()), 10 ** (-1 / 20) + 1e-6)
        self.assertFalse(r.engine.bus.muted)


if __name__ == "__main__":
    unittest.main()
