"""The sample loader (6 Dec): recordings found in both folders, by short names a genome can hold."""
import unittest
from pathlib import Path

from sonic_bin.dsp import field



class ShortNames(unittest.TestCase):
    def test_old_names_stay(self):
        # genomes already carry these: they must keep finding their recordings
        self.assertEqual(field.short(Path("Ambience, Forest, River, Light Rain, AB 06.mp3")), "forest")
        self.assertEqual(field.short(Path("Ambience, Office, Modern, Quiet, Keyboards Typing 04.mp3")), "office")
        self.assertEqual(field.short(Path("Ambience, Suburban, Suburban, Open Field, USA 01.mp3")), "suburban")

    def test_epidemic_sound_names(self):
        cases = {
            "ES_Ice, Misc, Designed, Ice Cold Wind, Sci-Fi - Epidemic Sound.mp3": "ice_cold_wind",
            "ES_Water, Wave, Ocean, Wave Swells - Epidemic Sound.mp3": "wave_swells",
            "ES_Water, Wave, Waves Crashing On Rocks - Epidemic Sound (1).mp3": "waves_crashing_on_rocks",
            "ES_Ambience, Room Tone, Corridor Room Tone (Multimono) - Epidemic Sound.mp3": "corridor_room_tone",
            "Windows 95 Startup Sound Extended with PaulStretch [FsJdplLB1Bs].mp3": "windows_95_startup_sound",
            "ice_cold_wind.mp3": "ice_cold_wind",          # the Pi's copies are named by their short names
            "ES_Communications, Misc, Alien Transmission From Space - Epidemic Sound.mp3": "alien_transmission_from_space",
        }
        for f, want in cases.items():
            self.assertEqual(field.short(Path(f)), want, f)

    def test_names_fit_the_gene(self):
        for f in ("ES_A, Very Long Name That Goes On And On Past Thirty Two Letters - Epidemic Sound.wav",
                  "weird & odd!.wav", ",,,.mp3"):
            n = field.short(Path(f))
            self.assertRegex(n, r"^[a-z0-9_]{1,32}$")
            self.assertFalse(n.startswith("_") or n.endswith("_"))


class Folders(unittest.TestCase):
    def test_both_folders_searched_first_wins(self):
        import tempfile
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            (Path(a) / "Ambience, Forest, One.mp3").write_bytes(b"")
            (Path(b) / "Ambience, Forest, Two.mp3").write_bytes(b"")
            (Path(b) / "ES_Ice, Misc, Ice Cold Wind - Epidemic Sound.mp3").write_bytes(b"")
            (Path(b) / ".hidden.mp3").write_bytes(b"")
            (Path(b) / "notes.txt").write_bytes(b"")
            old = field.FIELD_DIRS
            field.FIELD_DIRS = (Path(a), Path(b), Path(a) / "missing")
            try:
                self.assertEqual(field.available(), ["forest", "ice_cold_wind"])
                self.assertEqual(field._file("forest").parent, Path(a))
                self.assertIsNone(field._file("nothing"))
            finally:
                field.FIELD_DIRS = old


if __name__ == "__main__":
    unittest.main()
