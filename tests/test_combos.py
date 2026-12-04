"""Saved combinations (sonic_bin/nodes/combos.py, overnight plan block 2): S saves the four nodes
and the pulse with their tempo, chord and style; L brings the newest back (then older ones) on the
next 4-bar line; a save is a vote for each of the four."""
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
from sonic_bin.nodes.group import NODES, ROLES, STYLES, build_group, load_genome
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = {"pulse": "chip", "bass": "chip", "harmony": "breath", "melody": "automaton", "texture": "lattice"}
OTHERS = {"pulse": "chip", "bass": "chip", "harmony": "beat", "melody": "text", "texture": "logistic"}
SOLO = {r: [] for r in ROLES}


def group(style="idm", donors=FOUNDERS):
    inst = PieceInstance(build_group(donors, style=style, candidates=SOLO), 1, SR, defaults()["safety"])
    return inst, inst.ctx.state.group


class TestCombos(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_a_save_is_one_small_file_per_combination_in_its_style(self):
        inst, g = group("chip")
        render(inst, 4.0, sr=SR, capture_pre=False)
        t = 1764815411.0
        path = C.save(g, self.root, now=t)
        self.assertEqual(path.parent, self.root / "chip")
        with open(path, "rb") as f:
            c = tomllib.load(f)
        self.assertEqual(set(c), {"style", "bpm", "chord", "chord_name", "saved", "nodes"})
        self.assertEqual(c["style"], "chip")
        self.assertEqual(c["bpm"], STYLES["chip"]["start_bpm"])
        self.assertEqual(c["chord"], g.chord_i)
        self.assertEqual(c["nodes"], FOUNDERS)
        second = C.save(g, self.root, now=t)                # same second: a second file, not a clash
        self.assertNotEqual(second, path)
        self.assertEqual(C.saved("chip", self.root), [second, path])   # newest first
        self.assertEqual(C.saved("ambient", self.root), [])
        self.assertEqual(C.load(path)["nodes"], FOUNDERS)
        (self.root / "chip" / "broken.toml").write_text('style = "chip"\n')
        with self.assertRaises(ValueError):
            C.load(self.root / "chip" / "broken.toml")

    def test_a_loaded_combination_plays_from_the_next_4_bar_line(self):
        _, saved = group("chip", OTHERS)
        saved.chord_i = 3
        c = C.load(C.save(saved, self.root))
        inst, g = group("idm")
        built = {r: (gid, g.spec.new_node(r, gid, load_genome(gid))) for r, gid in c["nodes"].items() if r in NODES}
        g.pending = {"style": c["style"], "bpm": 150.0, "chord": c["chord"], "nodes": built,
                     "pulse": c["nodes"]["pulse"], "name": "chip/test"}
        for kind in ("own", "four", "heartbeat"):           # built here, never on the audio thread
            g.spec.pulse_node(c["nodes"]["pulse"], kind)
        r = render(inst, 16.0, sr=SR, capture_pre=False)
        first = min(e[0] for e in r.events if e[1] == "score")
        loaded = [e for e in r.events if e[1] == "combo"]
        self.assertEqual(len(loaded), 1)
        self.assertEqual(round((loaded[0][0] - first) / (SR * 60.0 * 4 / g.spec.bpm)), 4)    # bar 4
        self.assertEqual({r: g.nodes[r].gid for r in ROLES}, OTHERS)
        self.assertEqual(g.style_name, "chip")
        self.assertEqual(g.p._engine.transport.bpm, 150.0)
        self.assertEqual(g.chord_i, 3)
        self.assertIsNone(g.pending)
        swaps = [w for w in g.swaps if w[4] == "loaded"]
        self.assertEqual(sorted(w[1] for w in swaps), sorted(r for r in NODES if FOUNDERS[r] != OTHERS[r]))

    def test_s_saves_and_votes_and_l_brings_saves_back_in_turn(self):
        from sonic_bin.app import Session
        inst, g = group("chip")
        votes = []
        sess = types.SimpleNamespace(engine=types.SimpleNamespace(piece=inst), cfg={"nodes": {"combo_votes": 3}},
                                     nodes_evo=types.SimpleNamespace(vote_combo=lambda g_, w: votes.append(w),
                                                                     lineage_info=lambda gid: {"generation": 7}),
                                     _combo_i={})
        sess.load_combo = lambda g_, newest=False: Session.load_combo(sess, g_, newest)
        with mock.patch.object(C, "COMBOS", self.root):
            Session.nodes_key(sess, "load")
            self.assertIsNone(g.pending)                    # nothing saved in chip yet
            Session.nodes_key(sess, "save")
            self.assertEqual(votes, [3])                    # [nodes] combo_votes
            self.assertEqual(len(C.saved("chip", self.root)), 1)
            g.nodes["melody"] = g.spec.new_node("melody", "text", load_genome("text"))   # then the group moves on ...
            Session.nodes_key(sess, "load")                 # ... and L brings the save back
            self.assertEqual(list(g.pending["nodes"]), ["melody"])
            self.assertEqual(g.pending["nodes"]["melody"][0], "automaton")
            self.assertEqual(g.pending["info"], {"melody": {"generation": 7}})
            self.assertEqual(g.pending["name"], "chip/" + C.saved("chip", self.root)[0].stem)
            self.assertTrue(all(("chip", k) in g.spec._pulse_cache for k in ("own", "four", "heartbeat")))
            with mock.patch.object(C.time, "time", return_value=4102444800.0):
                Session.nodes_key(sess, "save")             # a second save: L goes newest, then older
            names = [p.stem for p in C.saved("chip", self.root)]
            Session.nodes_key(sess, "load")
            self.assertEqual(g.pending["name"], "chip/" + names[1])
            Session.nodes_key(sess, "load")
            self.assertEqual(g.pending["name"], "chip/" + names[0])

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
            self.assertEqual(m[4], "saved in a combination (idm)")
        self.assertEqual(C.VOTES, 2)                         # the default ([nodes] combo_votes)
        from sonic_bin.evo import breeder
        pop = types.SimpleNamespace(state={"votes": {"chip": 1}}, fits=[])
        pop.add_fitness = lambda gid, kind, value, **kw: pop.fits.append((gid, kind, value))
        pop.save = lambda: None
        with mock.patch("sonic_bin.evo.taste.refresh"):
            breeder._handle(pop, sent[0])
        self.assertEqual(pop.state["votes"][sent[0][1]], (1 if sent[0][1] == "chip" else 0) + 2)   # two votes' worth


if __name__ == "__main__":
    unittest.main()
