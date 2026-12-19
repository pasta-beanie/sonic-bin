"""The blind-vote page (sonic_bin/dreaming/vote_page): votes save into the set, the key stays hidden until all are in."""
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from sonic_bin.dreaming import vote_page as V


def a_set(root: Path) -> Path:
    clips = [{"clip": f"{i:02d}", "file": f"{i:02d}.wav", "seconds": 4.0, "what": f"secret {i}", "text": "words",
              "ears": "heard", "region": "somewhere"} for i in (1, 2)]
    (root / "key.json").write_text(json.dumps({"clips": clips}))
    (root / "01.wav").write_bytes(b"RIFF0123")
    (root / "VOTES.md").write_text("| clip | length | +/− | comment |\n|---|---|---|---|\n"
                                   "| 01 | 4 s |  |  |\n| 02 | 4 s | + | typed by hand |\n")
    return root


class Votes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.f = a_set(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_hand_typed_votes_count_and_the_page_learns_nothing_about_a_clip(self):
        cs = V.clips(self.f)
        self.assertEqual(cs[1]["vote"], "+")
        self.assertEqual(cs[1]["comment"], "typed by hand")
        self.assertNotIn("secret", json.dumps(cs))

    def test_a_vote_saves_to_both_files_and_keeps_the_sheet_a_table(self):
        V.save_vote(self.f, "01", "-")
        V.save_vote(self.f, "01", comment="too | long\nline")
        self.assertEqual(json.loads((self.f / "votes.json").read_text())["01"], {"vote": "−", "comment": "too / long line"})
        sheet = (self.f / "VOTES.md").read_text()
        self.assertIn("| 01 | 4 s | − | too / long line |", sheet)
        self.assertIn("| 02 | 4 s | + | typed by hand |", sheet)         # the earlier hand-typed vote survives
        V.save_vote(self.f, "01", "")                                     # pressing again takes the vote back
        self.assertEqual(V.clips(self.f)[0]["vote"], "")
        with self.assertRaises(ValueError):
            V.save_vote(self.f, "99", "+")
        with self.assertRaises(ValueError):
            V.save_vote(self.f, "01", "maybe")

    def test_a_hand_edit_to_the_sheet_survives_a_later_page_save(self):
        V.save_vote(self.f, "01", "-")                                    # the page makes votes.json
        sheet = self.f / "VOTES.md"
        sheet.write_text(sheet.read_text().replace("| 02 | 4 s | + | typed by hand |", "| 02 | 4 s | − | typed later |"))
        later = time.time() + 60
        os.utime(sheet, (later, later))                                   # the hand edit is the newer file
        V.save_vote(self.f, "01", comment="kept")
        self.assertEqual(V.load_votes(self.f)["02"], {"vote": "−", "comment": "typed later"})
        self.assertIn("| 02 | 4 s | − | typed later |", sheet.read_text())

    def test_a_row_blanked_by_hand_clears_the_saved_vote_but_a_missing_row_does_not(self):
        V.save_vote(self.f, "01", "+", "nice")                            # votes.json and the sheet both say +
        sheet = self.f / "VOTES.md"
        sheet.write_text(sheet.read_text().replace("| 01 | 4 s | + | nice |", "| 01 | 4 s |  |  |"))
        later = time.time() + 60
        os.utime(sheet, (later, later))                                   # the blanked sheet is the newer file
        self.assertEqual(V.clips(self.f)[0]["vote"], "")
        self.assertEqual(V.clips(self.f)[0]["comment"], "")
        self.assertEqual(V.load_votes(self.f)["02"], {"vote": "+", "comment": "typed by hand"})
        V.save_vote(self.f, "01", "-")                                    # a later page save still works
        self.assertEqual(V.clips(self.f)[0]["vote"], "−")
        V.save_vote(self.f, "01", "+")
        sheet.write_text("| clip | length | +/− | comment |\n|---|---|---|---|\n| 02 | 4 s | + | typed by hand |\n")
        os.utime(sheet, (later + 60, later + 60))                         # a clip missing from the sheet keeps its vote
        self.assertEqual(V.clips(self.f)[0]["vote"], "+")

    def test_the_key_stays_shut_until_every_clip_has_a_vote(self):
        with self.assertRaises(PermissionError):
            V.reveal(self.f)
        V.save_vote(self.f, "01", "+")
        got = V.reveal(self.f)
        self.assertEqual([g["what"] for g in got], ["secret 1", "secret 2"])

    def test_the_server_serves_only_the_sets_own_clips(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), V.handler(self.f))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            self.assertEqual(urllib.request.urlopen(base + "/audio/01.wav").read(), b"RIFF0123")
            for bad in ("/audio/../key.json", "/key.json", "/reveal"):
                with self.subTest(path=bad), self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(base + bad)
            req = urllib.request.Request(base + "/vote", data=json.dumps({"clip": "01", "vote": "+"}).encode(),
                                         headers={"Content-Type": "application/json"})
            self.assertEqual(json.loads(urllib.request.urlopen(req).read())["vote"], "+")
            self.assertEqual(len(json.loads(urllib.request.urlopen(base + "/reveal").read())), 2)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
