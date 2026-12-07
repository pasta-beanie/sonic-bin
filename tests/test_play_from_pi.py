"""The Mac plays from the Pi (docs/plan-pi-nursery.md, block 6): with [nodes] breeder = "pi" no breeder
process starts, the four-node mode's messages go to the outbox, newcomers come from the pulled copy,
the page says where the breeder is, and a second breeder of the nursery's population is refused."""
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.evo import genome as GN
from sonic_bin.evo import overnight as O
from sonic_bin.evo.mailbox import message as _message, take_inbox
from sonic_bin.evo.verdicts import Verdicts
from sonic_bin.nodes import evolution as NE
from sonic_bin.nodes import group as G
from sonic_bin.nodes.console import Console
from sonic_bin.nodes.group import NODES, build_group
from sonic_bin.tools import pi_link
from sonic_bin.tools import pi_sync as PS

SR = 48000
FOUNDERS = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}   # as test_nodes
SOLO = {r: [] for r in NODES}


class TestPlayFromThePi(unittest.TestCase):
    def setUp(self):
        self.main = Path(tempfile.mkdtemp())                   # evo/ (the donors' population)
        self.root = self.main / "styles" / "ambient"           # the population, bred on the "Pi"
        (self.root / "genomes").mkdir(parents=True)
        for gid in ("a00001", "a00002"):
            g = dict(G.load_genome("moss" if gid == "a00001" else "abyss"), id=gid)
            GN.save(g, self.root / "genomes" / f"{gid}.toml")
        (self.root / "state.json").write_text(json.dumps(
            {"living": ["a00001", "a00002"], "unhealthy": [], "votes": {}, "prefix": "a", "style": "ambient"}))
        (self.root / "lineage.json").write_text(json.dumps(
            {g: {"parents": [], "generation": 1, "born": 1, "fitness": [{"kind": "prelisten", "value": 0.5}]}
             for g in ("a00001", "a00002")}))
        self.inst = PieceInstance(build_group(FOUNDERS, candidates=SOLO), 1, SR, defaults()["safety"])
        self.calls = []
        self.patches = [mock.patch.object(NE, "nursery_root", lambda: self.root),
                        mock.patch.object(PS, "pull", lambda: self.calls.append("pull") or "pulled"),
                        mock.patch.object(PS, "push", lambda: self.calls.append("push") or "sent")]
        for p in self.patches:
            p.start()
        self.ev = NE.NodesEvolution(Console(lambda: self.inst), {}, root=self.main, style="ambient", breeder="pi",
                                    pull_min=10)
        self.v = Verdicts(self.ev.root, self.ev.box, self.main)       # as the app makes them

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
        for r, gid in (("pad", "a00002"), ("texture", "a00001")):
            g.seats[r].node.gid = gid                                            # two of the Pi's organisms play
        self.v.judge("a00001", -1, "texture")
        self.v.saved(self.ev.console.playing(), g.style_name, 2)
        sent = self.outbox()
        self.assertEqual(sent[0], ("vote", "a00001", -1, "user", "- on the habitat page (texture)"))
        self.assertEqual(sorted(m[1] for m in sent[1:]), ["a00001", "a00002"])
        self.assertEqual({m[2] for m in sent[1:]}, {2})
        donors = sorted(g.seats[r].node.gid for r in NODES if g.seats[r].node.gid not in ("a00001", "a00002"))
        self.assertEqual(sorted(m[1] for m in take_inbox(self.main)), donors)   # evo/'s own, as before
        self.assertTrue(self.ev.inq.empty())                                # nothing for a local breeder

    def test_a_newcomer_comes_from_the_pulled_copy(self):
        g = self.inst.ctx.state.group
        for r, gid in (("pad", "a00001"), ("texture", "a00002")):
            g.seats[r].node.gid = gid                                            # both living ones play already
        here = self.ev.console.here()
        self.assertIsNone(self.ev.newcomer("accents", g.seats["accents"].node.gid, here))   # nobody free to come in
        newborn = dict(G.load_genome("ember"), id="a00003")                 # the Pi bred one; a pull brings it
        GN.save(newborn, self.root / "genomes" / "a00003.toml")
        st = json.loads((self.root / "state.json").read_text())
        st["living"].append("a00003")
        (self.root / "state.json").write_text(json.dumps(st))
        lin = json.loads((self.root / "lineage.json").read_text())
        lin["a00003"] = {"parents": ["a00001"], "generation": 2, "born": 2, "fitness": [{"kind": "prelisten", "value": 0.6}]}
        (self.root / "lineage.json").write_text(json.dumps(lin))
        self.ev.pop._files.clear()                                          # as if a second had passed
        gid, genome, info = self.ev.newcomer("accents", g.seats["accents"].node.gid, here)
        self.assertEqual((gid, info["parents"]), ("a00003", ["a00001"]))

    def test_the_session_opens_with_the_pulled_copy(self):
        for _ in range(10):                                  # two living: each plays somewhere, and both are used
            o = NE.opening("ambient", FOUNDERS, main=self.main)
            self.assertEqual(set(o.values()), {"a00001", "a00002"})
            self.assertNotEqual(o["drone"], o["pad"])
        st = json.loads((self.root / "state.json").read_text())
        st["unhealthy"] = ["a00002"]
        (self.root / "state.json").write_text(json.dumps(st))
        o = NE.opening("ambient", FOUNDERS, main=self.main)
        self.assertEqual(set(o.values()), {"a00001"})        # never an unhealthy one
        st["living"], st["unhealthy"] = [], []
        (self.root / "state.json").write_text(json.dumps(st))
        self.assertEqual(NE.opening("ambient", FOUNDERS, main=self.main), FOUNDERS)   # nobody living: the donors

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
        self.v.judge("a00001", 1, "pad")
        self.v.judge("a00002", -1, "texture")
        self.assertTrue(s.note()[0].endswith(" · 0 votes counted, 2 waiting"))
        first = json.loads((self.root / PS.OUTBOX).read_text().splitlines()[0])["mid"]
        st = json.loads((self.root / "state.json").read_text())
        (self.root / "state.json").write_text(json.dumps({**st, "counted": [first]}))   # a pull brings the Pi's word
        with mock.patch.object(pi_link, "link", lambda: pi_link.PiLink("pi", "", "", self.root)):
            s.tally()
        self.assertTrue(s.note()[0].endswith(" · 1 vote counted, 1 waiting"))

    def test_a_vote_the_pi_has_not_confirmed_is_looked_for_again_soon(self):
        s = self.ev.sync
        self.v.judge("a00001", 1, "pad")
        with mock.patch.object(pi_link, "link", lambda: pi_link.PiLink("pi", "", "", self.root)):
            s._soon.clear()
            s.once()                                                        # sent; the pull came before the count
            self.assertTrue(s._soon.is_set())                               # so the next sync comes in SOON_S
            mid = json.loads((self.root / PS.OUTBOX).read_text())["mid"]
            st = json.loads((self.root / "state.json").read_text())
            (self.root / "state.json").write_text(json.dumps({**st, "counted": [mid]}))
            s._soon.clear()
            s.once()                                                        # now the Pi's record has it
            self.assertFalse(s._soon.is_set())                              # back to every pull_min

    def test_every_world_plays_from_the_pi_s_population(self):
        for world in ("ambient",):
            ev = NE.NodesEvolution(Console(lambda: self.inst), {}, root=self.main, style=world, breeder="pi")
            self.assertEqual(ev.root, self.root)
            self.assertIsNotNone(ev.sync)                                   # one population, bred on the Pi
            ev.sync = None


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
