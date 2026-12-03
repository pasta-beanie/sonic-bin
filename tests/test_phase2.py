"""Phase 2 tests: OSC contents/rates/latency compensation, hot reload."""
import os
import sys
import socket
import threading
import time
import types
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.engine.audio import Engine, NullStream
from sonic_bin.engine.piece import PIECES_DIR, PieceInstance
from sonic_bin.engine.reload import Reloader
from sonic_bin.osc.sender import EventPump, OscOut
from sonic_bin.tools.offline import render

SR = 48000


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Listener:
    """Receives OSC on one dedicated thread and timestamps each datagram the moment recvfrom
    returns, before parsing. (A ThreadingOSCUDPServer starts a thread per message before its
    handler can read the clock, which on a busy machine added tens of ms of the test's own
    delay to what it measured as the sender's timing.)"""

    def __init__(self, port=None):
        from pythonosc.osc_packet import OscPacket
        self._packet = OscPacket
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", port or 0))
        self.port = self.sock.getsockname()[1]
        self.sock.settimeout(0.05)
        self.msgs = []
        self._run = True
        self.t = threading.Thread(target=self._loop, daemon=True)
        self.t.start()

    def _loop(self):
        while self._run:
            try:
                data, _ = self.sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            now = time.perf_counter()
            try:
                for m in self._packet(data).messages:
                    self.msgs.append((now, m.message.address, list(m.message.params)))
            except Exception:
                pass

    def close(self):
        self._run = False
        self.t.join(timeout=1)
        self.sock.close()

    def of(self, addr):
        return [m for m in self.msgs if m[1] == addr]


def live_run(seconds=4.0, latency=0.010, piece="test_pattern", offset_ms=0.0):
    cfg = defaults()
    lis = Listener()
    oc = dict(cfg["osc"], verbose=True, port=lis.port, chop_port=lis.port, visual_offset_ms=offset_ms)
    eng = Engine(SR, 4096, cfg["safety"])
    stream = NullStream(eng, cfg["audio"], latency=latency)
    pump = EventPump(eng, stream, oc, OscOut(oc))
    pump.tap = []
    stream.start()
    pump.start()
    eng.commands.push("play", PieceInstance(piece, None, SR, cfg["safety"]))
    time.sleep(seconds)
    stream.stop()
    time.sleep(0.15)            # let already-due messages go out
    pump.stop()
    time.sleep(0.05)
    lis.close()
    return eng, stream, pump, lis


class TestOsc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng, cls.stream, cls.pump, cls.lis = live_run(4.0, latency=0.030)
        cls.t_end = max(d for d, _ in cls.pump.tap)

    def test_onsets_match_event_stream(self):
        evs = [(d, e) for d, e in self.pump.tap if e[1] == "onset"]
        got = self.lis.of("/sonicbin/onset")
        self.assertGreater(len(evs), 40)       # 2 bars of test_pattern = 48+
        self.assertEqual(len(got), len(evs))
        # OSC floats are 32-bit, so compare at that precision
        self.assertEqual([[m[2][0], np.float32(m[2][1])] for m in got], [[e[2], np.float32(e[3])] for _, e in evs])

    def test_steps_match(self):
        evs = [e for _, e in self.pump.tap if e[1] == "step"]
        got = self.lis.of("/sonicbin/step")
        self.assertEqual([m[2] for m in got], [[e[2], e[3]] for e in evs])

    def test_arrival_matches_sound_time(self):
        # expected time a sample is heard, from the null device's exact clock
        s, heard = self.stream.anchor
        t0 = heard - s / SR
        evs = [e for _, e in self.pump.tap if e[1] == "step"]
        got = self.lis.of("/sonicbin/step")
        err = np.array([g[0] - (t0 + (e[0] + self.eng.latency) / SR) for g, e in zip(got, evs)])
        self.assertLess(np.median(np.abs(err)), 0.002)     # within 2 ms typically
        self.assertLess(np.percentile(np.abs(err), 95), 0.004)
        self.assertGreater(err.min(), -0.001)               # never meaningfully ahead of the sound

    def test_level_rate_and_values(self):
        lv = self.lis.of("/sonicbin/level")
        rate = len(lv) / 4.0
        self.assertGreater(rate, 50)
        self.assertLess(rate, 66)
        peaks = [m[2][2] for m in lv]
        self.assertLessEqual(max(peaks), 10 ** (-1 / 20) + 1e-6)
        self.assertGreater(max(peaks), 0.5)                 # the 0.8 downbeat clicks show up

    def test_piece_freq_bits(self):
        self.assertEqual(self.lis.of("/sonicbin/piece")[0][2], ["test_pattern", 1, 120.0])
        f = [m[2][1] for m in self.lis.of("/sonicbin/freq")]
        self.assertEqual(f[:4], [2000.0, 1000.0, 2000.0, 1000.0])    # only sent on change
        self.assertEqual(self.lis.of("/sonicbin/bits")[0][2], ["1111111111111111"])

    def test_chop_mirror_pulses(self):
        on = self.lis.of("/sonicbin/chop/onset1")
        vals = [m[2][0] for m in on]
        self.assertIn(0.0, vals)
        self.assertIn(0.8, [round(v, 3) for v in vals])

    def test_types(self):
        for m in self.lis.of("/sonicbin/onset")[:5]:
            self.assertIsInstance(m[2][0], int)
            self.assertIsInstance(m[2][1], float)


class TestChopPort(unittest.TestCase):
    def test_mirrors_go_to_their_own_port(self):
        cfg = defaults()
        a, b = Listener(), Listener()
        oc = dict(cfg["osc"], verbose=True, port=a.port, chop_port=b.port)
        eng = Engine(SR, 4096, cfg["safety"])
        stream = NullStream(eng, cfg["audio"])
        pump = EventPump(eng, stream, oc, OscOut(oc))
        stream.start(); pump.start()
        eng.commands.push("play", PieceInstance("test_pattern", None, SR, cfg["safety"]))
        time.sleep(1.0)
        stream.stop(); pump.stop(); a.close(); b.close()
        self.assertTrue(a.msgs and b.msgs)
        self.assertFalse(any(m[1].startswith("/sonicbin/chop/") for m in a.msgs))
        self.assertTrue(all(m[1].startswith("/sonicbin/chop/") for m in b.msgs))

    def test_organism_is_announced_when_it_starts(self):
        cfg = defaults()
        a, b = Listener(), Listener()
        oc = dict(cfg["osc"], verbose=True, port=a.port, chop_port=b.port)
        eng = Engine(SR, 4096, cfg["safety"])
        stream = NullStream(eng, cfg["audio"])
        pump = EventPump(eng, stream, oc, OscOut(oc))
        pump.announce_organism("test_pattern", 7, 0.81)      # any piece name works as an id
        stream.start(); pump.start()
        eng.commands.push("play", PieceInstance("test_pattern", None, SR, cfg["safety"]))
        time.sleep(1.0)
        stream.stop(); pump.stop(); a.close(); b.close()
        evo = [list(m[2]) for m in a.msgs if m[1] == "/sonicbin/evo"]
        self.assertTrue(evo and evo[0][:2] == ["test_pattern", 7] and abs(evo[0][2] - 0.81) < 1e-6)
        got = {m[1]: list(m[2]) for m in b.msgs if m[1].startswith("/sonicbin/chop/evo/")}
        self.assertEqual(got["/sonicbin/chop/evo/generation"], [7])
        self.assertAlmostEqual(got["/sonicbin/chop/evo/fitness"][0], 0.81, places=5)
        self.assertIn([1.0], [list(m[2]) for m in b.msgs if m[1] == "/sonicbin/chop/evo/new"])


class TestLatencyCompensation(unittest.TestCase):
    def test_osc_waits_for_output_latency(self):
        eng, stream, pump, lis = live_run(1.5, latency=0.080)
        s, heard = stream.anchor
        t0 = heard - s / SR
        evs = [e for _, e in pump.tap if e[1] == "step"]
        got = lis.of("/sonicbin/step")
        err = [g[0] - (t0 + (e[0] + eng.latency) / SR) for g, e in zip(got, evs)]
        err = np.abs(np.array(err))
        # on failure, say whether the sender was late or the test's own receiver was
        why = (f"worst arrival {1000 * err.max():.1f} ms at message {int(err.argmax())}/{len(err)}; "
               f"sender lateness max {1000 * pump.lateness_max:.1f} ms")
        self.assertLess(float(np.median(err)), 0.002, why)
        self.assertLess(float(np.percentile(err, 95)), 0.005, why)
        self.assertLess(float(err.max()), 0.017, why)         # rare OS jitter stays under one 60 fps frame

    def test_visual_offset(self):
        eng, stream, pump, lis = live_run(1.5, latency=0.020, offset_ms=25.0)
        s, heard = stream.anchor
        t0 = heard - s / SR
        evs = [e for _, e in pump.tap if e[1] == "step"]
        got = lis.of("/sonicbin/step")
        err = np.array([g[0] - (t0 + (e[0] + eng.latency) / SR) for g, e in zip(got, evs)])
        self.assertAlmostEqual(float(np.median(err)), 0.025, delta=0.003)


GOOD = '''
BPM = 120
LAYERS = ["a"]
LEVEL = 0.5
def step(p):
    p.click("a", LEVEL)
'''


class TestHotReload(unittest.TestCase):
    def setUp(self):
        self.path = PIECES_DIR / "_reload_test_tmp.py"
        self.path.write_text(GOOD)
        self.r = Reloader(SR, defaults()["safety"])
        self.r.watch("_reload_test_tmp")
        self.eng = types.SimpleNamespace(cur_bar=3, sec_idx=0, sec_start_bar=0)

    def tearDown(self):
        self.path.unlink(missing_ok=True)

    def edit(self, text):
        self.path.write_text(text)
        st = os.stat(self.path)
        os.utime(self.path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    def test_good_edit_reloads(self):
        self.assertIsNone(self.r.poll(self.eng, 1))      # no change yet
        self.edit(GOOD.replace("LEVEL = 0.5", "LEVEL = 0.2"))
        inst = self.r.poll(self.eng, 1)
        self.assertIsNotNone(inst)
        self.assertEqual(inst.module.LEVEL, 0.2)
        self.assertIsNone(self.r.error)

    def test_syntax_error_keeps_old(self):
        self.edit(GOOD.replace("def step(p):", "def step(p)"))
        self.assertIsNone(self.r.poll(self.eng, 1))
        self.assertIn("SyntaxError line", self.r.error)

    def test_runtime_error_caught_in_practice(self):
        self.edit(GOOD.replace('p.click("a", LEVEL)', 'p.click("a", LEVEL / (p.bar - 4))'))
        self.assertIsNone(self.r.poll(self.eng, 1))      # live is at bar 3 -> practice reaches bar 4
        self.assertIn("ZeroDivisionError", self.r.error)

    def test_dangerous_level_rejected(self):
        self.edit(GOOD.replace("LEVEL = 0.5", "LEVEL = 50.0"))
        self.assertIsNone(self.r.poll(self.eng, 1))
        self.assertIn("runaway", self.r.error)

    def test_rejected_generator_edit_never_touches_the_running_piece(self):
        from sonic_bin.engine.piece import PieceInstance
        from sonic_bin.engine.reload import GENERATORS_DIR
        gen = GENERATORS_DIR / "_gen_test_tmp.py"
        gen.write_text("def level():\n    return 0.5\n")
        try:
            self.edit(GOOD.replace('p.click("a", LEVEL)', 'p.click("a", g.level())')
                      .replace("BPM = 120", "from sonic_bin.generators import _gen_test_tmp as g\nBPM = 120"))
            running = PieceInstance(self.path, 1, SR, defaults()["safety"])      # what is playing now
            self.r.watch("_reload_test_tmp")

            def gen_edit(body):
                gen.write_text(body)
                st = os.stat(gen)
                os.utime(gen, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

            gen_edit("def level():\n    return 1 / 0\n")                     # broken: rejected
            self.assertIsNone(self.r.poll(self.eng, 1))
            self.assertIn("ZeroDivisionError", self.r.error)
            self.assertEqual(running.module.g.level(), 0.5)                    # untouched
            gen_edit("def level():\n    return 0.3\n")                       # good: accepted
            self.assertIsNotNone(self.r.poll(self.eng, 1))
            self.assertEqual(running.module.g.level(), 0.3)                    # everyone gets it now
        finally:
            gen.unlink(missing_ok=True)
            sys.modules.pop("sonic_bin.generators._gen_test_tmp", None)


class TestReloadInEngine(unittest.TestCase):
    def test_reload_keeps_position_and_lands_on_bar(self):
        cfg = defaults()["safety"]
        m1 = types.ModuleType("a"); m1.BPM = 120; m1.LAYERS = ["a"]; m1.step = lambda p: p.click("a", 0.5)
        m2 = types.ModuleType("b"); m2.BPM = 120; m2.LAYERS = ["a"]; m2.step = lambda p: p.click("a", 0.25)
        a, b = PieceInstance(m1, 0, SR, cfg), PieceInstance(m2, 0, SR, cfg)
        r = render(a, 6.0, preroll=0.0, commands=[(2.5, ("reload", b))])
        pieces = [e for e in r.events if e[1] == "piece"]
        self.assertEqual(pieces[1][0], 2 * 96000)                       # next bar line after 2.5 s
        bar_at_swap = [e for e in r.events if e[1] == "step" and e[0] == 2 * 96000][0][3]
        self.assertEqual(bar_at_swap, 2)                                 # bar count continues
        clicks = r.pre[:, 0][r.pre[:, 0] != 0]
        self.assertEqual(sorted(set(np.round(clicks / 0.7071, 3))), [0.25, 0.5])


if __name__ == "__main__":
    unittest.main()
