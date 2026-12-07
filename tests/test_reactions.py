"""Ben's reactions (nodes/reactions.py, 7 Dec): one module, one silence rule, every moment marked.
Everything behind it is a fake: no group, no audio, no page."""
import unittest
from types import SimpleNamespace

from sonic_bin.nodes.reactions import Reactions, Refused


class FakeVerdicts:
    def __init__(self):
        self.got = []

    def kick(self, gid, role="", world=""):
        self.got.append(("kick", gid, role))
        return {"id": gid, "kicked": True, "vote": 0, "note": None}

    def judge(self, gid, vote, role="", world="", text="", heard=""):
        self.got.append(("judge", gid, vote, heard))
        return {"id": gid, "kicked": False, "vote": vote, "note": {"t": 1.0, "text": text} if text else None}

    def saved(self, four, world, w):
        self.got.append(("saved", dict(four), w))


def console(silent_role=None):
    kicked = []
    return SimpleNamespace(
        silent=lambda role, gid: "the world's wash" if role == silent_role else None,
        kick=lambda role, gid: kicked.append((role, gid)) or True,
        playing=lambda: {"drone": "a1", "pad": "a2", "texture": "a3", "accents": "a4"},
        save=lambda: ("combo.toml", {"drone": "a1", "pad": "a2", "texture": "a3", "accents": "a4"}, "ambient"),
        kicked=kicked)


class TestReactions(unittest.TestCase):
    def setUp(self):
        self.marks = []
        self.v = FakeVerdicts()
        self.moments = SimpleNamespace(mark=lambda kind, gid, role, **x: self.marks.append((kind, gid, role)))

    def test_a_kick_from_the_page_reaches_the_group_through_later(self):
        con, sent = console(), []
        rx = Reactions(con, self.v, moments=self.moments, later=sent.append)
        rx.verdict("a3", "texture", "ambient", kick=True)
        self.assertEqual(sent, [("nodes", "kick", "texture", "a3")])
        self.assertEqual(con.kicked, [])                            # not on the page's thread
        rx.kick("texture", "a3")                                    # the main thread, from the command
        self.assertEqual(con.kicked, [("texture", "a3")])
        self.assertEqual(self.marks, [("kick", "a3", "texture")])

    def test_without_later_a_kick_lands_now(self):
        con = console()
        Reactions(con, self.v).verdict("a1", "drone", kick=True)
        self.assertEqual(con.kicked, [("drone", "a1")])

    def test_a_silent_part_takes_notes_but_no_votes_kicks_or_save_votes(self):
        con = console(silent_role="pad")
        rx = Reactions(con, self.v, combo_votes=2, moments=self.moments)
        for kw in ({"vote": 1}, {"kick": True}):
            with self.assertRaises(Refused):
                rx.verdict("a2", "pad", **kw)
        d = rx.verdict("a2", "pad", text="lovely wash")
        self.assertIsNotNone(d["note"])
        self.assertEqual(self.v.got[-1], ("judge", "a2", 0, "the world's wash"))
        rx.save()
        self.assertEqual(self.v.got[-1], ("saved", {"drone": "a1", "texture": "a3", "accents": "a4"}, 2))
        self.assertEqual([m[0] for m in self.marks], ["refused", "refused", "note", "save"])

    def test_true_is_not_a_vote(self):
        with self.assertRaises(ValueError):
            Reactions(console(), self.v).verdict("a1", "drone", vote=True)

    def test_mute_marks_and_tells_the_evolution(self):
        told, pushed = [], []
        rx = Reactions(console(), mute=lambda n, on: pushed.append((n, on)), moments=self.moments,
                       evolution=SimpleNamespace(muted=lambda role, on: told.append((role, on))))
        rx.mute("accents", True)
        self.assertEqual(rx.muted, {"accents"})
        self.assertTrue(pushed and all(on for _, on in pushed))
        self.assertEqual(told, [("accents", True)])
        self.assertEqual(self.marks, [("mute", "a4", "accents")])


if __name__ == "__main__":
    unittest.main()
