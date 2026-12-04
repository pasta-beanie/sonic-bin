"""The Mac plays from the Pi (docs/plan-pi-nursery.md, block 6): with [nodes] breeder = "pi" no breeder
process starts, the four-node mode's messages go to the outbox, newcomers come from the pulled copy,
the page says where the breeder is, and a second breeder of the nursery's population is refused."""
import json
import shutil
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.evo import genome as GN
from sonic_bin.evo import overnight as O
from sonic_bin.evo.review import _message, take_inbox
from sonic_bin.nodes import evolution as NE
from sonic_bin.nodes import group as G
from sonic_bin.nodes.group import NODES, build_group
from sonic_bin.tools import pi_sync as PS

SR = 48000
FOUNDERS = {"pulse": "chip", "bass": "chip", "harmony": "breath", "melody": "automaton", "texture": "lattice"}   # as test_nodes
SOLO = {r: [] for r in ("pulse", "bass", "harmony", "melody", "texture")}


class TestPlayFromThePi(unittest.TestCase):
    def setUp(self):
        self.main = Path(tempfile.mkdtemp())                   # evo/ (the donors' population)
        self.root = self.main / "styles" / "idm"               # the style's population, bred on the "Pi"
        (self.root / "genomes").mkdir(parents=True)
        for gid in ("c00001", "c00002"):
            g = dict(G.load_genome("lattice" if gid == "c00001" else "automaton"), id=gid)
            GN.save(g, self.root / "genomes" / f"{gid}.toml")
        (self.root / "state.json").write_text(json.dumps(
            {"living": ["c00001", "c00002"], "unhealthy": [], "votes": {}, "prefix": "c", "style": "idm"}))
        (self.root / "lineage.json").write_text(json.dumps(
            {g: {"parents": [], "generation": 1, "born": 1, "fitness": [{"kind": "prelisten", "value": 0.5}]}
             for g in ("c00001", "c00002")}))
        self.inst = PieceInstance(build_group(FOUNDERS, candidates=SOLO), 1, SR, defaults()["safety"])
        self.calls = []
        self.patches = [mock.patch.object(NE, "nursery_root", lambda: self.root),
                        mock.patch.object(PS, "pull", lambda: self.calls.append("pull") or "pulled"),
                        mock.patch.object(PS, "push", lambda: self.calls.append("push") or "sent")]
        for p in self.patches:
            p.start()
        sess = types.SimpleNamespace(engine=types.SimpleNamespace(piece=self.inst), cfg={})
        self.ev = NE.NodesEvolution(sess, {}, root=self.main, style="idm", breeder="pi", pull_min=10)

    def tearDown(self):
        if self.ev.sync is not None:
            self.ev.sync.finish(timeout=2)
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.main, ignore_errors=True)

    def outbox(self):
        p = self.root / PS.OUTBOX
        return [_message(json.loads(ln)) for ln in p.read_text().splitlines()] if p.exists() else []

    def test_no_breeder_process_starts_and_the_copy_is_pulled(self):
        self.ev.start()
        deadline = time.time() + 5
        while self.calls[:2] != ["push", "pull"] and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.calls[:2], ["push", "pull"])                 # at once, then every pull_min
        self.assertIsNone(self.ev.proc.pid)                                 # never started
        self.ev.stop()
        self.assertEqual(self.calls[-1], "push")                            # what's waiting goes at quit

    def test_the_four_node_mode_s_messages_go_to_the_outbox(self):
        g = self.inst.ctx.state.group
        for r, gid in (("melody", "c00002"), ("texture", "c00001")):
            g.nodes[r].gid = gid                                            # two of the Pi's organisms play
        self.ev.vote_node("c00001", -1, "- on the habitat page (texture)")
        self.ev.vote_combo(g, 2)
        sent = self.outbox()
        self.assertEqual(sent[0], ("vote", "c00001", -1, "user", "- on the habitat page (texture)"))
        self.assertEqual(sorted(m[1] for m in sent[1:]), ["c00001", "c00002"])
        self.assertEqual({m[2] for m in sent[1:]}, {2})
        donors = sorted(g.nodes[r].gid for r in NODES if g.nodes[r].gid not in ("c00001", "c00002"))
        self.assertEqual(sorted(m[1] for m in take_inbox(self.main)), donors)   # evo/'s own, as before
        self.assertTrue(self.ev.inq.empty())                                # nothing for a local breeder

    def test_a_newcomer_comes_from_the_pulled_copy(self):
        g = self.inst.ctx.state.group
        self.assertIsNone(self.ev.newcomer(g, "harmony"))                   # nobody living plays harmony yet
        newborn = dict(G.load_genome("beat"), id="c00003")                # the Pi bred one; a pull brings it
        GN.save(newborn, self.root / "genomes" / "c00003.toml")
        st = json.loads((self.root / "state.json").read_text())
        st["living"].append("c00003")
        (self.root / "state.json").write_text(json.dumps(st))
        lin = json.loads((self.root / "lineage.json").read_text())
        lin["c00003"] = {"parents": ["c00001"], "generation": 2, "born": 2, "fitness": [{"kind": "prelisten", "value": 0.6}]}
        (self.root / "lineage.json").write_text(json.dumps(lin))
        self.ev.__dict__.pop("_cache", None)                               # as if a second had passed
        gid, node, info = self.ev.newcomer(g, "harmony")
        self.assertEqual((gid, info["parents"]), ("c00003", ["c00001"]))

    def test_the_session_opens_with_the_pulled_copy(self):
        for _ in range(10):                                  # c00001 and c00002 each play melody or texture
            o = NE.opening("idm", FOUNDERS, main=self.main)
            self.assertEqual({o["melody"], o["texture"]}, {"c00001", "c00002"})   # one organism per node
            self.assertEqual((o["pulse"], o["bass"], o["harmony"]), ("chip", "chip", "breath"))   # nobody living plays these
        st = json.loads((self.root / "state.json").read_text())
        st["unhealthy"] = ["c00002"]
        (self.root / "state.json").write_text(json.dumps(st))
        o = NE.opening("idm", FOUNDERS, main=self.main)
        self.assertNotIn("c00002", o.values())                # never an unhealthy one
        self.assertEqual(sorted(o[r] == FOUNDERS[r] for r in ("melody", "texture")), [False, True])   # the other keeps its donor
        self.assertEqual(NE.opening("ambient", FOUNDERS, main=self.main), FOUNDERS)   # no population yet: the donors

    def test_the_page_says_where_the_breeder_is(self):
        s = self.ev.sync
        t0 = s.started
        self.assertEqual(s.note(t0 + 5), ("breeder: Pi, first pull ...", False))
        s.last_pull = time.mktime(time.strptime("2026-12-04 15:02", "%Y-%m-%d %H:%M"))
        self.assertEqual(s.note(s.last_pull + 60), ("breeder: Pi, last pull 15:02", False))
        self.assertEqual(s.note(s.last_pull + 31 * 60),
                         ("breeder: Pi, not reached for 31 min (playing the last copy)", True))
        g = self.inst.ctx.state.group
        s.last_pull = time.time()                                           # just pulled
        self.ev.poll()                                                      # the window shows these, once a bar
        self.assertTrue(g.breeder)
        self.assertTrue(g.breeder_note.startswith("breeder: Pi"))
        self.assertFalse(g.breeder_warn)

    def test_the_page_counts_the_votes_the_pi_has_counted(self):
        s = self.ev.sync
        s.last_pull = time.time()
        self.ev.vote_node("c00001", 1, "+ on the habitat page (melody)")
        self.ev.vote_node("c00002", -1, "- on the habitat page (texture)")
        self.assertTrue(s.note()[0].endswith(" · 0 votes counted, 2 waiting"))
        first = json.loads((self.root / PS.OUTBOX).read_text().splitlines()[0])["mid"]
        st = json.loads((self.root / "state.json").read_text())
        (self.root / "state.json").write_text(json.dumps({**st, "counted": [first]}))   # a pull brings the Pi's word
        with mock.patch.object(PS, "_where", lambda: ("pi", "", "", self.root)):
            s.tally()
        self.assertTrue(s.note()[0].endswith(" · 1 vote counted, 1 waiting"))

    def test_a_vote_the_pi_has_not_confirmed_is_looked_for_again_soon(self):
        s = self.ev.sync
        self.ev.vote_node("c00001", 1, "+ on the habitat page (melody)")
        with mock.patch.object(PS, "_where", lambda: ("pi", "", "", self.root)):
            s._soon.clear()
            s.once()                                                        # sent; the pull came before the count
            self.assertTrue(s._soon.is_set())                               # so the next sync comes in SOON_S
            mid = json.loads((self.root / PS.OUTBOX).read_text())["mid"]
            st = json.loads((self.root / "state.json").read_text())
            (self.root / "state.json").write_text(json.dumps({**st, "counted": [mid]}))
            s._soon.clear()
            s.once()                                                        # now the Pi's record has it
            self.assertFalse(s._soon.is_set())                              # back to every pull_min

    def test_another_style_keeps_its_own_breeder(self):
        sess = types.SimpleNamespace(engine=types.SimpleNamespace(piece=self.inst), cfg={})
        ev = NE.NodesEvolution(sess, {}, root=self.main, style="ambient", breeder="pi")
        self.assertIsNone(ev.sync)                                          # the Pi breeds only its own


class TestOneWriter(unittest.TestCase):
    def test_a_second_breeder_of_the_nursery_s_population_is_refused(self):
        conf = defaults()
        conf.setdefault("nodes", {})["breeder"] = "pi"
        nursery = O.ROOT / conf["nursery"]["root"]
        with mock.patch.object(O.socket, "gethostname", lambda: "Bens-MacBook-Air.local"):
            why = O.second_writer(nursery, conf)
            self.assertIn('breeder = "pi"', why)
            self.assertIsNone(O.second_writer(O.ROOT / "evo", conf))         # evolve mode's is fine
            with mock.patch.object(O, "load", lambda: conf), mock.patch.object(O, "print", create=True) as said:
                self.assertEqual(O.main(["--root", str(nursery), "--hours", "0.01"]), 1)
            self.assertIn("a second breeder", said.call_args[0][0])
        with mock.patch.object(O.socket, "gethostname", lambda: "raspberrypi"):
            self.assertIsNone(O.second_writer(nursery, conf))               # on the Pi itself: the nursery
        conf["nodes"]["breeder"] = "local"
        self.assertIsNone(O.second_writer(nursery, conf))


if __name__ == "__main__":
    unittest.main()
