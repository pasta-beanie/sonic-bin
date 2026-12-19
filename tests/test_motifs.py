"""Ears' motif report (sonic_bin/ears/motifs.py) against the motif test piece's own clips."""
import unittest

import numpy as np

from sonic_bin.ears import motifs
from sonic_bin.pieces import motif_test as piece
from sonic_bin.tools.motif_test import render_clip


def run(clip, stems=True):
    cap, st = render_clip(clip)
    return motifs.claims(motifs.analyse(cap.events, cap.audio, cap.sr, st if stems else None))


class Relation(unittest.TestCase):
    def test_labels(self):
        m1 = ((0, 2, 4, 8), (0, 2, 4, 2), ("chip",))
        self.assertEqual(motifs.relation(m1, m1)[0], "literal")
        self.assertEqual(motifs.relation(((0, 2, 4, 8), (5, 7, 9, 7), ("chip",)), m1), ("transposed", {"by": 5}))
        rel, info = motifs.relation(((0, 2, 4, 8), (0, 2, 4, 9), ("chip",)), m1)
        self.assertEqual((rel, info["from_note"], info["was"], info["now"]), ("changed ending", 3, [-2], [5]))
        self.assertEqual(motifs.relation(((0, 4, 8, 12), (0, 2, 4, 2), ("chip",)), m1)[0], "same notes")
        self.assertEqual(motifs.relation(((0, 2), None, ("noise",)), ((0, 2), None, ("click",)))[0], "same rhythm")


class Stems(unittest.TestCase):
    def test_stems_line_up_with_events(self):
        """Every click starts in its stem at exactly the sample its event says (a 0.1 s
        offset once hid behind the long melody notes)."""
        cap, st = render_clip("A")
        notes, _ = motifs.notes_from_events(cap.events, cap.sr)
        clicks = [n for n in notes if n.layer == "tex"]
        self.assertGreater(len(clicks), 10)
        for n in clicks:
            a = int(round(n.t * cap.sr))
            self.assertGreater(abs(st["tex"][a]).max(), 0.1, n.t)
            self.assertEqual(abs(st["tex"][a - 20:a]).max(), 0.0, n.t)


class Silence(unittest.TestCase):
    def test_a_note_over_silence_is_not_supported(self):
        sr = 8000
        n = motifs.Note(t=0.5, dur=0.3, layer="melody", role="melody", voice="lead", hz=440.0)
        db = motifs.mix_salience(n, np.zeros(sr * 2), sr)
        self.assertEqual(db, -motifs.MARGIN_CAP_DB)
        self.assertEqual(motifs.verdict(None, db), "not supported")

    def test_a_bar_silent_in_the_stems_has_no_presence_level(self):
        sr = 1000
        stems = {"melody": np.r_[np.ones(1000), np.zeros(3000)] * 0.5, "bass": np.zeros(4000)}
        bar_t = {0: 0.0, 1: 1.0, 2: 2.0, 3: 3.0}
        self.assertEqual(motifs._presence(stems, None, sr, ["melody"], bar_t, 2), {"checked": False, "silent": True})


class Clips(unittest.TestCase):
    def check(self, clip, C):
        ex = piece.CLIP_EXPECT[clip]
        self.assertEqual(C["changed"], ex["changed"])
        self.assertEqual(C["varied"], ex["varied"])
        self.assertEqual(C["timbre_only"], ex["timbre_only"])
        self.assertEqual(C["sound_change"].get("texture"), ex["texture_change"])
        if ex["changed"]:
            want = "supported" if ex["audible"] else "not supported"
            self.assertTrue(all(v == want for v in C["changed_audio"]), C["changed_audio"])

    def test_clips_with_stems(self):
        for clip in "ABCDEF":
            with self.subTest(clip=clip):
                self.check(clip, run(clip))

    def test_clips_mix_only(self):
        for clip in "BD":
            with self.subTest(clip=clip):
                self.check(clip, run(clip, stems=False))


if __name__ == "__main__":
    unittest.main()
