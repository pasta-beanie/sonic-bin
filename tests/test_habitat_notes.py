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

    def test_a_note_after_a_cut_off_line_is_still_kept(self):
        (self.tmp / N.FILE).write_text('{"kind": "note", "id": "a01234", "text": "cut o')      # no newline: a crash
        N.add(self.tmp, "a01234", "kept", "good")
        self.assertEqual([n["text"] for n in N.for_ids(self.tmp, ["a01234"])["a01234"]["notes"]], ["kept"])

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
        N.add(self.tmp, "a00042", "harsh hiss on top", "bad", "texture", "ambient")
        N.kick(self.tmp, "a00042", "texture", "ambient")
        self.assertEqual(N.kicked(self.tmp), {"a00042"})
        self.assertTrue(N.for_ids(self.tmp, ["a00042"])["a00042"]["kicked"])
        text = N.report(self.tmp)
        self.assertIn("a00042", text)
        self.assertIn("BAD (texture, ambient): harsh hiss on top", text)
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

    def test_an_old_note_on_an_organism_with_a_new_one_is_not_shown_as_new(self):
        N.add(self.tmp, "a00003", "old bad note", "bad")
        N.kick(self.tmp, "a00003", "drone")
        N.mark_reviewed(self.tmp)
        with mock.patch("time.time", return_value=4e9):
            N.add(self.tmp, "a00003", "new good note", "good")
        text = N.report(self.tmp, new_only=True)
        self.assertIn("new good note", text)
        self.assertNotIn("old bad note", text)
        self.assertIn("1 good notes, 0 bad notes, 1 kicked out.", text)
        self.assertIn("## a00003 (kicked out)", text)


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
        from sonic_bin.evo.verdicts import Verdicts
        self.b = B.WebBridge({"port": 0})
        self.b.verdicts = Verdicts(self.tmp, main_root=self.tmp)       # never the real evo/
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
        note = {"id": "a01234", "text": "warm, but the clicks are annoying", "vote": -1, "role": "texture", "world": "ambient"}
        self.assertEqual(self.req("POST", "/verdict", json.dumps(note))[0], 403)        # only the page
        status, body = self.req("POST", "/verdict", json.dumps(note), h)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["note"]["text"], note["text"])
        self.assertEqual(self.req("POST", "/verdict", json.dumps({**note, "vote": 0, "text": " "}), h)[0], 400)
        status, body = self.req("GET", "/notes?ids=a01234,a00001")
        got = json.loads(body)
        self.assertEqual(got["a01234"]["notes"][0]["tone"], "bad")
        self.assertEqual(got["a00001"]["notes"], [])

    def test_a_part_that_makes_no_sound_takes_notes_but_no_votes(self):
        """Goal loop 6-7 Dec: a vote on a silent part would judge what nobody hears."""
        h = {"X-Sonicbin": "1"}
        reacted = []
        from types import SimpleNamespace
        from sonic_bin.nodes.reactions import Reactions
        self.b.reactions = Reactions(
            SimpleNamespace(silent=lambda role, gid: "the world's wash on the drone's note" if role == "pad" else None),
            verdicts=self.b.verdicts_now, later=self.b.put,
            moments=SimpleNamespace(mark=lambda kind, gid, role, **x: reacted.append((kind, gid, role))))
        pad = {"id": "a01111", "role": "pad", "world": "ambient"}
        for body in ({**pad, "vote": 1, "text": ""}, {**pad, "vote": -1, "text": "too bright"}, {**pad, "kick": True}):
            status, data = self.req("POST", "/verdict", json.dumps(body), h)
            self.assertEqual(status, 409)
            self.assertIn("makes no sound in this world", json.loads(data)["error"])
        status, data = self.req("POST", "/verdict", json.dumps({**pad, "vote": 0, "text": "lovely wash"}), h)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["note"]["heard"], "the world's wash on the drone's note")
        self.assertEqual(self.req("POST", "/verdict", json.dumps({"id": "a02222", "role": "drone", "world": "ambient",
                                                                  "vote": 1, "text": ""}), h)[0], 200)
        self.assertEqual(reacted, [("refused", "a01111", "pad")] * 3 + [("note", "a01111", "pad"), ("vote", "a02222", "drone")])
        self.assertFalse(list(self.tmp.glob("inbox-*")) and any("a01111" in f.read_text() for f in self.tmp.glob("inbox-*")))


class TestSilentParts(unittest.TestCase):
    def test_the_group_knows_which_parts_make_no_sound(self):
        from sonic_bin.config import defaults
        from sonic_bin.engine.piece import PieceInstance
        from sonic_bin.nodes.group import ROLES, build_group
        inst = PieceInstance(build_group({"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"},
                                         style="ambient", candidates={r: [] for r in ROLES}), 1, 48000, defaults()["safety"])
        g = inst.ctx.state.group
        self.assertIsNone(g.silent("pad"))                                               # heard since 8 Dec (-10 dB)
        pad = g.seats["pad"].node.genome["pad"]
        was, pad["level"] = pad["level"], 0.0
        self.assertEqual(g.silent("pad"), "the world's wash on the drone's note")      # a pad with no level of its own
        pad["level"] = was
        self.assertIsNone(g.silent("drone"))
        tex = g.seats["texture"].node.genome["texture"]
        self.assertIsNone(g.silent("texture")) if tex["level"] > 0 else None
        tex["level"], tex["field"] = 0.0, ""
        self.assertEqual(g.silent("texture"), "the world's forest recording")
        tex["field"], tex["field_level"] = "rain", 0.3                                   # its own recording: heard
        self.assertIsNone(g.silent("texture"))


if __name__ == "__main__":
    unittest.main()
