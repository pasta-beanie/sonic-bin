"""Startup checks and the audio watchdog."""
import os
import socket
import time
import unittest

from sonic_bin import checks
from sonic_bin.config import defaults

HEADLESS = os.environ.get("SONIC_BIN_HEADLESS") == "1"   # a breeding-only machine (the Pi nursery): no sound device,
                                                       # and evo/ stays on the Mac

SR = 48000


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
        self.assertEqual(checks.pieces(["test_pattern", "homeostat"], SR, cfg["safety"])[0].status, "ok")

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
