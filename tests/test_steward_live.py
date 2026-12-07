"""The steward in the live set (nodes/steward_live.py): a check a bar of audio from Ears' live ring,
off / shadow / act from config.toml [steward], a stopped set never judged, a failure never stops the
music, and (acting) the diary gets its lines."""
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.nodes import diary as D
from sonic_bin.nodes import steward as S
from sonic_bin.nodes import steward_live as L
from tests.test_steward import HEALTHY, FakeGroup, Script

SR = 1000
BAD = {**HEALTHY, "lowmid_db": 0.0}
GOOD = {**HEALTHY, "lowmid_db": -3.0}


class Ring:
    """Ears' live ring, small: `written` frames so far."""

    def __init__(self, seconds=30):
        self.capacity = SR * seconds
        self.ring = np.zeros((self.capacity, 2), np.float32)
        self.written = 0

    def write(self, n, value=0.0):
        for i in range(n):
            self.ring[(self.written + i) % self.capacity] = value
        self.written += n


def candidates():
    return {f"new{i}": {r: {"level": 0.1 * i, "octave": 0, "fifth": 0.1} for r in L.ROLES} for i in range(1, 4)}


class TestLiveSteward(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.g = FakeGroup()
        self.console = types.SimpleNamespace(group=lambda: self.g)
        self.ring = Ring()
        self.sounding = True

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def live(self, mode="act", diary=None):
        st = L.LiveSteward(self.console, self.ring, SR, candidates, mode=mode, diary=diary,
                           sounding=lambda: self.sounding)
        return st

    def play(self, st, rows, polls_per_bar=3):
        """Each row: one bar of audio, the steward polled a few times in it (one check a bar)."""
        with mock.patch.object(S, "measures", Script(rows)):
            for _ in range(len(rows)):
                for _ in range(polls_per_bar):
                    self.ring.write(int(L.BAR_S * SR) // polls_per_bar + 1)
                    st.poll()
                for s in self.g.seats.values():
                    s.age += 1
                if st.steward is not None:
                    st.steward.rng = mock.Mock(random=lambda: 1.0)          # no exploration

    def test_one_check_a_bar_and_an_audition_kept_with_its_diary_lines(self):
        diary = D.Diary(self.tmp / "diary.txt")
        st = self.live(diary=diary)
        self.play(st, [BAD] * 22 + [GOOD] * 8)
        whats = [d["what"] for d in st.steward.log if d["what"] != "hold"]
        self.assertEqual(whats, ["audition", "keep"])
        self.assertEqual(len(self.g.swaps), 1)
        self.assertLessEqual(len(st.steward.history), 30)                    # never more than one check a bar
        lines = (self.tmp / "diary.txt").read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("the mix got muddy, so I'm trying another texture", lines[0])
        self.assertIn("kept new1 in the texture", lines[1])

    def test_shadow_acts_on_nothing_and_writes_no_diary(self):
        st = L.for_session({"mode": "shadow"}, self.console, self.ring, SR,
                           types.SimpleNamespace(pop=types.SimpleNamespace(living=lambda: list(candidates())),
                                                 genome=lambda gid: candidates().get(gid)),
                           diary_path=self.tmp / "diary.txt")
        self.assertIsNone(st.diary)
        self.play(st, [BAD] * 40)
        self.assertTrue(any(d["what"] == "audition" for d in st.steward.log))
        self.assertEqual(self.g.swaps, [])
        self.assertFalse((self.tmp / "diary.txt").exists())

    def test_off_and_missing_parts_mean_no_steward(self):
        ev = types.SimpleNamespace(pop=None, genome=None)
        self.assertEqual(defaults()["steward"]["mode"], "off")               # nothing changes unless asked
        self.assertIsNone(L.for_session({"mode": "off"}, self.console, self.ring, SR, ev))
        self.assertIsNone(L.for_session({}, self.console, self.ring, SR, ev))
        self.assertIsNone(L.for_session({"mode": "loud"}, self.console, self.ring, SR, ev))
        with self.assertLogs("sonic-bin", level="WARNING"):
            self.assertIsNone(L.for_session({"mode": "act"}, self.console, None, SR, ev))
        with self.assertLogs("sonic-bin", level="WARNING"):
            self.assertIsNone(L.for_session({"mode": "act"}, self.console, self.ring, SR, None))

    def test_a_stopped_set_is_never_judged(self):
        st = self.live()
        self.sounding = False
        self.play(st, [BAD] * 40)
        self.assertEqual(self.g.swaps, [])
        self.assertEqual(st.steward.history, [])
        self.sounding = True                                                 # playing again: it settles first
        self.play(st, [BAD] * 4)
        self.assertEqual(self.g.swaps, [])

    def test_no_group_no_check_and_a_new_group_gets_a_new_steward(self):
        st = self.live()
        self.console.group = lambda: None
        self.play(st, [BAD] * 5)
        self.assertIsNone(st.steward)
        self.console.group = lambda: self.g
        self.play(st, [HEALTHY] * 3)
        first = st.steward
        self.g = FakeGroup()
        self.play(st, [HEALTHY] * 3)
        self.assertIsNot(st.steward, first)

    def test_a_failure_never_stops_the_music_and_three_stop_the_steward(self):
        st = self.live()
        self.play(st, [HEALTHY] * 2)
        with mock.patch.object(S.Steward, "check", side_effect=RuntimeError("boom")):
            with self.assertLogs("sonic-bin", level="ERROR"):
                self.play(st, [HEALTHY] * 12)                                # poll() never raises
        self.assertTrue(st.off)

    def test_window_reads_across_the_rings_wrap(self):
        ring = Ring(seconds=10)
        ring.write(8 * SR, 0.1)
        ring.write(4 * SR, 0.5)                                              # wraps
        x = L.window(ring, ring.written, 6 * SR, SR)
        self.assertEqual(x.shape, (6 * SR, 2))
        self.assertAlmostEqual(float(x[0, 0]), 0.1, places=6)
        self.assertAlmostEqual(float(x[-1, 0]), 0.5, places=6)
        self.assertIsNone(L.window(ring, ring.written, 11 * SR, SR))         # more than the ring holds
        self.assertIsNone(L.window(Ring(), 0, SR, SR))                       # nothing written yet


if __name__ == "__main__":
    unittest.main()
