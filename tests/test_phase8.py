"""Phase 8: depth. Four layers around the playing piece; the bed never goes silent (not even
in a hard cut, which drops everything else); the piece's own sensors still hear the piece
alone, so homeostasis is unchanged."""
import types
import unittest

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.tools.offline import render

SR = 48000


def clicking_piece():
    """Loud clicks on every step, and one 500 ms cut starting on bar 1."""
    m = types.ModuleType("clicks_and_a_cut")
    m.NAME, m.BPM, m.STEPS_PER_BAR, m.LAYERS = "clicks", 120, 8, ["c"]

    def step(p):
        p.click("c", 0.9)
        if p.bar == 1 and p.step_in_bar == 0:
            p.cut(ms=500)
    m.step = step
    return PieceInstance(m, 1, SR, defaults()["safety"])


def windows_db(x, seconds=0.05):
    n = int(seconds * SR)
    w = x[: len(x) // n * n].reshape(-1, n, 2)
    return 20 * np.log10(np.sqrt((w ** 2).mean(axis=(1, 2))) + 1e-12)


class TestDepth(unittest.TestCase):
    def test_bed_never_silent_and_a_cut_drops_everything_else(self):
        r = render(clicking_piece(), 5.0, depth=True, capture_pre=False, preroll=0.0)
        a = r.audio.astype(float)
        self.assertGreater(windows_db(a[SR // 2:]).min(), -45.0)        # never near silence after the fade-in
        cut = a[int(2.05 * SR):int(2.45 * SR)]                         # bar 1 starts at 2.0 s; 500 ms cut
        self.assertLess(np.abs(cut).max(), 0.1)                         # no clicks, no pulse, no grains ...
        self.assertGreater(np.sqrt((cut ** 2).mean()), 10 ** (-45 / 20))  # ... but the bed plays on
        kinds = {e[1] for e in r.events}
        self.assertIn("depth", kinds)                                   # per-layer levels go out as events

    def test_piece_sensors_hear_the_piece_alone(self):
        from sonic_bin.config import load
        cfg = load()
        cfg["depth"] = {**cfg.get("depth", {}), "drift_density": 0.0, "drift_brightness": 0.0}   # targets held still

        def sensors(depth):
            r = render("test_pattern_cyber", 12.0, depth=depth, capture_pre=False, cfg=cfg)
            return {(e[0], e[2]): e[3] for e in r.events if e[1] == "sensor"}
        off, on = sensors(False), sensors(True)
        common = sorted(set(off) & set(on))
        self.assertGreater(len(common), 100)
        diff = max(abs(off[k] - on[k]) for k in common)
        self.assertEqual(diff, 0.0)                     # the bed, pulse and texture are not heard by the piece

    def test_harmony_moves_and_the_bed_follows(self):
        import math
        from sonic_bin.config import load
        from sonic_bin.engine.harmony import CYCLE
        cfg = load()
        cfg["depth"] = {**cfg.get("depth", {}), "chord_min_s": 1.5, "chord_max_s": 2.5}
        r = render(clicking_piece(), 2 * CYCLE * 2.5 + 2, depth=True, capture_pre=False, cfg=cfg)
        chords = [e[2] for e in r.events if e[1] == "chord"]
        self.assertEqual(chords[:CYCLE + 1], list(range(CYCLE)) + [0])          # the cycle closes and repeats
        d = r.engine.depth
        tones = d.harmony.tones(d.chord_i)
        for f in d.bed.target:                                                   # every bed voice is a chord tone
            self.assertTrue(any(abs(math.log2(f / t) - round(math.log2(f / t))) < 1e-6 for t in tones))
        self.assertEqual(len({round(f, 3) for f in d.bed.target}), len(d.bed.target))   # no doubled notes

    def test_drifting_set_points_move_the_targets(self):
        from sonic_bin.config import load
        cfg = load()
        cfg["depth"] = {**cfg.get("depth", {}), "drift_min_s": 4.0, "drift_max_s": 6.0, "drift_density": 0.12}
        r = render("test_pattern_cyber", 20.0, depth=True, capture_pre=False, cfg=cfg)
        dens = [e[3] for e in r.events if e[1] == "target" and e[2] == "density"]
        base = 0.58                                                  # test_pattern_cyber's own density target
        self.assertGreater(max(dens) - min(dens), 0.08)              # it swells and ebbs ...
        self.assertLessEqual(max(abs(v - base) for v in dens), 0.12 + 1e-6)   # ... within its range

    def test_default_osc_is_the_small_contract(self):
        import socket
        import time
        from pythonosc.osc_message import OscMessage
        from sonic_bin.engine.audio import Engine, NullStream
        from sonic_bin.engine.depth import Depth
        from sonic_bin.osc.sender import EventPump, OscOut
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.05)
        port = sock.getsockname()[1]
        cfg = defaults()
        oc = dict(cfg["osc"], port=port, chop_port=port)              # verbose off: the default
        eng = Engine(SR, 4096, cfg["safety"])
        eng.set_depth(Depth(SR, eng.max_block, {}, events=eng.events))
        stream = NullStream(eng, cfg["audio"])
        pump = EventPump(eng, stream, oc, OscOut(oc))
        sent = []                                                        # when sonic-bin sent each /sb/ message
        pump.listeners.append(lambda a, args: a.startswith("/sb/") and sent.append((time.perf_counter(), a)))
        stream.start()
        pump.start()
        eng.commands.push("play", PieceInstance("test_pattern_cyber", None, SR, cfg["safety"]))
        msgs, t_end = [], time.time() + 4.0
        while time.time() < t_end:
            try:
                data = sock.recv(65536)
            except socket.timeout:
                continue
            m = OscMessage(data)
            msgs.append((time.time(), m.address, list(m.params)))
        stream.stop()
        pump.stop()
        sock.close()
        addrs = {a for _, a, _ in msgs}
        self.assertTrue(all(a.startswith("/sb/") for a in addrs), addrs - {a for a in addrs if a.startswith("/sb/")})
        for part in ("bed/level", "bed/bright", "pulse/level", "pulse/phase", "events/level", "events/density",
                     "texture/level", "texture/bright", "global/tension", "global/harmony", "trig/event", "trig/chord"):
            self.assertIn("/sb/" + part, addrs)
        for _, a, args in msgs:
            if a.startswith("/sb/trig/"):
                self.assertEqual(args, [1])
            else:
                self.assertTrue(0.0 <= args[0] <= 1.0, (a, args))
        for a in addrs:                                                  # never more than 30 a second (by send time:
            ts = sorted(t for t, x in sent if x == a)                    # arrival times jitter on a busy machine)
            self.assertTrue(all(t1 - t0 >= 1 / 30 - 1e-6 for t0, t1 in zip(ts, ts[1:])), a)

    def test_each_layer_reports_its_own_brightness(self):
        import math
        from sonic_bin.engine.depth import BRIGHT_HZ, Depth
        d = Depth(SR, 512, {})
        t = np.arange(512) / SR
        for k in range(40):                                              # ~0.4 s of steady tones
            tt = t + k * 512 / SR
            b = {"bed": np.repeat(0.1 * np.sin(2 * np.pi * 440 * tt)[:, None], 2, axis=1),
                 "texture": np.repeat(0.1 * np.sin(2 * np.pi * 3000 * tt)[:, None], 2, axis=1)}
            d._measure_brightness(b, 512)
        lo, hi = BRIGHT_HZ
        for name, hz in (("bed", 440.0), ("texture", 3000.0)):          # a known tone reads as its own pitch
            self.assertAlmostEqual(d.brightness[name], math.log(hz / lo) / math.log(hi / lo), delta=0.02)
        r = render(clicking_piece(), 6.0, depth=True, capture_pre=False)  # and in the real mix they differ
        lv = [e[2] for e in r.events if e[1] == "depth"][60:]
        self.assertTrue(all(0.0 <= x[k] <= 1.0 for x in lv for k in ("bed_bright", "texture_bright")))
        self.assertGreater(max(abs(x["bed_bright"] - x["texture_bright"]) for x in lv), 0.1)

    def test_reverb_dies_away(self):
        from sonic_bin.dsp.reverb import FDNReverb
        for t60 in (0.5, 3.0, 12.0):
            r = FDNReverb(SR, t60)
            x = np.zeros((int(SR * (t60 + 1.5)), 2))
            x[0] = 1.0
            out = np.zeros_like(x)
            for s in range(0, len(x), 512):
                r.process(x[s:s + 512], out[s:s + 512])
            e = (out ** 2).sum(axis=1)
            early = e[int(0.05 * SR):int(0.15 * SR)].mean()
            late = e[int(t60 * SR):int((t60 + 0.1) * SR)].mean()
            self.assertTrue(np.isfinite(out).all())
            self.assertLess(10 * np.log10(late / early), -40.0)     # at least 40 dB down after T60


if __name__ == "__main__":
    unittest.main()
