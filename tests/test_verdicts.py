"""Ben's verdicts (evo/verdicts.py, 6 Dec 2026): every vote, note, kick-out and save names its organism
by id and lands on that one, in the population it lives in, even after it has left the group. Run on
a temporary population; the page's side is checked through the habitat's own web server."""
import http.client
import json
import shutil
import tempfile
import types
import unittest
from pathlib import Path

from sonic_bin.evo import notes as N
from sonic_bin.evo import verdicts as V
from sonic_bin.evo.mailbox import OUTBOX, QueueBox, message, take_inbox
from sonic_bin.evo.taste import KICKED_WHY


def population(main: Path) -> Path:
    """evo/ (main) and its ambient population with two living organisms, a00001 and a00002."""
    root = main / "styles" / "ambient"
    (root / "genomes").mkdir(parents=True)
    (root / "state.json").write_text(json.dumps({"living": ["a00001", "a00002"], "unhealthy": [], "votes": {},
                                                 "prefix": "a", "style": "ambient"}))
    (root / "lineage.json").write_text(json.dumps({g: {"parents": [], "generation": 1, "born": 1, "fitness": []}
                                                   for g in ("a00001", "a00002")}))
    return root


class TestVerdicts(unittest.TestCase):
    def setUp(self):
        self.main = Path(tempfile.mkdtemp())
        self.root = population(self.main)
        self.sent = []                                          # the breeder's queue
        self.v = V.Verdicts(self.root, QueueBox(types.SimpleNamespace(put=self.sent.append)), self.main)

    def tearDown(self):
        shutil.rmtree(self.main, ignore_errors=True)

    def test_a_vote_goes_to_the_organism_named(self):
        got = self.v.judge("a00002", -1, "texture", "ambient")
        self.assertEqual(got, {"id": "a00002", "vote": -1, "note": None, "kicked": False, "mid": None})
        self.assertEqual(self.sent, [("vote", "a00002", -1, "user", "- on the habitat page (texture)")])
        self.assertEqual(N.read(self.root), [])                 # no note typed: none kept

    def test_a_vote_and_its_note_land_on_the_same_organism(self):
        got = self.v.judge("a00001", 1, "pad", "ambient", "  warm   and slow ")
        self.assertEqual(self.sent, [("vote", "a00001", 1, "user", "+ on the habitat page (pad)")])
        self.assertEqual(got["note"]["text"], "warm and slow")
        kept = N.for_ids(self.root, ["a00001"])["a00001"]["notes"]
        self.assertEqual([(n["text"], n["tone"], n["world"]) for n in kept], [("warm and slow", "good", "ambient")])

    def test_a_note_alone_casts_no_vote(self):
        self.v.judge("a00001", 0, "drone", "ambient", "too loud at the start")
        self.assertEqual(self.sent, [])
        self.assertEqual(N.for_ids(self.root, ["a00001"])["a00001"]["notes"][0]["tone"], "")

    def test_bad_verdicts_are_refused_and_nothing_is_kept(self):
        for gid, value, text in (("a00001", 0, " "), ("../x", 1, ""), ("", 1, ""), ("a00001", 2, "")):
            with self.assertRaises(ValueError):
                self.v.judge(gid, value, "pad", "ambient", text)
        self.assertEqual((self.sent, N.read(self.root)), ([], []))

    def test_a_donor_from_evo_gets_its_votes_there(self):
        self.v.judge("nebula", 1, "drone", "ambient")
        self.assertEqual(self.sent, [])
        self.assertEqual(take_inbox(self.main), [("vote", "nebula", 1, "user", "+ on the habitat page (drone)")])

    def test_a_newborn_not_yet_pulled_is_still_this_population_s(self):
        self.v.judge("a00077", 1, "pad", "ambient")             # the Pi's prefix: not a donor
        self.assertEqual([m[1] for m in self.sent], ["a00077"])

    def test_a_six_digit_id_past_99999_is_still_this_population_s(self):
        self.v.judge("a100001", 1, "pad", "ambient")            # fossilised: in neither lineage nor the group
        self.assertEqual([m[1] for m in self.sent], ["a100001"])

    def test_a_kick_is_noted_voted_down_hard_and_retired(self):
        got = self.v.kick("a00002", "pad", "ambient")
        self.assertEqual(got, {"id": "a00002", "vote": -V.KICK_VOTES, "note": None, "kicked": True, "mid": None})
        self.assertEqual(N.kicked(self.root), {"a00002"})
        vote, retire = self.sent
        self.assertEqual(vote[:4], ("vote", "a00002", -V.KICK_VOTES, "user"))
        self.assertTrue(vote[4].startswith(KICKED_WHY))         # the taste model weighs it as a kick
        self.assertEqual(retire[:2], ("retire", "a00002"))

    def test_a_kicked_donor_is_voted_down_in_evo_but_not_retired(self):
        self.v.kick("frost", "texture", "ambient")
        self.assertEqual(self.sent, [])
        self.assertEqual([m[0] for m in take_inbox(self.main)], ["vote"])
        self.assertEqual(N.kicked(self.root), {"frost"})        # but it leaves this habitat

    def test_a_save_votes_for_each_of_the_four(self):
        four = {"drone": "a00001", "pad": "a00002", "texture": "frost", "accents": "prism"}
        self.v.saved(four, "ambient", 2)
        self.assertEqual(sorted(m[1] for m in self.sent), ["a00001", "a00002"])
        self.assertEqual(sorted(m[1] for m in take_inbox(self.main)), ["frost", "prism"])
        self.assertEqual({m[4] for m in self.sent}, {"saved in a combination (ambient)"})


class TestBreedingOff(unittest.TestCase):
    """No breeder here: a verdict is never thrown away."""

    def setUp(self):
        self.main = Path(tempfile.mkdtemp())
        self.root = population(self.main)

    def tearDown(self):
        shutil.rmtree(self.main, ignore_errors=True)

    def test_with_the_pi_breeding_votes_wait_in_the_outbox(self):
        V.for_habitat({"breeder": "pi"}, self.root).kick("a00001", "pad", "ambient")
        lines = [message(json.loads(ln)) for ln in (self.root / OUTBOX).read_text().splitlines()]
        self.assertEqual([m[0] for m in lines], ["vote", "retire"])

    def test_with_a_local_breeder_votes_wait_in_its_inbox(self):
        V.for_habitat({"breeder": "local"}, self.root).judge("a00001", 1, "pad", "ambient")
        self.assertEqual([m[:3] for m in take_inbox(self.root)], [("vote", "a00001", 1)])


class TestOneRuleForEveryPage(unittest.TestCase):
    """Ben on the habitat page and a visitor on the radio give verdicts the same way (7 Dec deepening)."""

    def setUp(self):
        self.main = Path(tempfile.mkdtemp())
        self.root = population(self.main)
        self.v = V.Verdicts(self.root)                          # the breeder's inbox, as on the Pi

    def tearDown(self):
        shutil.rmtree(self.main, ignore_errors=True)

    def test_a_silent_part_takes_no_vote_or_kick_from_anyone_but_takes_notes(self):
        for who in (None, V.Visitor("abc", "r0000000001beef")):
            with self.subTest(visitor=who):
                with self.assertRaises(V.Silent) as e:
                    self.v.judge("a00001", 1, "texture", "ambient", silent="the bed", visitor=who)
                self.assertEqual(e.exception.instead, "the bed")
                self.assertEqual(self.v.judge("a00001", 0, "texture", "ambient", "hiss", silent="the bed",
                                              visitor=who)["vote"], 0)
        with self.assertRaises(V.Silent):
            self.v.kick("a00001", "texture", "ambient", silent="the bed")
        self.assertEqual(take_inbox(self.root), [])                # nothing reached the breeder
        self.assertEqual(N.kicked(self.root), set())

    def test_a_save_votes_only_for_the_parts_heard(self):
        got = self.v.saved({"drone": "a00001", "texture": "a00002"}, "ambient", 2, {"texture": "the bed"})
        self.assertEqual([g["id"] for g in got], ["a00001"])
        self.assertEqual([m[:3] for m in take_inbox(self.root)], [("vote", "a00001", 2)])

    def test_a_visitors_vote_is_by_visitor_and_their_note_is_kept_apart(self):
        d = self.v.judge("a00002", -1, "pad", "ambient", "too bright", visitor=V.Visitor("abc", "r0000000001beef"))
        self.assertEqual([m[:4] for m in take_inbox(self.root)], [("vote", "a00002", -1, "visitor")])
        self.assertEqual(N.read(self.root), [])                    # Ben's notes untouched
        kept = N.read_visitors(self.root)
        self.assertEqual((kept[0]["text"], kept[0]["visitor"], kept[0]["four"]), ("too bright", "abc", "r0000000001beef"))
        self.assertTrue(d["mid"])

    def test_a_vote_is_sent_until_the_breeder_takes_it_then_counted(self):
        mid = self.v.judge("a00002", 1, "pad", "ambient")["mid"]
        self.assertEqual(self.v.status([mid]), {mid: "sent"})
        take_inbox(self.root, [])
        self.assertEqual(self.v.status([mid]), {mid: "counted"})

    def test_through_the_outbox_counted_only_when_the_pis_state_says_so(self):
        v = V.for_habitat({"breeder": "pi"}, self.root)
        mid = v.judge("a00002", 1, "pad", "ambient")["mid"]
        self.assertEqual(v.status([mid]), {mid: "sent"})


class TestTheBridgesOwnVerdicts(unittest.TestCase):
    def test_with_no_verdicts_handed_over_the_bridge_keeps_the_pi_breeding(self):
        from unittest import mock
        from sonic_bin.evo.mailbox import OutboxBox
        from sonic_bin.web import bridge as B
        with tempfile.TemporaryDirectory() as d:
            b = B.WebBridge({"notes_root": d})
            with mock.patch("sonic_bin.config.load", return_value={"nodes": {"breeder": "pi"}}):
                self.assertIsInstance(b.verdicts_now().box, OutboxBox)


class TestVerdictsFromThePage(unittest.TestCase):
    def setUp(self):
        from sonic_bin.web import bridge as B
        self.main = Path(tempfile.mkdtemp())
        self.root = population(self.main)
        self.sent = []
        self.b = B.WebBridge({"port": 0})
        self.b.verdicts = V.Verdicts(self.root, QueueBox(types.SimpleNamespace(put=self.sent.append)), self.main)
        self.b.start()

    def tearDown(self):
        self.b.stop()
        shutil.rmtree(self.main, ignore_errors=True)

    def post(self, body, page=True):
        c = http.client.HTTPConnection("127.0.0.1", self.b.port, timeout=5)
        h = {"Host": f"127.0.0.1:{self.b.port}", **({"X-Sonicbin": "1"} if page else {})}
        c.request("POST", "/verdict", body=json.dumps(body), headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, (json.loads(data) if data else None)

    def test_a_vote_with_its_note_is_one_verdict_and_the_answer_names_the_organism(self):
        status, got = self.post({"id": "a00002", "role": "pad", "world": "ambient", "vote": 1, "text": "lovely"})
        self.assertEqual(status, 200)
        self.assertEqual((got["id"], got["vote"], got["note"]["text"]), ("a00002", 1, "lovely"))
        self.assertEqual([m[:3] for m in self.sent], [("vote", "a00002", 1)])
        self.assertEqual(list(self.b.commands()), [])            # nothing for the group

    def test_a_kick_is_kept_and_the_group_lets_it_go(self):
        status, got = self.post({"id": "a00001", "role": "drone", "world": "ambient", "kick": True})
        self.assertEqual((status, got["kicked"]), (200, True))
        self.assertEqual([m[0] for m in self.sent], ["vote", "retire"])
        self.assertEqual(list(self.b.commands()), [("nodes", "kick", "drone", "a00001")])

    def test_only_the_page_and_only_sound_verdicts(self):
        ok = {"id": "a00001", "role": "pad", "world": "ambient", "vote": -1}
        self.assertEqual(self.post(ok, page=False)[0], 403)
        for bad in ({"role": "bass"}, {"vote": 2}, {"vote": True}, {"id": "../x"}, {"vote": 0, "text": " "},
                    {"text": 3}, {"world": 5}):
            self.assertEqual(self.post({**ok, **bad})[0], 400, bad)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
