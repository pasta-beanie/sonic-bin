"""Saved combinations (sonic_bin/nodes/combos.py): S saves the four nodes with their world and
chord; L brings the newest back (then older ones) on the next bar line; a save is a vote for each
of the four."""
import shutil
import tempfile
import tomllib
import types
import unittest
from unittest import mock
from pathlib import Path

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.nodes import combos as C
from sonic_bin.nodes.group import NODES, ROLES, build_group, load_genome
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}
OTHERS = {"drone": "nebula", "pad": "orbit", "texture": "moss", "accents": "basalt"}
SOLO = {r: [] for r in ROLES}


def group(style="deep_space", donors=FOUNDERS):
    inst = PieceInstance(build_group(donors, style=style, candidates=SOLO), 1, SR, defaults()["safety"])
    return inst, inst.ctx.state.group


class TestCombos(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_a_save_is_one_small_file_per_combination_in_its_world(self):
        inst, g = group("ambient")
        render(inst, 4.0, sr=SR, capture_pre=False)
        t = 1764815411.0
        path = C.save(g, self.root, now=t)
        self.assertEqual(path.parent, self.root / "ambient")
        with open(path, "rb") as f:
            c = tomllib.load(f)
        self.assertEqual(set(c), {"style", "chord", "chord_name", "saved", "nodes"})
        self.assertEqual(c["style"], "ambient")
        self.assertEqual((c["chord"], c["chord_name"]), (g.sc.degree, g.sc.name()))
        self.assertEqual(c["nodes"], FOUNDERS)
        second = C.save(g, self.root, now=t)                # same second: a second file, not a clash
        self.assertNotEqual(second, path)
        self.assertEqual(C.saved("ambient", self.root), [second, path])   # newest first
        self.assertEqual(C.saved("dark_void", self.root), [])
        self.assertEqual(C.load(path)["nodes"], FOUNDERS)
        (self.root / "ambient" / "broken.toml").write_text('style = "ambient"\n')
        with self.assertRaises(ValueError):
            C.load(self.root / "ambient" / "broken.toml")

    def test_a_loaded_combination_plays_from_the_next_bar_line(self):
        _, saved = group("dark_void", OTHERS)
        c = C.load(C.save(saved, self.root))
        inst, g = group("ambient")
        render(inst, 2.0, sr=SR, capture_pre=False)
        built = {r: (gid, g.spec.new_node(r, gid, load_genome(gid))) for r, gid in c["nodes"].items()
                 if gid != g.nodes[r].gid}
        g.pending = {"style": c["style"], "chord": c["chord"], "nodes": built, "name": "dark_void/test"}
        r = render(inst, 8.0, sr=SR, capture_pre=False)
        loaded = [e for e in r.events if e[1] == "combo"]
        self.assertEqual(len(loaded), 1)
        self.assertEqual(round(loaded[0][0] / SR), 4)       # the next bar line (bars are 4 s)
        self.assertEqual({r: g.nodes[r].gid for r in ROLES}, OTHERS)
        self.assertEqual(g.style_name, "dark_void")
        self.assertIsNone(g.pending)
        swaps = [w for w in g.swaps if w[4] == "loaded"]
        self.assertEqual(sorted(w[1] for w in swaps), sorted(r for r in NODES if FOUNDERS[r] != OTHERS[r]))

    def test_s_saves_and_votes_and_l_brings_saves_back_in_turn(self):
        from sonic_bin.app import Session
        inst, g = group("ambient")
        votes = []
        sess = types.SimpleNamespace(engine=types.SimpleNamespace(piece=inst), cfg={"nodes": {"combo_votes": 3}},
                                     nodes_evo=types.SimpleNamespace(vote_combo=lambda g_, w: votes.append(w),
                                                                     lineage_info=lambda gid: {"generation": 7}),
                                     _combo_i={})
        sess.load_combo = lambda g_, newest=False: Session.load_combo(sess, g_, newest)
        with mock.patch.object(C, "COMBOS", self.root):
            Session.nodes_key(sess, "load")
            self.assertIsNone(g.pending)                    # nothing saved in ambient yet
            Session.nodes_key(sess, "save")
            self.assertEqual(votes, [3])                    # [nodes] combo_votes
            self.assertEqual(len(C.saved("ambient", self.root)), 1)
            g.nodes["pad"] = g.spec.new_node("pad", "orbit", load_genome("orbit"))   # then the group moves on ...
            Session.nodes_key(sess, "load")                 # ... and L brings the save back
            self.assertEqual(list(g.pending["nodes"]), ["pad"])
            self.assertEqual(g.pending["nodes"]["pad"][0], "lumen")
            self.assertEqual(g.pending["info"], {"pad": {"generation": 7}})
            self.assertEqual(g.pending["name"], "ambient/" + C.saved("ambient", self.root)[0].stem)
            with mock.patch.object(C.time, "time", return_value=4102444800.0):
                Session.nodes_key(sess, "save")             # a second save: L goes newest, then older
            names = [p.stem for p in C.saved("ambient", self.root)]
            Session.nodes_key(sess, "load")
            self.assertEqual(g.pending["name"], "ambient/" + names[1])
            Session.nodes_key(sess, "load")
            self.assertEqual(g.pending["name"], "ambient/" + names[0])

    def test_a_save_votes_for_each_of_the_four(self):
        from sonic_bin.nodes.evolution import NodesEvolution
        _, g = group()
        sent = []
        ev = types.SimpleNamespace(inq=types.SimpleNamespace(put=sent.append), sync=None, _state=lambda: {},
                                   _lineage=lambda: {gid: {} for gid in FOUNDERS.values()})   # all in the style's population
        for name in ("vote_node", "_mine", "_send"):
            setattr(ev, name, types.MethodType(getattr(NodesEvolution, name), ev))
        NodesEvolution.vote_combo(ev, g, 2)
        self.assertEqual(sorted(m[1] for m in sent), sorted(FOUNDERS[r] for r in NODES))
        for m in sent:
            self.assertEqual((m[0], m[2], m[3]), ("vote", 2, "user"))
            self.assertEqual(m[4], "saved in a combination (deep_space)")
        self.assertEqual(C.VOTES, 2)                         # the default ([nodes] combo_votes)
        from sonic_bin.evo import breeder
        pop = types.SimpleNamespace(state={"votes": {"nebula": 1}}, fits=[])
        pop.add_fitness = lambda gid, kind, value, **kw: pop.fits.append((gid, kind, value))
        pop.save = lambda: None
        with mock.patch("sonic_bin.evo.taste.refresh"):
            breeder._handle(pop, sent[0])
        self.assertEqual(pop.state["votes"][sent[0][1]], (1 if sent[0][1] == "nebula" else 0) + 2)   # two votes' worth


if __name__ == "__main__":
    unittest.main()
