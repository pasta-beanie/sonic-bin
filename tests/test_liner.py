"""Liner notes (evo/liner.py): one plain line for a four, from the four organisms' genes alone."""
import copy
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.config import ROOT
from sonic_bin.evo import genome as G
from sonic_bin.evo import liner, radio

FOUNDERS = ROOT / "evo" / "founders"


def founder(name):
    return G.validate(G.load(FOUNDERS / f"{name}.toml"))[0]


class TestLiner(unittest.TestCase):
    def setUp(self):
        self.four = {"drone": founder("nebula"), "pad": founder("lumen"), "texture": founder("moss"),
                     "accents": founder("frost")}

    def test_one_plain_short_sentence(self):
        text = liner.line(self.four)
        self.assertTrue(text[0].isupper() and text.endswith("."))
        self.assertLessEqual(len(text), liner.MAX)
        self.assertNotIn("\n", text)
        self.assertNotIn("—", text)
        for word in ("drone", "pad", "clouds"):
            self.assertIn(word, text)
        for hype in ("beautiful", "stunning", "amazing", "epic", "lush", "!"):
            self.assertNotIn(hype, text.lower())

    def test_each_organism_speaks_only_for_its_part(self):
        a = liner.line(self.four)
        other = copy.deepcopy(self.four)
        other["drone"]["accents"]["timbre"] = "pluck"          # the drone organism's accents genes play nothing here
        other["drone"]["pad"]["wave"] = "sine"
        other["accents"]["tuning"]["mode"] = "phrygian"
        self.assertEqual(liner.line(other), a)
        other["accents"]["accents"].update(timbre="pluck", per_min=6.0)
        self.assertIn("frequent plucked notes", liner.line(other))

    def test_genes_become_words(self):
        g = copy.deepcopy(self.four)
        g["drone"]["tuning"].update(root_hz=40.0, mode="dorian")
        g["drone"]["drone"].update(octave=0, warmth=0.8, drift_cents=2.0)
        g["texture"]["texture"].update(reverse=True, shimmer=0.9, grain_ms=120.0, field="ice_cold_wind", field_level=0.3)
        g["accents"]["accents"].update(timbre="bell", per_min=0.5, level=0.2)
        text = liner.line(g)
        self.assertIn("A deep, warm drone in dorian", text)
        self.assertIn("reversed shimmering clouds over a field recording", text)
        self.assertIn("now and then a bell", text)
        self.assertNotIn("ice", text)                          # the recording's file name is not published

    def test_a_silent_part_is_left_out_and_odd_genomes_never_raise(self):
        self.assertNotIn("pad", liner.line(self.four, {"pad": "the world's wash"}))
        g = copy.deepcopy(self.four)
        g["accents"]["accents"]["per_min"] = 0.0
        self.assertNotIn("bell", liner.line(g))
        self.assertEqual(liner.line({}), "")
        self.assertEqual(liner.line({"drone": None, "pad": {}}), "")
        self.assertIsInstance(liner.line({"drone": {"tuning": "x", "drone": {"warmth": "warm"}}, "pad": {"pad": 3}}), str)

    def test_it_reads_genes_only(self):
        src = Path(liner.__file__).read_text()
        for word in ("ears", "audition", "numpy", "render", "subprocess", "open("):
            self.assertNotIn(f"import {word}", src)
            self.assertNotIn(f"{word}.", src.replace("liner.py", ""))

    def test_every_founder_combination_gives_a_line(self):
        gs = []
        for p in sorted(FOUNDERS.glob("*.toml")):
            try:
                g = G.validate(G.load(p))[0]
            except G.GenomeError:
                continue
            if g.get("kind") == G.KIND:
                gs.append(g)
        self.assertGreater(len(gs), 8)
        for i in range(len(gs)):
            four = {r: gs[(i + k * 3) % len(gs)] for k, r in enumerate(liner.ROLES)}
            text = liner.line(four)
            self.assertTrue(20 < len(text) <= liner.MAX, text)


class TestRadioCarriesIt(unittest.TestCase):
    def test_the_fours_entry_gets_its_liner_and_a_failure_is_an_empty_line(self):
        gm = {"nebula": founder("nebula"), "lumen": founder("lumen"), "moss": founder("moss"), "frost": founder("frost")}
        pop = mock.Mock(genome=lambda gid: gm[gid])
        four = {"drone": "nebula", "pad": "lumen", "texture": "moss", "accents": "frost"}
        parts = {r: {"id": four[r], "gen": 0, "silent": "the world's wash" if r == "pad" else None} for r in four}
        text = radio.liner_for(pop, four, parts)
        self.assertIn("drone", text)
        self.assertNotIn("pad", text)
        broken = mock.Mock(genome=mock.Mock(side_effect=OSError("gone")))
        self.assertEqual(radio.liner_for(broken, four, parts), "")


if __name__ == "__main__":
    unittest.main()
