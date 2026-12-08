"""The Mac's sync with the Pi nursery (docs/plan-pi-nursery.md, block 5). The "Pi" is the Pi link's
stand-in (tools/pi_link.PiLink.local_pi): a local folder reached through an ssh that runs the command
here, so rsync and the shell commands are the real ones; a flag file makes it fail the way an
unreachable Pi does, or lose its answer after running."""
import io
import json
import time
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from sonic_bin.evo.review import inbox_line, take_inbox
from sonic_bin.tools import pi_link
from sonic_bin.tools import pi_sync as PS


class TestPiSync(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.mac = self.tmp / "mac" / "chip"
        self.link = pi_link.PiLink.local_pi(self.tmp / "pihome", self.mac, root="evo/styles/chip")
        self.down, self.lost = self.tmp / "pihome" / ".unreachable", self.tmp / "pihome" / ".answer-lost"
        self.repo = Path(self.link.repo)
        self.pi = Path(self.link.pop)
        for d in ("genomes", "archive", "bookmarks", "founders", "fossils", "snapshots/overnight-x", "reviews"):
            (self.pi / d).mkdir(parents=True)
        (self.repo / "logs").mkdir()
        (self.repo / "logs" / "overnight.log").write_text("13:40 born c00093\n13:41 born c00094: living\n")
        self.mac.mkdir(parents=True)
        self.patches = [mock.patch.object(pi_link, "link", lambda: self.link)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pi_population(self, births, living=("c00001", "c00002")):
        for g in living:
            (self.pi / "genomes" / f"{g}.toml").write_text(f'id = "{g}"\n')
        (self.pi / "archive" / "c00000.toml").write_text('id = "c00000"\n')
        (self.pi / "snapshots" / "overnight-x" / "state.json").write_text("{}")
        (self.pi / "founders" / "chip.toml").write_text("founder\n")
        (self.pi / "fossils" / "2026-12.jsonl").write_text('{"id": "c00000", "parents": []}\n')
        (self.pi / "inbox.jsonl").write_text("")
        (self.pi / "state.json").write_text(json.dumps({"births": births, "living": list(living)}))
        (self.pi / "lineage.json").write_text(json.dumps({g: {} for g in living}))
        (self.pi / "taste.md").write_text("taste\n")

    def outbox(self, *msgs):
        with open(self.mac / PS.OUTBOX, "a") as f:
            for m in msgs:
                f.write(inbox_line(m) + "\n")

    def files(self, folder):
        return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())

    # --- push --------------------------------------------------------------------------------
    def test_push_sends_once(self):
        sent = [("vote", "c00001", 1, "user", "keeps a beat"), ("live", "c00002", {"score": 0.6}), ("playing", "c00002")]
        self.outbox(*sent)
        self.assertEqual(PS.push(), "sent 3 message(s) to the Pi.")
        self.assertEqual(self.files(self.mac), [])                          # outbox and sending gone
        self.assertEqual(PS.push(), "nothing to send.")                     # a second push sends nothing
        self.assertEqual(len(list(self.pi.glob("inbox-*.jsonl"))), 1)
        self.assertEqual(list(self.pi.glob(".inbox-*")), [])                # no half-written file left
        self.assertEqual(take_inbox(self.pi), sent)                         # the breeder gets them, once
        self.assertEqual(take_inbox(self.pi), [])

    def test_push_survives_an_unreachable_pi(self):
        self.outbox(("vote", "c00001", -1, "user", "too busy"), ("bookmark", "c00002"))
        self.down.touch()
        with self.assertRaises(PS.Failed) as e:
            PS.push()
        self.assertIn("No route to host", str(e.exception))
        self.assertIn("2 message(s) kept", str(e.exception))
        self.assertEqual(len((self.mac / PS.SENDING).read_text().splitlines()), 2)
        self.assertEqual(list(self.pi.glob("inbox-*")), [])
        self.outbox(("vote", "c00002", 1, "user", "lovely"))                # sonic-bin carries on meanwhile
        self.down.unlink()
        self.assertEqual(PS.push(), "sent 3 message(s) to the Pi.")
        self.assertEqual([m[:2] for m in take_inbox(self.pi)],
                         [("vote", "c00001"), ("bookmark", "c00002"), ("vote", "c00002")])

    def test_a_vote_resent_after_a_lost_answer_counts_once(self):
        self.outbox(("vote", "c00001", 1, "user", ""), ("vote", "c00002", 1, "user", ""))
        self.lost.touch()                                                   # it arrived, but the Mac didn't hear so
        with self.assertRaises(PS.Failed):
            PS.push()
        self.assertTrue((self.mac / PS.SENDING).exists())
        counted = []                                                        # the breeder's, in state.json
        self.assertEqual(len(take_inbox(self.pi, counted)), 2)              # the breeder takes them at once ...
        self.lost.unlink()
        self.assertEqual(PS.push(), "sent 2 message(s) to the Pi.")         # ... so the resend is a new file
        self.assertEqual(take_inbox(self.pi, counted), [])                  # and counts for nothing

    # --- pull --------------------------------------------------------------------------------
    def test_pull_copies_the_population_and_nothing_else(self):
        self.pi_population(births=100)
        (self.mac / PS.OUTBOX).write_text("a line still to send\n")         # the Mac's own: untouched
        (self.mac / "state.json").write_text(json.dumps({"births": 92, "living": []}))
        self.assertEqual(PS.pull(), "pulled from the Pi: 8 births since the last pull, 2 living.")
        self.assertEqual(self.files(self.mac),
                         ["fossils/2026-12.jsonl", "founders/chip.toml", "genomes/c00001.toml", "genomes/c00002.toml",
                          "lineage.json", "outbox.jsonl", "state.json", "taste.md"])   # no partial or hidden files
        self.assertEqual((self.mac / "state.json").read_text(), (self.pi / "state.json").read_text())
        PS.pull(everything=True)
        self.assertIn("archive/c00000.toml", self.files(self.mac))
        self.assertNotIn("snapshots", " ".join(self.files(self.mac)))

    def test_pull_from_an_unreachable_pi_changes_nothing(self):
        self.pi_population(births=100)
        (self.mac / "state.json").write_text('{"births": 92}')
        self.down.touch()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = PS.main(["pull"])
        self.assertEqual(rc, 1)
        self.assertEqual(len(out.getvalue().strip().splitlines()), 1)       # one line
        self.assertIn("pull failed", out.getvalue())
        self.assertEqual(self.files(self.mac), ["state.json"])
        self.assertEqual((self.mac / "state.json").read_text(), '{"births": 92}')

    def test_a_pull_that_brings_no_state_fails_in_words_and_the_syncing_goes_on(self):
        (self.pi / "state.json").unlink(missing_ok=True)                    # a population not seeded yet
        with self.assertRaises(PS.Failed):
            PS.pull()
        s = PS.Syncer(every_s=0.05)
        rounds = []
        with mock.patch.object(s, "once", lambda: rounds.append(1) or 1 / 0), self.assertLogs("sonic-bin", "ERROR"):
            s._thread.start()
            time.sleep(0.4)
            s._stop.set()
            s._soon.set()
            s._thread.join(2)
        self.assertGreater(len(rounds), 1)                                  # a round that fails is not the last

    # --- the four on the Mac (the Nursery page rings them) ----------------------------------
    def test_the_four_reach_the_pi_at_each_change_and_the_end_says_so(self):
        told = []
        real = PS.tell_playing
        with mock.patch.object(PS, "tell_playing", lambda four, open_=True: (told.append(dict(four)), real(four, open_))), \
                mock.patch.object(PS.Syncer, "_run", lambda self: None), mock.patch.object(PS.Syncer, "_push", lambda self: None):
            s = PS.Syncer()
            s.start()
            four = {"bass": "c00001", "harmony": "c00002", "melody": "g00845", "texture": "c00003"}
            for _ in range(50):
                s.playing(dict(four))                                     # called on every poll: sent once
            deadline = time.time() + 5
            while not (self.pi / PS.MAC_PLAYING).exists() and time.time() < deadline:
                time.sleep(0.02)
            self.assertEqual(told, [four])
            d = json.loads((self.pi / PS.MAC_PLAYING).read_text())
            self.assertEqual((d["open"], d["four"]), (True, four))
            s.finish(timeout=5)
        d = json.loads((self.pi / PS.MAC_PLAYING).read_text())
        self.assertEqual((d["open"], d["four"]), (False, {}))
        self.assertEqual(list(self.pi.glob(".mac-playing-*")), [])          # never half a file
        self.assertNotIn(PS.MAC_PLAYING, PS.COPY_ALL)                          # it never comes back to the Mac

    def test_the_stewards_diary_reaches_the_pi_when_it_changes(self):
        diary = self.tmp / "diary.txt"
        now = time.strftime("%Y-%m-%d %H:%M")
        diary.write_text(f"{now} the mix went still, so I'm trying another texture (a2 in for a1).\n")
        with mock.patch.object(PS.Syncer, "_push", lambda self: None), \
                mock.patch.object(PS, "pull", lambda: "pulled"):
            s = PS.Syncer()
            s.diary_path = diary
            s.once()
            d = json.loads((self.pi / PS.STEWARD_DIARY).read_text())
            self.assertEqual([l["text"] for l in d["lines"]],
                             ["the mix went still, so I'm trying another texture (a2 in for a1)."])
            told = []
            with mock.patch.object(PS, "tell_diary", lambda path=None: told.append(1) or {"lines": []}):
                s.once()                                                   # nothing new: nothing sent
            self.assertEqual(told, [])
        self.assertEqual(list(self.pi.glob(".steward-diary*")), [])          # never half a file
        self.assertNotIn(PS.STEWARD_DIARY, PS.COPY_ALL)                       # it never comes back to the Mac

    def test_no_diary_sends_nothing_and_an_unreachable_pi_is_shrugged_off(self):
        with mock.patch.object(PS.Syncer, "_push", lambda self: None), \
                mock.patch.object(PS, "pull", lambda: "pulled"):
            s = PS.Syncer()
            s.diary_path = self.tmp / "none.txt"
            s.once()
            self.assertFalse((self.pi / PS.STEWARD_DIARY).exists())
            diary = self.tmp / "diary.txt"
            diary.write_text(time.strftime("%Y-%m-%d %H:%M") + " kept a2 in the pad: it helped.\n")
            s.diary_path = diary
            self.down.touch()
            s.once()                                                       # logs a warning, no raise
        self.assertFalse((self.pi / PS.STEWARD_DIARY).exists())

    def test_an_unreachable_pi_never_stops_the_set(self):
        self.down.touch()
        with self.assertRaises(PS.Failed):
            PS.tell_playing({"bass": "c00001"})
        with mock.patch.object(PS.Syncer, "_run", lambda self: None), mock.patch.object(PS.Syncer, "_push", lambda self: None):
            s = PS.Syncer()
            s.start()
            s.playing({"bass": "c00001"})
            time.sleep(0.3)
            s.finish(timeout=2)                                              # never told: nothing to close
        self.assertFalse((self.pi / PS.MAC_PLAYING).exists())

    # --- status ------------------------------------------------------------------------------
    def test_status_says_births_since_the_last_pull_and_the_last_log_line(self):
        self.pi_population(births=100)
        (self.mac / "state.json").write_text('{"births": 95}')
        got = PS.status()
        self.assertIn("100 births on the Pi, 5 since the last pull.", got)
        self.assertIn("last log line: 13:41 born c00094: living", got)
        self.down.touch()
        with self.assertRaises(PS.Failed):
            PS.status()


if __name__ == "__main__":
    unittest.main()
