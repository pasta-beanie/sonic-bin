"""The ambient style (5 Dec overnight): its chords are coloured open, its voices are the soft ones,
its arc swells over minutes and starts low, and none of it reaches chip."""
import json
import unittest

import numpy as np

from sonic_bin.engine.harmony import QUALITIES, Harmony
from sonic_bin.nodes.group import COLOURS, chord_hz, is_chord_tone
from sonic_bin.styles import REGISTRY, get
from tests.style_regression import render_style

AMBIENT = get("ambient")


class Colours(unittest.TestCase):
    def test_every_engine_chord_has_a_colour_and_the_colour_exists(self):
        for q in QUALITIES:
            self.assertIn(AMBIENT.harmony.colours[q], COLOURS)

    def test_a_major_chord_is_heard_as_maj7(self):
        h = Harmony(np.random.default_rng(1), 60.0, 60.0)
        i = next(k for k, (_, q) in enumerate(h.chords) if q == "major")
        centre = h.chords[i][0]
        seventh = centre * 15 / 8
        self.assertTrue(is_chord_tone(seventh, h, i, AMBIENT.harmony.colours))
        self.assertFalse(is_chord_tone(seventh, h, i))                    # as written: not a chord tone
        def classes(colours):     # the harmony part's notes, as fractions of an octave above the root
            return {round(np.log2(chord_hz(h, i, "harmony", 150.0, d, colours) / centre) % 1.0, 4) for d in range(4)}
        self.assertIn(round(np.log2(15 / 8), 4), classes(AMBIENT.harmony.colours))
        self.assertNotIn(round(np.log2(15 / 8), 4), classes(None))

    def test_chip_and_idm_play_the_chords_as_written(self):
        for name in ("chip", "idm", "ambient_v0"):
            self.assertEqual(dict(REGISTRY[name].harmony.colours), {})
            self.assertEqual(dict(REGISTRY[name].palette.voices), {})


class Overrides(unittest.TestCase):
    def test_one_setting_of_one_voice_keeps_the_rest(self):
        st = AMBIENT.from_block({"voices": {"melody": {"gain": 0.5}}})
        self.assertEqual(st.palette.voices["melody"]["gain"], 0.5)
        self.assertEqual(st.palette.voices["melody"]["voice"], "bell")
        self.assertEqual(st.palette.voices["bass"], AMBIENT.palette.voices["bass"])

    def test_a_misspelt_colour_plays_the_chord_as_written(self):
        h = Harmony(np.random.default_rng(1), 60.0, 60.0)
        bad = {q: "maj9" for q in QUALITIES}
        for d in range(4):
            self.assertEqual(chord_hz(h, 0, "harmony", 150.0, d, bad), chord_hz(h, 0, "harmony", 150.0, d))

    def test_an_incomplete_voice_is_the_organisms_own(self):
        from sonic_bin.styles.base import Palette
        self.assertIsNone(Palette(voices={"melody": {"wave": "saw"}}).voice("melody", "blip"))


class Arc(unittest.TestCase):
    def test_swells_every_two_to_five_minutes_and_starts_low(self):
        for seed in range(1, 9):
            a = np.array([AMBIENT.arc.at(t, seed) for t in range(0, 1200)])
            self.assertLess(a[0], -0.5)
            self.assertTrue(np.all(np.abs(a) <= 1.0))
            peaks = [t for t in range(1, 1199) if a[t] > a[t - 1] and a[t] >= a[t + 1] and a[t] > 0.2]
            gaps = np.diff(peaks)
            self.assertGreater(len(peaks), 2, seed)
            self.assertTrue(np.all((gaps >= 100) & (gaps <= 330)), (seed, gaps))

    def test_the_same_seed_gives_the_same_curve_and_another_seed_another(self):
        self.assertEqual(AMBIENT.arc.at(77.0, 3), AMBIENT.arc.at(77.0, 3))
        self.assertNotEqual(AMBIENT.arc.at(200.0, 3), AMBIENT.arc.at(200.0, 4))


class Plays(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audio, ev = render_style("ambient")
        cls.events = json.loads(ev)

    def test_it_plays_its_own_voices(self):
        kinds = {e[5] for e in self.events if e[1] == "onset"}
        self.assertTrue({"pad", "bell"} & kinds, kinds)
        self.assertNotIn("blip", kinds)

    def test_it_is_quiet_and_clean(self):
        a = self.audio.astype(np.float64)
        self.assertLess(np.abs(a).max(), 1.0)
        self.assertLess(np.abs(a.mean(axis=0)).max(), 1e-3)


if __name__ == "__main__":
    unittest.main()
