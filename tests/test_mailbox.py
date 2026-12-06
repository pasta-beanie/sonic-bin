"""The breeder's mailbox (sonic_bin/evo/mailbox.py): every box delivers the same messages, once."""
import json
import queue
import tempfile
import unittest
from pathlib import Path

from sonic_bin.evo import mailbox as M


class TestMailbox(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_a_line_reads_back_as_its_message(self):
        for m in (M.vote("a00001", -1, "claude", "why"), M.live("a00001", {"score": 0.5}),
                  M.unhealthy("a00001", "clipped"), M.bookmark("a00001"), M.playing("a00001")):
            self.assertEqual(M.message(json.loads(M.line(m))), m)

    def test_the_inbox_box_drops_whole_files_never_appends(self):
        box = M.InboxBox(self.tmp)
        box.vote("e00001", 2, "user", "saved in a combination")
        self.assertFalse((self.tmp / M.INBOX).exists())            # 6 Dec: a raw append could be lost
        self.assertEqual(len(list(self.tmp.glob("inbox-*.jsonl"))), 1)
        self.assertEqual(M.take_inbox(self.tmp), [M.vote("e00001", 2, "user", "saved in a combination")])

    def test_the_outbox_box_tells_of_votes_only(self):
        told = []
        box = M.OutboxBox(self.tmp, on_vote=told.append)
        mid = box.vote("a00001", 1)
        box.send(M.playing("a00001"))
        self.assertEqual(told, [mid])
        lines = (self.tmp / M.OUTBOX).read_text().splitlines()
        self.assertEqual([M.message(json.loads(ln)) for ln in lines], [M.vote("a00001", 1), M.playing("a00001")])

    def test_the_queue_box_puts_the_tuple(self):
        q = queue.Queue()
        M.QueueBox(q).vote("a00001", -1, "user", "x")
        self.assertEqual(q.get_nowait(), ("vote", "a00001", -1, "user", "x"))

    def test_a_line_sent_twice_counts_once(self):
        ln = M.line(M.vote("a00001", 1), mid="fixed")
        M.InboxBox(self.tmp).send_lines([ln])
        M.InboxBox(self.tmp).send_lines([ln])
        counted = []
        self.assertEqual(len(M.take_inbox(self.tmp, counted)), 1)


if __name__ == "__main__":
    unittest.main()
