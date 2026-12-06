"""Ben's notes under each organism on the habitat page, and its kick-out (6 Dec 2026): notes are kept
on this Mac in the population folder (evo/notes.py), a kicked organism leaves the habitat at once
(evo/view.py), the breeder retires it (archived, kept) on a "retire" message, its down-vote is strong
(three votes in its fitness, three votes' worth in the taste model), and the group swaps it out at
the next bar line."""
import http.client
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.config import ROOT
from sonic_bin.evo import mailbox as M
from sonic_bin.evo import notes as N


class TestNotes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_note_is_kept_and_read_back_by_organism(self):
        N.add(self.tmp, "a01234", "  lovely slow   swell, but the bells are harsh ", "good", "pad", "ambient")
        N.add(self.tmp, "a01234", "too bright at the top", "bad")
        N.add(self.tmp, "a00007", "nothing happens", "")
        got = N.for_ids(self.tmp, ["a01234", "a09999"])
        self.assertEqual([n["text"] for n in got["a01234"]["notes"]],
                         ["lovely slow swell, but the bells are harsh", "too bright at the top"])
        self.assertEqual([n["tone"] for n in got["a01234"]["notes"]], ["good", "bad"])
        self.assertEqual(got["a09999"], {"notes": [], "kicked": False})
        self.assertFalse(got["a01234"]["kicked"])

    def test_empty_notes_odd_ids_and_odd_tones_are_refused(self):
        for gid, text, tone in (("a01", "   ", ""), ("../etc", "x", ""), ("a01", "x", "meh"), ("", "x", "")):
            with self.assertRaises(ValueError):
                N.add(self.tmp, gid, text, tone)
        self.assertEqual(N.read(self.tmp), [])

    def test_a_damaged_line_is_skipped(self):
        N.add(self.tmp, "a01", "fine")
        with open(self.tmp / N.FILE, "a") as f:
            f.write('{"kind": "note", "id": "a02", "te\n')
        N.add(self.tmp, "a03", "also fine")
        self.assertEqual([d["id"] for d in N.read(self.tmp)], ["a01", "a03"])

    def test_a_kick_is_remembered_and_shows_in_the_review(self):
        self.assertEqual(N.kicked(self.tmp), set())
        N.add(self.tmp, "a00042", "harsh hiss on top", "bad", "texture", "dark_void")
        N.kick(self.tmp, "a00042", "texture", "dark_void")
        self.assertEqual(N.kicked(self.tmp), {"a00042"})
        self.assertTrue(N.for_ids(self.tmp, ["a00042"])["a00042"]["kicked"])
        text = N.report(self.tmp)
        self.assertIn("a00042", text)
        self.assertIn("BAD (texture, dark_void): harsh hiss on top", text)
        self.assertIn("KICKED OUT", text)
        self.assertIn("1 bad notes", text)

    def test_the_review_can_show_only_what_is_new(self):
        N.add(self.tmp, "a00001", "old note", "good")
        N.mark_reviewed(self.tmp)
        self.assertIn("Nothing new", N.report(self.tmp, new_only=True))
        with mock.patch("time.time", return_value=4e9):
            N.add(self.tmp, "a00002", "new note", "bad")
        text = N.report(self.tmp, new_only=True)
        self.assertIn("a00002", text)
        self.assertNotIn("a00001", text)


class TestKickOut(unittest.TestCase):
    def setUp(self):
        from sonic_bin.nodes.evolution import style_root
        self.main = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "evo" / "founders", self.main / "founders")
        self.root = style_root("ambient", self.main)

    def tearDown(self):
        shutil.rmtree(self.main, ignore_errors=True)

    def test_a_kicked_organism_leaves_the_living_the_habitat_chooses_from_at_once(self):
        from sonic_bin.evo.view import PopulationView
        v = PopulationView(self.root)
        living = v.living()
        self.assertGreater(len(living), 1)
        N.kick(self.root, living[0], "drone")
        self.assertEqual(v.living(), living[1:])
        self.assertIn(living[0], v.state()["living"])            # the breeder's own record is untouched

    def test_retire_travels_through_the_mailbox(self):
        ln = M.line(M.retire("a00042", "kicked out on the habitat page (pad)"))
        self.assertEqual(M.message(json.loads(ln)), ("retire", "a00042", "kicked out on the habitat page (pad)"))
        M.InboxBox(self.root).retire("a00042", "why")
        self.assertIn(("retire", "a00042", "why"), M.take_inbox(self.root, []))

    def test_the_breeder_retires_a_kicked_organism_and_keeps_it(self):
        from sonic_bin.evo.breeder import _handle
        from sonic_bin.evo.population import Population
        pop = Population(self.root)
        gid = pop.state["living"][0]
        _handle(pop, ("vote", gid, -3, "user", "kicked out on the habitat page (drone)"))
        _handle(pop, ("retire", gid, "kicked out on the habitat page (drone, ambient)"))
        pop = Population(self.root)
        self.assertNotIn(gid, pop.state["living"])
        self.assertTrue((self.root / "archive" / f"{gid}.toml").exists())      # kept, never deleted
        self.assertEqual(pop.lineage[gid]["status"], "archived")
        self.assertIn("kicked", pop.lineage[gid])
        self.assertEqual(pop.state["votes"][gid], -3)

    def test_a_kick_weighs_three_votes_in_the_taste_model(self):
        from sonic_bin.evo import taste
        from sonic_bin.evo.population import Population
        pop = Population(self.root)
        a, b = pop.state["living"][:2]
        pop.add_fitness(a, "vote", -3.0, by="user", why="kicked out on the habitat page (pad)")
        pop.add_fitness(b, "vote", -1.0, by="user", why="- on the habitat page (pad)")
        with mock.patch.object(taste, "features", return_value=[0.0]):
            X, y, sw, ids = taste.votes(pop)
        w = dict(zip(ids, sw))
        self.assertEqual((w[a], w[b]), (taste.KICK_WEIGHT, 1.0))

    def test_the_habitat_sends_a_strong_down_vote_and_a_retire(self):
        from sonic_bin.nodes.evolution import KICK_VOTES, NodesEvolution
        sent = []
        ev = NodesEvolution.__new__(NodesEvolution)
        ev.root, ev.box, ev.donor_box = self.root, mock.Mock(), mock.Mock()
        ev._mine = lambda gid: True
        ev.box.vote.side_effect = lambda *a: sent.append(("vote",) + a)
        ev.box.retire.side_effect = lambda *a: sent.append(("retire",) + a)
        ev.kick("a00042", "pad", "ambient")
        self.assertEqual(sent[0][:3], ("vote", "a00042", -KICK_VOTES))
        self.assertTrue(sent[0][4].startswith("kicked out"))
        self.assertEqual(sent[1][:2], ("retire", "a00042"))
        self.assertEqual(N.kicked(self.root), {"a00042"})


class TestKickedNodeLeaves(unittest.TestCase):
    def test_a_kicked_node_is_swapped_out_at_the_next_bar_line(self):
        from sonic_bin.config import defaults
        from sonic_bin.engine.piece import PieceInstance
        from sonic_bin.nodes.group import build_group
        from sonic_bin.tools.offline import render
        founders = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}
        cands = {"drone": ["nebula", "abyss"], "pad": [], "texture": [], "accents": []}
        m = build_group(founders, candidates=cands, rate=0.0)        # the slowest: no swap but the kick's
        inst = PieceInstance(m, 1, 48000, defaults()["safety"])
        g = inst.ctx.state.group if getattr(inst, "ctx", None) and inst.ctx.state else None
        if g is None:
            render(inst, 0.1, sr=48000, capture_pre=False)
            g = inst.ctx.state.group
        self.assertFalse(g.kick("drone", "someone-else"))
        self.assertTrue(g.kick("drone", "nebula"))
        r = render(inst, 30.0, sr=48000, capture_pre=False)
        swaps = [e for e in r.events if e[1] == "swap"]
        self.assertEqual([(e[2], e[3], e[4], e[5]) for e in swaps], [("drone", "nebula", "abyss", "kicked out")])
        self.assertFalse(g.seats["drone"].kicked)


class TestNotesOnThePage(unittest.TestCase):
    def setUp(self):
        from sonic_bin.web import bridge as B
        self.tmp = Path(tempfile.mkdtemp())
        self.b = B.WebBridge({"port": 0, "notes_root": self.tmp})
        self.b.start()

    def tearDown(self):
        self.b.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.b.port, timeout=5)
        c.request(method, path, body=body, headers={"Host": f"127.0.0.1:{self.b.port}", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_a_note_from_the_page_is_kept_and_shown_again(self):
        h = {"X-Sonicbin": "1"}
        note = {"id": "a01234", "text": "warm, but the clicks are annoying", "tone": "bad", "role": "texture", "world": "ambient"}
        self.assertEqual(self.req("POST", "/notes", json.dumps(note))[0], 403)          # only the page
        status, body = self.req("POST", "/notes", json.dumps(note), h)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["text"], note["text"])
        self.assertEqual(self.req("POST", "/notes", json.dumps({**note, "text": " "}), h)[0], 400)
        status, body = self.req("GET", "/notes?ids=a01234,a00001")
        got = json.loads(body)
        self.assertEqual(got["a01234"]["notes"][0]["tone"], "bad")
        self.assertEqual(got["a00001"]["notes"], [])

    def test_a_kick_reaches_the_four_node_mode(self):
        h = {"X-Sonicbin": "1"}
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "kick", "role": "pad", "id": "a01234"}), h)[0], 204)
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "kick", "role": "bass", "id": "a01234"}), h)[0], 400)
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "kick", "role": "pad", "id": "../x"}), h)[0], 400)
        self.assertEqual(list(self.b.commands()), [("nodes", "kick", "pad", "a01234")])


if __name__ == "__main__":
    unittest.main()
