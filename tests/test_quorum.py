"""Quorum sensing: the two genes every part carries (their starting values, inheritance, mutation), the
group's deciding (nodes/group.py Group._quorum), the world's switch, and the arrangement counter."""
import types
import unittest

import numpy as np

from sonic_bin.evo import genome as G
from sonic_bin.evo import operators as O

BASE = {"id": "t0001", "tuning": {"root_hz": 41.0, "mode": "dorian"}}


class TestGenes(unittest.TestCase):
    def test_an_organism_bred_before_the_genes_starts_in_the_seeded_range_the_same_every_time(self):
        a, rep = G.validate(BASE)
        b, _ = G.validate(BASE)
        self.assertEqual(rep, [])
        for part in G.COMPONENTS:
            for gene, (lo, hi) in G.QUORUM_START.items():
                self.assertTrue(lo <= a[part][gene] <= hi)
                self.assertEqual(a[part][gene], b[part][gene])
        c, _ = G.validate({**BASE, "id": "t0002"})
        self.assertNotEqual([a[p]["quorum"] for p in G.COMPONENTS], [c[p]["quorum"] for p in G.COMPONENTS])
        self.assertGreater(len({a[p]["quorum"] for p in G.COMPONENTS}), 1)      # its four parts differ too

    def test_a_written_gene_is_kept_and_held_to_its_limits(self):
        g, rep = G.validate({**BASE, "pad": {"quorum": 0.9, "quorum_hyst": 3.0}, "texture": {"quorum": -1.0}})
        self.assertEqual(g["pad"]["quorum"], 0.9)
        self.assertEqual(g["pad"]["quorum_hyst"], 0.4)
        self.assertEqual(g["texture"]["quorum"], 0.0)
        self.assertEqual(len(rep), 2)
        again, _ = G.validate(G.tomllib.loads(G.dumps(g)))          # saved and read back: the same
        self.assertEqual(again["pad"], g["pad"])

    def test_the_genes_travel_with_their_part_and_mutate_like_any_other(self):
        a, _ = G.validate({**BASE, "pad": {"quorum": 0.2, "quorum_hyst": 0.05}})
        b, _ = G.validate({**BASE, "id": "t0002", "pad": {"quorum": 0.8, "quorum_hyst": 0.3}})
        seen = set()
        for seed in range(30):
            c, _ = O.crossover(a, b, np.random.default_rng(seed))
            seen.add((c["pad"]["quorum"], c["pad"]["quorum_hyst"]))
        self.assertEqual(seen, {(0.2, 0.05), (0.8, 0.3)})           # a part's pair is never split
        self.assertIn(("pad", "quorum"), O._genes(("f", "i")))
        self.assertIn(("accents", "quorum_hyst"), O._genes(("f", "i")))
        moved = 0
        for seed in range(300):
            c, _ = O.mutate(a, np.random.default_rng(seed), n_ops=1)
            moved += any(c[p][k] != a[p][k] for p in G.COMPONENTS for k in G.QUORUM)
            self.assertTrue(all(0.0 <= c[p]["quorum"] <= 1.0 and 0.02 <= c[p]["quorum_hyst"] <= 0.4 for p in G.COMPONENTS))
        self.assertGreater(moved, 5)

    def test_the_worlds_switch(self):
        from sonic_bin.styles import REGISTRY
        st = REGISTRY["ambient"]
        self.assertFalse(st.quorum)                                 # off unless asked
        on = st.from_block({"quorum": True, "quorum_exempt": ["drone", "pad"]})
        self.assertTrue(on.quorum)
        self.assertEqual(on.quorum_exempt, ("drone", "pad"))


class TestGroup(unittest.TestCase):
    """The real group, a few seconds of it, then bars of made-up loudness."""

    @classmethod
    def setUpClass(cls):
        from sonic_bin.tools.homeostat_run import run
        from sonic_bin.tools.quorum_run import FOUR
        try:
            cls.off = run(FOUR, 6.0, seed=3, world={"quorum": False})     # (whatever config.toml says today)
            cls.on = run(FOUR, 6.0, seed=3, world={"quorum": True})
        except Exception as ex:                         # the population's copy is not here
            raise unittest.SkipTest(f"the four can't be built: {ex}")

    def bars(self, g, db_by_part, n):
        """n bars in which each part's layers measured this loud (dB; a part left out: silent)."""
        from sonic_bin.nodes.group import SLOTS
        p = g.p
        per = 4 * p.sr
        e = np.zeros(16)
        for r, v in db_by_part.items():
            e[g.slot_index[SLOTS[r][0]]] = 10 ** (v / 10) * per
        for _ in range(n):
            g._quorum(e)

    def test_off_nothing_is_read_or_touched(self):
        x, sr, g, eng = self.off
        self.assertIsNone(eng.wires)
        self.assertEqual(g.q_log, [])
        self.assertEqual(g.quorum, {r: 1.0 for r in g.seats})
        self.assertIsNone(g.view["quorum"])

    def test_a_crowded_room_sends_a_part_out_and_a_quiet_one_brings_it_back_the_drone_never(self):
        x, sr, g, eng = self.on
        for s in g.seats.values():
            s.entered = 0                               # all four playing
        g.seats["pad"].node.genome["pad"].update(quorum=0.5, quorum_hyst=0.1)
        g.seats["texture"].node.genome["texture"].update(quorum=0.95, quorum_hyst=0.05)     # all but deaf to crowds
        g.seats["drone"].node.genome["drone"].update(quorum=0.0, quorum_hyst=0.02)          # would always leave, if asked
        loud = {"drone": -30.0, "pad": -30.0, "texture": -30.0, "accents": -30.0}
        self.bars(g, loud, 20)                          # 80 s of a full room
        self.assertEqual(g.q_want["pad"], 0.0)
        self.assertLess(g.quorum["pad"], 0.05)
        self.assertEqual(g.q_want["texture"], 1.0)
        self.assertEqual(g.q_want["drone"], 1.0)        # exempt: the floor
        self.assertEqual(g.quorum["drone"], 1.0)
        self.assertEqual([(r, w) for _, r, w, _, _ in g.q_log if r == "pad"][-1], ("pad", "out"))
        n = len(g.q_log)
        self.bars(g, {"drone": -30.0}, 30)              # the others fall silent
        self.assertEqual(g.q_want["pad"], 1.0)
        self.assertGreater(g.quorum["pad"], 0.95)
        self.assertEqual(len([e for e in g.q_log[n:] if e[1] == "pad"]), 1)     # once: no flicker on the way

    def test_between_the_two_edges_a_part_stays_as_it_is(self):
        x, sr, g, eng = self.on
        for s in g.seats.values():
            s.entered = 0
        g.seats["accents"].node.genome["accents"].update(quorum=0.5, quorum_hyst=0.4)      # edges at 0.3 and 0.7
        g.activity = {"drone": 1.0, "pad": 1.0, "texture": 1.0, "accents": 0.0}
        g.linger = {r: 0.0 for r in g.seats}
        mid = {"drone": -30.0, "pad": -30.0, "texture": -30.0}          # the others full: the room reads 0.5
        for start in (1.0, 0.0):
            g.q_want["accents"] = start
            g.linger["accents"] = 0.0
            self.bars(g, mid, 1)
            self.assertEqual(g.q_want["accents"], start)

    def test_on_the_engine_is_told_and_the_homeostat_leaves_a_backed_off_part_alone(self):
        from sonic_bin.nodes import homeostat as H
        x, sr, g, eng = self.on
        self.assertIsNotNone(g.view["quorum"])
        h = H.Homeostat({}, mode="act", ranges={"pad": {"loud_db": (-40.0, -30.0)}})
        seat = types.SimpleNamespace(playing=True, offer=None, age=100, node=types.SimpleNamespace(gid="p", genome={}))
        fake = types.SimpleNamespace(seats={"pad": seat}, quorum={"pad": 0.2})
        for i in range(40):                             # far too quiet for 160 s, but by its own choice
            h._part(100.0 + 4 * i, "pad", {"loud_db": -60.0, "bright_hz": 280.0}, fake)
        self.assertEqual(h.log, [])


class TestArrangement(unittest.TestCase):
    def test_counts_states_from_each_parts_own_sound_and_ignores_blinks(self):
        from sonic_bin.tools.quorum_run import arrangement
        sr, n = 8000, 200
        t = np.arange(n * sr) / sr
        tone = lambda hz: 0.1 * np.sin(2 * np.pi * hz * t)      # noqa: E731
        pad = tone(300.0)
        pad[100 * sr:150 * sr] = 0.0                    # out for 50 s
        pad[170 * sr:173 * sr] = 0.0                    # a 3 s blink: not a state
        rep = arrangement({"drone": tone(100.0), "pad": pad, "texture": tone(500.0), "accents": tone(700.0)}, sr, skip_s=20)
        self.assertEqual(rep["changes"], 2)
        self.assertEqual([tuple(s["in"]) for s in rep["states"]],
                         [("drone", "pad", "texture", "accents"), ("drone", "texture", "accents"),
                          ("drone", "pad", "texture", "accents")])
        self.assertAlmostEqual(rep["states"][1]["seconds"], 50, delta=6)


if __name__ == "__main__":
    unittest.main()
