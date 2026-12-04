"""Phase 5 tests: setlist, auto-advance, stop on the bar line, startup checks, watchdog."""
import os
import socket
import tempfile
import time
import unittest
from pathlib import Path

from sonic_bin import checks
from sonic_bin import setlist as sl
from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.tools.offline import render

HEADLESS = os.environ.get("SONIC_BIN_HEADLESS") == "1"   # a breeding-only machine (the Pi nursery): no sound device,
                                                       # and evo/ stays on the Mac

SR = 48000


def write(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
    f.write(text)
    f.close()
    return Path(f.name)


class TestSetlist(unittest.TestCase):
    def test_reads_entries(self):
        p = write('loop = true\n[[piece]]\nname = "primes"\nbars = 4\n[[piece]]\nname = "beating"\nseed = 9\n')
        s = sl.load(p)
        self.assertEqual(s.names, ["primes", "beating"])
        self.assertEqual((s.entries[0].bars, s.entries[1].seed), (4, 9))
        self.assertTrue(s.loop)
        self.assertEqual(s.errors, [])

    def test_unknown_piece_is_skipped_and_reported(self):
        s = sl.load(write('[[piece]]\nname = "nope"\n[[piece]]\nname = "rule30"\n'))
        self.assertEqual(s.names, ["rule30"])
        self.assertIn("nope", s.errors[0])

    def test_broken_or_missing_file_falls_back_to_all_pieces(self):
        s = sl.load(write("[[piece]\nname = "))
        self.assertIn("test_pattern", s.names)
        self.assertTrue(s.errors)
        s2 = sl.load(Path("/nonexistent/setlist.toml"))
        self.assertIn("primes", s2.names)

    def test_project_setlist_is_valid(self):
        s = sl.load()
        self.assertTrue(s.from_file)
        self.assertEqual(s.errors, [])


class TestStopAtBar(unittest.TestCase):
    def test_stop_lands_on_bar_line(self):
        inst = PieceInstance("test_pattern", None, SR, defaults()["safety"])
        r = render(inst, 6.0, preroll=0.0, capture_pre=True, commands=[(2.3, ("stop_at_bar",))])
        last = max(e[0] for e in r.events if e[1] == "onset")
        self.assertLess(last, 2 * 96000)                       # nothing scheduled after bar 2 starts
        self.assertFalse(r.engine.playing)


class TestAutoAdvance(unittest.TestCase):
    def test_setlist_plays_through_and_stops(self):
        from sonic_bin.app import Session
        cfg = defaults()
        cfg["audio"]["device"] = "none"
        cfg["osc"]["enabled"] = False
        cfg["performance"]["auto_advance"] = True
        s = Session(cfg)
        s.setlist = sl.Setlist([sl.Entry("test_pattern", None, 1), sl.Entry("primes", 5, 1)], False, [], True)
        s.slot, s.piece_name = 0, "test_pattern"
        s.start()
        seen = []
        t = time.time()
        try:
            while time.time() - t < 5.5:
                s.poll_auto()
                e = s.engine
                cur = (e.piece.name, e.piece.seed, e.playing) if e.piece else None
                if cur and (not seen or seen[-1] != cur):
                    seen.append(cur)
                time.sleep(0.01)
        finally:
            s.stop()
        self.assertEqual(seen, [("test_pattern", 1, True), ("primes", 5, True), ("primes", 5, False)])


class TestChecks(unittest.TestCase):
    def test_osc_listener_detection(self):
        busy = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        busy.bind(("0.0.0.0", 0))
        port = busy.getsockname()[1]
        try:
            cfg = defaults()
            cfg["osc"].update(port=port, chop_mirror=False)
            r = checks.osc(cfg)
            self.assertEqual(r[0].status, "ok")
        finally:
            busy.close()
        r = checks.osc(cfg)
        self.assertEqual(r[0].status, "warn")       # nobody listening any more

    def test_bad_osc_settings_turn_osc_off_instead_of_crashing(self):
        cfg = defaults()
        cfg["osc"]["host"] = "no-such-host.invalid"
        self.assertEqual(checks.osc(cfg)[0].status, "fail")
        self.assertFalse(cfg["osc"]["enabled"])
        cfg = defaults()
        cfg["osc"]["port"] = 99999
        self.assertEqual(checks.osc(cfg)[0].status, "fail")

    def test_silent_audio_and_pieces(self):
        cfg = defaults()
        cfg["audio"]["device"] = "none"
        self.assertEqual(checks.audio(cfg)[0].status, "warn")
        self.assertEqual(checks.pieces(["primes", "rule30"], SR, cfg["safety"])[0].status, "ok")

    @unittest.skipIf(HEADLESS, "needs an audio output device to fall back to (SONIC_BIN_HEADLESS)")
    def test_missing_device_falls_back_to_default(self):
        cfg = defaults()
        cfg["audio"]["device"] = "Definitely Not A Device"
        r = checks.audio(cfg)
        self.assertIn("not found", r[0].text)
        self.assertEqual(cfg["audio"]["device"], "")


def blackhole_present():
    try:
        import sounddevice as sd
        return any("BlackHole" in d["name"] for d in sd.query_devices())
    except Exception:
        return False


@unittest.skipUnless(blackhole_present(), "needs the BlackHole virtual audio device (silent)")
class TestWatchdog(unittest.TestCase):
    def test_lost_stream_is_reopened(self):
        from sonic_bin.app import Session
        cfg = defaults()
        cfg["audio"]["device"] = "BlackHole"
        cfg["osc"]["enabled"] = False
        s = Session(cfg, "test_pattern")
        s.start()
        try:
            time.sleep(0.5)
            s.stream.stream.abort()
            t = time.time()
            while time.time() - t < 2.5:
                s.watchdog()
                time.sleep(0.25)
            p0 = s.engine.pos
            time.sleep(0.3)
            self.assertGreater(s.engine.pos, p0)        # audio is flowing again
            self.assertEqual(s._wd["restarts"], 1)
        finally:
            s.stop()


if __name__ == "__main__":
    unittest.main()
