"""Phase 7 (simplified): faster evolution, evolving form, self-correction that learns,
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

from sonic_bin.config import ROOT, defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.evo import genome as G
from sonic_bin.evo.breeder import DEFAULTS, accept_child, evaluate_staged, make_child, make_fresh, seed_population
from sonic_bin.evo.fitness import evaluate
from sonic_bin.evo.operators import mutate, op_form
from sonic_bin.evo.organism import build_module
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


def founder(name):
    return G.validate(G.load(FOUNDERS / f"{name}.toml"))[0]


def play(g, secs, **kw):
    return render(PieceInstance(build_module(g), None, SR, defaults()["safety"]), secs, capture_pre=False, **kw)


class TestFaster(unittest.TestCase):
    def test_quick_listen_rejects_early(self):
        g = founder("beat")
        for L in g["layer"]:
            L["level"] = 0.0
        t = time.time()
        F = evaluate_staged(g, 4.0, 30.0, 0.3)
        self.assertEqual(F["stage"], "quick")
        self.assertLess(time.time() - t, 8.0)                 # never ran the full 30 s listen

    def test_parallel_helpers_breed_continuously(self):
        from sonic_bin.evo.breeder import main
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(FOUNDERS, tmp / "founders")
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
        shutil.copytree(FOUNDERS, tmp / "founders")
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


class TestForm(unittest.TestCase):
    def test_sections_play_in_order_and_retarget(self):
        g = founder("breath")
        names = [s["name"] for s in g["form"]["sections"]]
        r = play(g, 70.0)
        heard = [e[3] for e in r.events if e[1] == "section"]
        self.assertEqual(heard[:len(names)], names)
        tg = [e for e in r.events if e[1] == "target" and e[2] == "silence"]
        self.assertTrue(any(abs(e[3] - (0.3 + 0.2)) < 1e-6 for e in tg))    # section B pursues more silence

    def test_form_is_validated(self):
        g = founder("lattice")
        g["form"]["sections"][0].update(bars=999, energy=9, register=40, layers=["nope", "p3"])
        v, rep = G.validate(g)
        s0 = v["form"]["sections"][0]
        self.assertEqual((s0["bars"], s0["energy"], s0["register"], s0["layers"]), (32, 2.0, 12.0, ["p3"]))

    def test_form_scores_higher_than_no_form(self):
        a = founder("lattice")
        b = copy.deepcopy(a)
        b["form"] = {"sections": []}
        fa, fb = evaluate(a, 30.0), evaluate(b, 30.0)
        self.assertGreater(fa["components"]["form"], fb["components"]["form"] + 0.3)

    def test_form_mutation_creates_valid_forms(self):
        rng = np.random.default_rng(4)
        g = founder("beat")
        for _ in range(30):
            op_form(g, rng)
            g, _ = G.validate(g)
        self.assertGreaterEqual(len(g["form"]["sections"]), 2)
        play(g, 5.0)


def wrong_wiring(memory):
    g = founder("lattice")
    g["form"] = {"sections": []}
    c = g["cyber"]
    c["targets"] = {"density": [0.35, 0.05]}
    c["regulators"] = [["density", "register", 1, 1.6, 0.15]]
    c["ultrastable_after"] = 12.0
    c["disturbances_per_minute"] = 3.0
    c["memory"] = memory
    return G.validate(g)[0]


class TestCritic(unittest.TestCase):
    def test_sound_prefers_rich_developing_sound_over_a_static_tone(self):
        from sonic_bin.ears.features import analyse
        from sonic_bin.evo.fitness import sound_score
        t = np.arange(SR * 40) / SR
        static = 0.1 * np.sin(2 * np.pi * 440 * t)                       # one pure tone, unchanging
        swell = 0.5 + 0.5 * np.sin(2 * np.pi * t / 7)                    # breathes every 7 s
        grow = t / t[-1]                                                 # and goes somewhere
        rich = swell * (0.08 * np.sin(2 * np.pi * 80 * t) + 0.05 * np.sin(2 * np.pi * 440 * t)
                        + 0.03 * grow * np.sin(2 * np.pi * 5000 * t))
        a = sound_score(analyse(np.stack([static] * 2, 1).astype(np.float32), SR, []))[0]
        b = sound_score(analyse(np.stack([rich] * 2, 1).astype(np.float32), SR, []))[0]
        self.assertLess(a, 0.3)
        self.assertGreater(b, a + 0.3)


class TestReference(unittest.TestCase):
    def test_reference_set_is_complete_and_user_labels_win(self):
        from sonic_bin.evo import reference as R
        lab = R.labels()
        for name, kind, ident, aesth in R.CLIPS:
            self.assertIn(name, lab)
            if kind == "genome":
                self.assertTrue((R.REF / "genomes" / f"{ident}.toml").exists())
        self.assertEqual(len({a for *_, a in R.CLIPS}), 5)                 # five aesthetics
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "labels.toml").write_text('[x.claude]\nlabel = -1\n[x.user]\nlabel = 1\nwhy = "mine"\n')
            old, R.REF = R.REF, tmp
            self.assertEqual(R.labels()["x"]["label"], 1)
        finally:
            R.REF = old
            shutil.rmtree(tmp, ignore_errors=True)


class TestLearning(unittest.TestCase):
    def test_memory_is_learned_inherited_and_helps(self):
        r1 = play(wrong_wiring({}), 240.0)
        mem = r1.engine.cyber.memory
        self.assertTrue(mem)
        self.assertTrue(all(0 <= s <= n for s, n in mem.values()))
        g2 = wrong_wiring(mem)
        g2["seed"] = 99
        r2 = play(g2, 240.0)
        g3 = wrong_wiring({})
        g3["seed"] = 99
        r3 = play(g3, 240.0)
        steps = lambda r: sum(x.step_changes for x in r.engine.cyber.regs)
        self.assertLess(steps(r2), steps(r3))                 # inherited experience: fewer failures

    def test_targets_drift_within_bounds(self):
        g = founder("breath")
        g["form"] = {"sections": []}
        g["cyber"]["target_drift"] = 0.1
        g["cyber"]["target_drift_period"] = 20.0
        g = G.validate(g)[0]
        r = play(g, 90.0)
        tg = np.array([e[3] for e in r.events if e[1] == "target" and e[2] == "density"])
        self.assertGreater(len(tg), 5)
        self.assertLessEqual(np.abs(tg - 0.28).max(), 0.1 + 1e-6)
        self.assertGreater(np.ptp(tg), 0.01)

    def test_ruptures_are_audible_gestures(self):
        g = wrong_wiring({})
        g["cyber"]["rupture"] = "cut"
        g["cyber"]["rupture_strength"] = 0.6
        r = play(G.validate(g)[0], 60.0)
        log = [t for _, t in r.engine.cyber.log]
        self.assertTrue(any(t.startswith("rupture: cut") for t in log))
        self.assertTrue(any(e[1] == "cut" for e in r.events))


class TestAudibleAdaptation(unittest.TestCase):
    def test_mostly_failing_counts_as_failing(self):
        from sonic_bin.cyber.regulator import Regulator, RegSpec
        r = Regulator(RegSpec("density", "activity"), 0.5, 0.05, "density->activity")
        for k in range(1000):                           # 10 s at 10 ms: out of band 80 % of the time
            r.tick(0.9 if k % 5 else 0.5, 0.01, k * 0.01, False)
        self.assertAlmostEqual(r.out_of_band, 4.0, delta=0.2)   # 8 s out - 2 x 2 s in; it used to reset to 0

    def test_every_rewiring_is_heard_and_recovery_settles(self):
        g = wrong_wiring({})
        g["cyber"]["rupture"] = "none"                  # 'none' is no longer allowed to stay silent
        g = G.validate(g)[0]
        self.assertNotEqual(g["cyber"]["rupture"], "none")
        self.assertGreaterEqual(g["cyber"]["rupture_strength"], 0.2)
        inst = PieceInstance(build_module(g), None, SR, defaults()["safety"])
        r = render(inst, 120.0, capture_pre=False)
        log = [t for _, t in r.engine.cyber.log]
        self.assertTrue(any(t.startswith("rupture:") for t in log))
        # recovery needs an organism that can recover (honest counting: its sensor must mostly stay in
        # band for 3 s); the wrong-wiring organism above is built not to. A frozen reference organism:
        g = G.validate(G.load(ROOT / "evo" / "reference" / "genomes" / "g00122.toml"))[0]
        inst = PieceInstance(build_module(g), None, SR, defaults()["safety"])
        r = render(inst, 180.0, capture_pre=False)
        settles = [e for e in r.events if e[1] == "settle"]
        self.assertTrue(settles)
        adapt = inst.layer_by_name["adapt"].index
        self.assertTrue(any(e[1] == "onset" and e[2] == adapt for e in r.events))   # the settle tone sounds
        self.assertTrue(np.isfinite(r.audio).all())
        self.assertLessEqual(float(np.abs(r.audio).max()), 10 ** (-1 / 20) + 1e-6)


class TestTaste(unittest.TestCase):
    def test_learns_a_synthetic_listener(self):
        rng = np.random.default_rng(0)
        X = rng.uniform(0, 1, (60, len(FEATURES)))
        y = ((-2.5 * (X[:, 1] - 0.5) - 2.0 * (X[:, 2] - 0.5) + rng.normal(0, 0.5, 60)) > 0).astype(float)
        m = TasteModel().fit(X[:30], y[:30])
        acc = np.mean([(m.predict(x) >= 0.5) == (t >= 0.5) for x, t in zip(X[30:], y[30:])])
        self.assertGreater(acc, 0.7)
        self.assertIn("darker", m.explain())
        self.assertIn("sparser", m.explain())

    def test_building_measures_layers_entering_across_the_form(self):
        from sonic_bin.evo.taste import building
        L = [{"name": n, "voice": "click"} for n in "abcd"]
        def pop(form):
            return type("P", (), {"genome": lambda self, gid: {"layer": L, "form": {"sections": form}}})()
        self.assertEqual(building(pop([]), "x"), 0.0)                                  # no form
        self.assertEqual(building(pop([{"layers": []}, {"layers": []}]), "x"), 0.0)   # all layers throughout
        self.assertEqual(building(pop([{"layers": ["a"]}, {"layers": []}]), "x"), 0.75)   # 1 of 4, then all 4

    def test_no_votes_no_influence_and_votes_lean_selection(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(FOUNDERS, tmp / "founders")
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            refresh(pop)
            self.assertTrue(all(abs(factor(pop, g) - 1.0) < 1e-9 for g in pop.state["living"]))
            ids = sorted(pop.state["living"], key=lambda g: pop.descriptor(g)[1])     # by brightness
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
            shutil.copytree(FOUNDERS, tmp / "founders")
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
            shutil.copytree(FOUNDERS, tmp / "founders")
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
            shutil.copytree(FOUNDERS, tmp / "founders")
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


class TestDiversity(unittest.TestCase):
    def test_family_cap_and_fresh_blood(self):
        """No founder line may hold more than half the living; fresh blood comes from the smallest line."""
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(FOUNDERS, tmp / "founders")
            pop = Population(tmp, pop_max=10)
            seed_population(pop, tmp / "founders", seconds=10.0)
            founders = sorted(pop.state["living"])
            big = founders[0]
            pre = pop.latest_prelisten(big)
            F = {"total": pre["value"], "components": pre["components"], "descriptors": pre["descriptors"]}
            for i in range(5):                                   # one line breeds 5 more: 6 of 12
                g = pop.genome(big)
                g["id"] = f"kid{i}"
                pop.record(g, [big], [], F, "living")
                pop.add_living(g)
            pop.cull(set())
            self.assertEqual(len(pop.state["living"]), 10)
            self.assertLessEqual(pop.family_counts()[big], 5)   # the cap: at most half
            self.assertTrue(all(f in pop.state["living"] for f in founders[1:]))   # the other lines all stay
            child, parents, notes = make_fresh(pop, np.random.default_rng(1), tmp / "founders")
            self.assertNotEqual(parents[0], big)                 # from a smallest line, not the big one
            self.assertTrue(notes[0].startswith("fresh blood from"))
            self.assertEqual(child["parents"], parents)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bookmarks_free_their_living_place_but_stay_playable(self):
        """A bookmark no longer holds a place among the living (3 December): only the one playing
        and the elite are protected; the bookmarked genome still loads from evo/bookmarks/."""
        from sonic_bin.evo.breeder import _protected
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(FOUNDERS, tmp / "founders")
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
            shutil.copytree(FOUNDERS, tmp / "founders")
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


class TestRecords(unittest.TestCase):
    """Learning records stay trustworthy: selection reads the latest evidence, and what a
    controller learned live is inherited."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(FOUNDERS, cls.tmp / "founders")
        cls.pop = Population(cls.tmp, pop_max=10)
        seed_population(cls.pop, cls.tmp / "founders", seconds=10.0)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_a_rescore_replaces_the_evidence_selection_reads(self):
        pop = self.pop
        gid = sorted(pop.state["living"])[0]
        before = pop.descriptor(gid)
        d = dict(pop.latest_prelisten(gid)["descriptors"], lufs=-20.0, centroid=5000.0)
        pop.add_fitness(gid, "prelisten", 0.5, components={"sound": 0.9, "form": 0.7, "structure": 0.6},
                        descriptors=d)
        after = pop.descriptor(gid)
        self.assertNotEqual(before[:2], after[:2])
        self.assertAlmostEqual(after[0], (-20 + 48) / 36)
        x = __import__("sonic_bin.evo.taste", fromlist=["features"]).features(pop, gid)
        self.assertEqual(x[-4:-1], [0.7, 0.6, 0.9])                     # form, structure, sound: all latest

    def test_live_learning_is_stored_for_offspring(self):
        from sonic_bin.evo.breeder import _handle
        pop = self.pop
        gid = sorted(pop.state["living"])[1]
        mem = {"density|activity|+1": [3, 4]}
        _handle(pop, ("live", gid, {"score": 0.6, "healthy": True, "memory": mem}))
        self.assertEqual(pop.genome(gid)["cyber"]["memory"], mem)
        entry = [f for f in pop.lineage[gid]["fitness"] if f["kind"] == "live"][-1]
        self.assertNotIn("memory", entry["metrics"])                     # stored in the genome, not the log
        other = sorted(pop.state["living"])[2]
        _handle(pop, ("live", other, {"score": 0.0, "healthy": False, "memory": mem}))
        self.assertNotEqual(pop.genome(other).get("cyber", {}).get("memory"), mem)   # unhealthy runs teach nothing

    def test_the_live_report_carries_the_learned_memory(self):
        import types
        from sonic_bin.evo.live import Evolution
        mem = {"loudness|register|-1": [2, 3]}
        cy = types.SimpleNamespace(state=lambda: {"tension": 0.15, "memory": mem})
        sess = types.SimpleNamespace(engine=types.SimpleNamespace(cyber=cy, bus=types.SimpleNamespace(muted=False)),
                                     stream=types.SimpleNamespace(xruns=0))
        evo = Evolution(sess, {}, root=self.tmp)
        evo.current = "g99999"
        evo._report_current()
        m = evo.inq.get(timeout=5)
        self.assertEqual((m[0], m[1], m[2]["memory"]), ("live", "g99999", mem))


class TestGuardrails(unittest.TestCase):
    def test_new_genes_are_bounded(self):
        g = founder("breath")
        g["cyber"].update(target_drift=5.0, rupture_strength=9.0, target_drift_period=0.0,
                          memory={"density|activity|+1": [999, 5], "junk": [1, 1]})
        v, _ = G.validate(g)
        c = v["cyber"]
        self.assertEqual((c["target_drift"], c["rupture_strength"], c["target_drift_period"]), (0.15, 1.0, 10.0))
        self.assertEqual(c["memory"], {"density|activity|+1": [5, 5]})
        g["cyber"]["rupture"] = "explode"
        with self.assertRaises(G.GenomeError):
            G.validate(g)

    def test_offspring_with_all_new_genes_still_sound_safe(self):
        rng = np.random.default_rng(12)
        g = founder("breath")
        for _ in range(6):
            g, _ = mutate(g, rng, 3)
        g["id"] = "x"
        r = play(g, 30.0)
        self.assertTrue(np.isfinite(r.audio).all())
        self.assertLessEqual(float(np.abs(r.audio).max()), 10 ** (-1 / 20) + 1e-6)
        self.assertFalse(r.engine.bus.muted)


if __name__ == "__main__":
    unittest.main()
