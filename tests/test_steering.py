"""Morning fixes of 2 December: the measurements that steer evolution are honest."""
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.config import ROOT, defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.evo import genome as G
from sonic_bin.evo.breeder import reseed_niches, seed_population
from sonic_bin.evo.fitness import SETTLED, in_band, recovery_score
from sonic_bin.evo.live import LIFETIME_RANGE, lifetime_bars, live_score
from sonic_bin.evo.operators import EFFECTOR_POOL, _cross_cyber
from sonic_bin.evo.population import Population
from sonic_bin.tools.offline import render

FOUNDERS = ROOT / "evo" / "founders"


def old_recovery(ten, td):
    """The s2 rule, kept here to show what it got wrong: first sample <= SETTLED after td + 0.5 s."""
    after = ten[(ten[:, 0] > td + 0.5) & (ten[:, 0] < td + 25)]
    ok = np.flatnonzero(after[:, 1] <= SETTLED)
    return 1.0 - 0.6 * min(1.0, (after[ok[0], 0] - td) / 25.0)


def late_peak(td=15.0, rise=5.0, fall=15.0, end=60.0):
    """Tension low, then a disturbance that BUILDS for `rise` s to 0.8, then decays to SETTLED in `fall` s."""
    t = np.arange(0, end, 0.04)
    v = np.full_like(t, 0.05)
    up = (t >= td) & (t < td + rise)
    v[up] = 0.05 + 0.75 * (t[up] - td) / rise
    down = t >= td + rise
    v[down] = np.maximum(0.05, 0.8 - (0.8 - SETTLED) * (t[down] - td - rise) / fall - 1e-3)
    return np.column_stack([t, v])


class TestRecovery(unittest.TestCase):
    def test_a_late_peaking_disturbance_is_timed_from_its_peak(self):
        ten = late_peak()
        self.assertGreater(old_recovery(ten, 15.0), 0.95)          # the old rule called this instant recovery
        score, heard = recovery_score(ten, [15.0], 60.0)
        self.assertEqual(heard, 1)
        self.assertAlmostEqual(score, 1 - 0.6 * 15 / 25, delta=0.02)   # 15 s from the peak

    def test_quick_recovery_still_scores_high_and_none_scores_zero(self):
        fast = late_peak(rise=0.5, fall=1.0)
        self.assertGreater(recovery_score(fast, [15.0], 60.0)[0], 0.95)
        stuck = late_peak()
        stuck[stuck[:, 0] > 20, 1] = 0.8
        self.assertEqual(recovery_score(stuck, [15.0], 60.0)[0], 0.0)

    def test_a_passing_dip_is_not_recovery(self):
        ten = late_peak()
        flicker = (ten[:, 0] > 20.5) & (ten[:, 0] < 50)
        ten[flicker, 1] = np.where(np.sin(ten[flicker, 0] * 3) > 0.8, 0.1, 0.5)   # brief dips, never stays down
        self.assertEqual(recovery_score(ten, [15.0], 60.0)[0], 0.0)

    def test_an_unfelt_disturbance_is_neutral(self):
        flat = np.column_stack([np.arange(0, 60, 0.04), np.full(1500, 0.05)])
        self.assertEqual(recovery_score(flat, [15.0], 60.0), (0.6, 1))


class TestHomeostasis(unittest.TestCase):
    def test_judged_against_the_target_it_was_pursuing(self):
        t = np.arange(0, 40, 0.04)
        sensor = np.where(t < 20, 0.5, 0.8)                         # follows a section retarget at 20 s
        cyb = {"sensor": {"bright": np.column_stack([t, sensor]).tolist()},
               "target": {"bright": [[0.0, 0.5], [20.0, 0.8]]}}
        self.assertEqual(in_band(cyb, {"bright": (0.5, 0.1)}), 1.0)
        cyb["target"] = {}                                          # the old view: base target only
        self.assertAlmostEqual(in_band(cyb, {"bright": (0.5, 0.1)}), 12 / 32, delta=0.01)

    def test_missing_the_moving_target_counts_as_failure(self):
        t = np.arange(0, 40, 0.04)
        cyb = {"sensor": {"bright": np.column_stack([t, np.full_like(t, 0.5)]).tolist()},
               "target": {"bright": [[0.0, 0.5], [20.0, 0.8]]}}
        self.assertAlmostEqual(in_band(cyb, {"bright": (0.5, 0.1)}), 12 / 32, delta=0.01)


def fake(pop, gid, silence, density, value):
    """A living organism known only by its pre-listen (enough for niches and culling)."""
    pop.lineage[gid] = {"parents": [], "fitness": [{"kind": "prelisten", "value": value, "components": {},
                                                     "descriptors": {"silence": silence, "density": density}}]}
    pop.state["living"].append(gid)


class TestNiches(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.pop = Population(self.tmp, pop_max=4)
        self.pop.sharing = False

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_four_niches_from_the_descriptors(self):
        p = self.pop
        fake(p, "a", 0.1, 2, 0.5)
        fake(p, "b", 0.1, 9, 0.5)
        fake(p, "c", 0.8, 2, 0.5)
        fake(p, "d", 0.8, 9, 0.5)
        self.assertEqual([p.niche(g) for g in "abcd"], list(p.NICHES[:4]))

    def test_a_bass_or_arp_makes_the_pulse_niche_a_kick_alone_does_not(self):
        p = self.pop
        fake(p, "b", 0.8, 9, 0.5)
        G.save({"id": "b", "layer": [{"name": "bass", "voice": "bass"}, {"name": "kick", "voice": "kick"}]},
               p.living_dir / "b.toml")
        fake(p, "k", 0.8, 9, 0.5)                  # the beat backbone every offspring carries
        G.save({"id": "k", "layer": [{"name": "kick", "voice": "kick"}, {"name": "t", "voice": "blip"}]},
               p.living_dir / "k.toml")
        self.assertEqual(p.niche("b"), "pulse")
        self.assertEqual(p.niche("k"), "percussive dense")

    def test_an_offspring_displaces_its_own_kind_not_a_lone_niche(self):
        p = self.pop
        fake(p, "lone", 0.1, 2, 0.10)           # weakest overall, but alone in its niche
        for i, v in enumerate((0.6, 0.7, 0.8)):
            fake(p, f"crowd{i}", 0.8, 9, v)
        fake(p, "child", 0.8, 9, 0.65)          # a new percussive dense organism: one too many
        p.cull({"child"})
        self.assertIn("lone", p.state["living"])
        self.assertNotIn("crowd0", p.state["living"])     # the weakest of the crowded niche left
        self.assertEqual(len(p.state["living"]), 4)

    def living(self, gid, voices, value):
        fake(self.pop, gid, 0.8, 9, value)                 # all in one niche
        G.save({"id": gid, "layer": [{"name": f"l{k}", "voice": v} for k, v in enumerate(voices)]},
               self.pop.living_dir / f"{gid}.toml")

    def test_the_last_players_of_a_part_stay(self):
        p = self.pop
        self.living("drone", ["drone", "blip"], 0.1)       # the weakest, but the only harmony player
        for i, v in enumerate((0.6, 0.7, 0.8, 0.9)):
            self.living(f"blip{i}", ["blip"], v)
        p.cull(set())
        self.assertIn("drone", p.state["living"])
        self.assertNotIn("blip0", p.state["living"])       # the weakest of the many melody players left
        self.assertEqual(len(p.state["living"]), 4)

    def test_the_population_stays_bounded_when_every_part_is_scarce(self):
        p = self.pop
        for gid, voice, v in (("b1", "bass", 0.5), ("b2", "bass", 0.2), ("d", "drone", 0.6), ("m", "blip", 0.7),
                              ("t", "click", 0.8)):
            self.living(gid, [voice], v)
        p.cull(set())
        self.assertEqual(len(p.state["living"]), 4)        # the old rules decide: the weakest of the crowded niche
        self.assertNotIn("d", p.state["living"])


class TestReseed(unittest.TestCase):
    def test_extinct_founders_return_to_niches_with_room(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(FOUNDERS, tmp / "founders")
            pop = Population(tmp, pop_max=12)
            seed_population(pop, tmp / "founders", seconds=10.0)
            survivor = max(pop.state["living"], key=pop.fitness)
            for g in list(pop.state["living"]):
                if g != survivor:
                    pop.archive(g)                 # a monoculture: one founder line left
            before = len(pop.niche_counts())
            back = reseed_niches(pop, tmp / "founders", seconds=10.0)
            self.assertTrue(back)
            for g in back:
                self.assertEqual(len(pop.lineage[g]["parents"]), 1)
                self.assertTrue(pop.lineage[g]["parents"][0] in {f.stem for f in (tmp / "founders").glob("*.toml")})
                self.assertIn(g, pop.state["living"])
                self.assertTrue(any(L["voice"] == "kick" for L in pop.genome(g)["layer"]))   # back with the beat
            self.assertGreater(len(pop.niche_counts()), before)
            self.assertEqual(reseed_niches(pop, tmp / "founders", seconds=10.0), [])   # nothing extinct now
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestCrossoverCyber(unittest.TestCase):
    A = {"targets": {"loudness": [0.4, 0.1], "l0.brightness": [0.5, 0.1]},
         "effectors": {"cutoff": [0.5, 0, 1, 1], "gain:l0": [0.5, 0, 1, 1]},
         "regulators": [["l0.brightness", "gain:l0", 1, 1, 0.1]],
         "memory": {"loudness|cutoff|+1": [2, 3], "l0.brightness|gain:l0|+1": [1, 4]}}
    B = {"targets": {"loudness": [0.3, 0.1], "l0.density": [0.4, 0.1]},
         "effectors": {"gain:l0": [0.5, 0, 1, 1], "density": [0.5, 0, 1, 1], "feedback": [0.3, 0, 1, 1],
                       "drive": [0.2, 0, 1, 1]},
         "regulators": [["loudness", "density", -1, 1, 0.1], ["l0.density", "gain:l0", 1, 1, 0.1]],
         "memory": {"loudness|cutoff|+1": [1, 1], "l0.density|gain:l0|-1": [0, 2]}}
    REN = ({"l0": "l0"}, {"l0": "l01"})          # both parents had an 'l0'; B's was renamed in the child

    def child(self, seed):
        import copy
        return _cross_cyber(copy.deepcopy(self.A), copy.deepcopy(self.B), self.REN, np.random.default_rng(seed))

    def test_references_follow_each_parents_own_layers(self):
        for seed in range(20):
            c = self.child(seed)
            for r in c["regulators"]:
                if r[0] == "l0.brightness":
                    self.assertEqual(r[1], "gain:l0")
                if r[0] == "l01.density":
                    self.assertEqual(r[1], "gain:l01")       # B's own layer, not A's l0
            self.assertNotIn("l0.density", c["targets"])

    def test_memories_merge_and_follow_renames(self):
        m = self.child(0)["memory"]
        self.assertEqual(m["loudness|cutoff|+1"], [3, 4])          # both parents' trials added
        self.assertEqual(m["l0.brightness|gain:l0|+1"], [1, 4])
        self.assertEqual(m["l01.density|gain:l01|-1"], [0, 2])

    def test_a_pool_of_effectors_to_rewire_to(self):
        for seed in range(20):
            c = self.child(seed)
            used = {r[1] for r in c["regulators"]}
            self.assertTrue(used <= set(c["effectors"]))
            self.assertGreaterEqual(len(c["effectors"]), min(EFFECTOR_POOL[0], 5))   # 5 distinct exist
            self.assertLessEqual(len(c["effectors"]), max(EFFECTOR_POOL[1], len(used)))


class TestHandWrittenRuptures(unittest.TestCase):
    def test_homeostat_rewirings_are_heard(self):
        inst = PieceInstance("homeostat", None, 48000, defaults()["safety"])
        self.assertIsNone(inst.cyber_spec.memory)               # hand-written: no memory
        r = render(inst, 150.0, capture_pre=False)
        log = [t for _, t in r.engine.cyber.log]
        self.assertTrue(any(t.startswith("rupture:") for t in log), log[-10:])
        self.assertTrue(np.isfinite(r.audio).all())


class TestLive(unittest.TestCase):
    def test_lifetimes_cover_the_form(self):
        sec = lambda *bars: {"form": {"sections": [{"bars": b} for b in bars]}}
        self.assertEqual(lifetime_bars({}, 32), 32)                  # no form: the default
        self.assertEqual(lifetime_bars(sec(8, 8), 32), 32)           # two passes of 16
        self.assertEqual(lifetime_bars(sec(12, 12, 6), 32), 30)      # one pass of 30 (two would be 60)
        self.assertEqual(lifetime_bars(sec(4, 2), 32), LIFETIME_RANGE[0])
        self.assertEqual(lifetime_bars(sec(40, 30), 32), LIFETIME_RANGE[1])

    def test_the_live_score_covers_the_whole_turn(self):
        calm_then_spike = [0.15] * 99 + [1.0]
        self.assertGreater(live_score(calm_then_spike), 0.95)        # one bad instant at swap-out no longer decides
        self.assertLess(live_score([1.0] * 99 + [0.15]), 0.05)
        self.assertEqual(live_score([]), 0.5)


class TestFeedbackDelay(unittest.TestCase):
    def run_delay(self, block, change_at=None, new_time=0.31, n=48000, x=None):
        from sonic_bin.dsp.fx import FeedbackDelay
        fd = FeedbackDelay(48000)
        fd.set(time=0.25, feedback=0.5, mix=1.0)
        t = np.arange(n) / 48000
        x = np.stack([np.sin(2 * np.pi * 220 * t)] * 2, 1) * 0.3 if x is None else x
        out = x.copy()
        for c in range(0, n, block):
            if change_at is not None and c <= change_at < c + block:
                fd.process(out[c:change_at])
                fd.set(time=new_time)
                fd.process(out[change_at:c + block])
            else:
                fd.process(out[c:c + block])
        return out

    def test_an_impulse_comes_back_exactly_on_time(self):
        x = np.zeros((48000, 2))
        x[0] = 1.0
        y = self.run_delay(512, x=x)
        self.assertEqual(int(np.argmax(np.abs(y[100:, 0]))) + 100, 12001)   # 0.25 s, +1 sample from the damping filter (as before)

    def test_same_result_at_any_block_size(self):
        a = self.run_delay(64, change_at=20000)
        b = self.run_delay(1000, change_at=20000)
        self.assertLess(float(np.max(np.abs(a - b))), 1e-9)

    def test_changing_the_time_does_not_click(self):
        steady = np.max(np.abs(np.diff(self.run_delay(512)[15000:30000, 0])))
        moved = np.max(np.abs(np.diff(self.run_delay(512, change_at=20000)[15000:30000, 0])))
        self.assertLess(moved, 1.5 * steady)            # a jump of 0.06 s used to step the waveform


class TestClipRatings(unittest.TestCase):
    def test_the_least_certain_organisms_come_first(self):
        from sonic_bin.evo.clips import by_uncertainty
        p = {"sure_like": 0.95, "sure_dislike": 0.05, "unsure": 0.52, "leaning": 0.7}
        self.assertEqual(by_uncertainty(list(p), p.get), ["unsure", "leaning", "sure_like", "sure_dislike"])

    def test_page_ratings_become_the_users_votes_and_skips_count_for_nothing(self):
        import json
        from sonic_bin.evo.clips import ingest
        from sonic_bin.evo.review import take_inbox
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "r").mkdir()
            for gid, v in (("g1", 1), ("g2", -1), ("g3", 0)):
                (tmp / "r" / f"{gid}.json").write_text(json.dumps({"v": v, "t": 1}))
            self.assertEqual(ingest(tmp / "r", tmp), {"like": 1, "dislike": 1, "skip": 1})
            got = sorted((m[1], m[2], m[3]) for m in take_inbox(tmp))
            self.assertEqual(got, [("g1", 1, "user"), ("g2", -1, "user")])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
