"""The sound around each of Ben's reactions (sonic_bin/ears/moments.py)."""
import shutil
import tempfile
import time
import types
import unittest
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from sonic_bin.ears import moments as M
from sonic_bin.ears.tap import RingWriter

SR = 1000                                   # a small rate keeps the test fast


class FakeRing:
    """RingWriter's reading side, filled with a ramp so positions can be checked."""
    def __init__(self, seconds=60):
        self.capacity = SR * seconds
        self.ring = np.zeros((self.capacity, 2), np.float32)
        self.written = 0

    def play(self, seconds):
        n = int(seconds * SR)
        for f in range(self.written, self.written + n):
            self.ring[f % self.capacity] = (f % 1000) / 1000.0
        self.written += n


class TestMoments(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ring = FakeRing()
        self.m = M.Moments(self.ring, SR, playing=lambda: {"drone": "a1", "texture": "t1"},
                           world=lambda: "ambient", folder=self.dir, before_s=2.0, after_s=1.0, keep=3)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def wait_saved(self, n, timeout=5.0):
        t = time.time()
        while self.m.saved < n and time.time() - t < timeout:
            self.ring.play(0.05)
            time.sleep(0.05)

    def test_a_reaction_keeps_the_seconds_around_it_and_who_played(self):
        self.ring.play(5)
        at = self.ring.written
        self.m.mark("note", "t1", "texture", text="out of tune")
        self.wait_saved(1)
        (p,) = M.all_moments(self.dir)
        m = M.load(p)
        self.assertEqual(m["playing"], {"drone": "a1", "texture": "t1"})
        self.assertEqual(m["reactions"][0]["text"], "out of tune")
        self.assertAlmostEqual(m["reaction_at_s"], 2.0, places=2)
        sr, x = wavfile.read(p / "audio.wav")
        self.assertEqual((sr, x.shape), (SR, (3 * SR, 2)))
        first = (at - 2 * SR) % 1000 / 1000.0                 # the ramp's value where the clip starts
        self.assertAlmostEqual(x[0, 0] / 32767.0, first, places=3)
        self.assertEqual(M.find("t1", m["reactions"][0]["t"], self.dir), p)

    def test_quick_reactions_on_one_organism_are_one_moment(self):
        self.ring.play(5)
        for _ in range(5):
            self.m.mark("vote", "t1", "texture", vote=-1)
        self.m.mark("mute", "a1", "drone")
        self.wait_saved(2)
        got = sorted(len(M.load(p)["reactions"]) for p in M.all_moments(self.dir))
        self.assertEqual(got, [1, 5])

    def test_only_the_newest_are_kept_and_stopping_keeps_what_is_open(self):
        self.ring.play(5)
        for i in range(4):
            self.m.mark("note", f"g{i}", "pad", text=str(i))
            self.ring.play(0.2)
        self.m.flush()                                        # sonic-bin stops before after_s
        kept = M.all_moments(self.dir)
        self.assertEqual(len(kept), 3)
        self.assertEqual([M.load(p)["reactions"][0]["id"] for p in kept], ["g1", "g2", "g3"])

    def test_the_real_ring_reads_the_same(self):
        r = RingWriter(SR, 0, seconds=4)
        try:
            for k in range(6):                                # wraps round once
                r.write(np.full((SR, 2), k, np.float32), (k + 1) * SR)
            x = M.read_ring(r, 3 * SR, 6 * SR)
            self.assertEqual(list(x[::SR, 0]), [3, 4, 5])
            self.assertIsNone(M.read_ring(r, 1 * SR, 3 * SR))  # overwritten
        finally:
            r.close()


if __name__ == "__main__":
    unittest.main()


class TestNotesShowMoments(unittest.TestCase):
    def test_each_note_shows_what_was_heard_and_votes_get_their_own_lines(self):
        from sonic_bin.evo import notes as N
        root, folder = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        try:
            sr = 48000                                             # Ears needs a real rate
            ring = types.SimpleNamespace(capacity=4 * sr, written=4 * sr,
                                         ring=(np.sin(np.arange(4 * sr) * 2 * np.pi * 220 / sr)[:, None]
                                               * np.ones((1, 2)) * 0.2).astype(np.float32))
            m = M.Moments(ring, sr, playing=lambda: {"texture": "t1"}, folder=folder, before_s=2.0, after_s=1.0)
            d = N.add(root, "t1", "out of tune", "bad", "texture", "ambient")
            m.mark("note", "t1", "texture", text="out of tune", note_t=d["t"])
            m.mark("vote", "t2", "accents", vote=-1)
            m.mark("vote", "t2", "accents", vote=-1)
            m.flush()
            N.add(root, "t3", "no moment for this one", "good", "pad", "ambient")
            text = N.report(root, moments=folder)
            self.assertIn("heard then (the 2 s before", text)
            self.assertIn("playing: texture t1", text)
            self.assertIn("no moment kept", text)                 # t3: noted without one
            self.assertIn("−1 accents t2 ×2", text)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            shutil.rmtree(folder, ignore_errors=True)


class TestGentleSave(unittest.TestCase):
    """Round 4: the save copies the ring in slices as 16-bit PCM and writes it with the standard library."""

    def test_sliced_copy_matches_across_the_wrap_and_reads_back(self):
        import tempfile
        from types import SimpleNamespace
        from scipy.io import wavfile
        from sonic_bin.ears.moments import read_ring, write_wav
        cap = 48000 * 3
        r = np.random.default_rng(1).uniform(-1.2, 1.2, (cap, 2)).astype(np.float32)
        ring = SimpleNamespace(capacity=cap, ring=r, written=cap * 2 + 1000)
        f0, f1 = ring.written - cap + 10, ring.written - 5
        want = (np.clip(read_ring(ring, f0, f1), -1, 1) * 32767.0).astype(np.int16)
        got = read_ring(ring, f0, f1, pcm16=True, sr=48000)
        np.testing.assert_array_equal(got, want)
        with tempfile.TemporaryDirectory() as d:
            write_wav(f"{d}/a.wav", 48000, got)
            sr, back = wavfile.read(f"{d}/a.wav")
        self.assertEqual(sr, 48000)
        np.testing.assert_array_equal(back, got)
