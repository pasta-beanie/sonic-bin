"""Ben's reactions (nodes/reactions.py, 7 Dec): one module, every moment marked. The silence rule is
the Verdicts' (evo/verdicts.py), so the verdicts here are real, on a throwaway population; the group,
the audio and the page are fakes."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from sonic_bin.evo import notes as N
from sonic_bin.evo.mailbox import QueueBox
from sonic_bin.evo.verdicts import Verdicts
from sonic_bin.nodes.reactions import Reactions, Refused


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
        self.marks, self.sent = [], []
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "pop"
        self.root.mkdir()
        (self.root / "state.json").write_text(json.dumps({"living": ["a1", "a2", "a3", "a4"]}))
        self.v = Verdicts(self.root, QueueBox(SimpleNamespace(put=self.sent.append)), main_root=self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, True)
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
        self.assertEqual(self.sent, [])                             # nothing reached the breeder
        self.assertEqual(N.kicked(self.root), set())
        d = rx.verdict("a2", "pad", text="lovely wash")
        self.assertIsNotNone(d["note"])
        self.assertEqual(N.read(self.root)[-1]["heard"], "the world's wash")
        rx.save()
        self.assertEqual([(m[1], m[2]) for m in self.sent], [("a1", 2), ("a3", 2), ("a4", 2)])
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
