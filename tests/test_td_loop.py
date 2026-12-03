"""Phase 7: the TouchDesigner loop. Values arrive, smooth and fade; coupling moves the
sound's targets the right way and nothing at all at coupling 0; the damper catches a chase."""
import math
import unittest

import numpy as np

from sonic_bin.cyber.coupling import MAX_SHIFT, Coupling, Wire, parse_wires
from sonic_bin.cyber.sensors import SensorBus
from sonic_bin.tools.offline import render


def loop(wires, coupling=1.0, on=True):
    bus = SensorBus()
    sent = []
    cp = Coupling(bus, parse_wires(wires), coupling, on, notify=lambda a, x: sent.append((a, x)))
    return bus, cp, sent


def run(bus, cp, seconds, td, sound=None, t0=0.0, dt=0.04):
    """td(t) -> {channel: value} or None (TD quiet); sound(t) -> sensor dict."""
    out = []
    t = t0
    while t < t0 + seconds:
        vals = td(t)
        for k, v in (vals or {}).items():
            bus.write("td/" + k, v, t)
        r = cp.update(t, sound(t) if sound else {"density": 0.3})
        if r is not None:
            out.append((t, r))
        t += dt
    return out, t


class TestCoupling(unittest.TestCase):
    def test_wire_parsing_and_limits(self):
        w = Wire.parse("motion -> density, gain 0.6, smoothing 2s")
        self.assertEqual((w.source, w.sensor, w.gain, w.smoothing), ("motion", "density", 0.6, 2.0))
        w = Wire.parse("custom/pulse -> loudness, gain 5, smoothing 0")
        self.assertEqual((w.source, w.gain, w.smoothing), ("custom/pulse", 1.0, 0.5))   # clamped
        self.assertEqual(parse_wires(["nonsense"]), [])

    def test_coupling_zero_sends_nothing(self):
        for coupling, on in ((0.0, True), (0.8, False)):
            bus, cp, _ = loop(["motion -> density, gain 1"], coupling, on)
            out, _ = run(bus, cp, 30, lambda t: {"motion": 0.5 + 0.5 * math.sin(t)})
            self.assertEqual(out, [])

    def test_shift_direction_limit_and_rate(self):
        bus, cp, _ = loop(["motion -> density, gain 1, smoothing 0.5", "edges -> density, gain 1"])
        # relative: the picture is usual for 20 s, then far busier than usual
        out, _ = run(bus, cp, 45, lambda t: {"motion": float(t >= 20), "edges": float(t >= 20)})
        shifts = [r["density"] for _, r in out]
        self.assertGreater(shifts[-1], 0)
        self.assertLessEqual(max(shifts), MAX_SHIFT + 1e-9)                 # two wires, one limit
        self.assertAlmostEqual(shifts[-1], MAX_SHIFT, delta=2e-3)                # sends only on changes > 2e-3
        steps = np.diff([0.0] + shifts) / np.diff([0.0] + [t for t, _ in out])
        self.assertLessEqual(steps.max(), 0.1 + 1e-6)                       # rate limit 0.1 / s
        bus, cp, _ = loop(["brightness -> silence, gain -0.5"])
        out, _ = run(bus, cp, 40, lambda t: {"brightness": 0.5 if t < 20 else 0.0})  # darker: more silence
        self.assertGreater(out[-1][1]["silence"], 0)

    def test_dropout_fades_to_neutral_and_targets_return(self):
        bus, cp, sent = loop(["motion -> density, gain 1"])
        out, t = run(bus, cp, 15, lambda t: {"motion": float(t >= 10)})
        self.assertTrue(cp.linked)
        self.assertGreater(cp.values["motion"], 0.95)
        out2, t = run(bus, cp, 1.2, lambda t: None, t0=t)
        self.assertFalse(cp.linked)
        self.assertIn(("/sonicbin/td_link", [0]), sent)
        out3, t = run(bus, cp, 3.0, lambda t: None, t0=t)
        self.assertLess(abs(cp.values["motion"] - 0.5), 0.05)               # ~3 s to neutral
        out4, t = run(bus, cp, 60, lambda t: None, t0=t)
        self.assertEqual(out4[-1][1], {})                                    # back on the piece's own target

    def test_damper_catches_a_chase_but_not_slow_drift(self):
        sq = lambda t: 1.0 if math.sin(2 * math.pi * t / 8) > 0 else 0.0   # 8 s period
        bus, cp, sent = loop(["motion -> density, gain 0.6, smoothing 2s"])
        run(bus, cp, 90, lambda t: {"motion": sq(t)}, lambda t: {"density": 0.3 + 0.2 * sq(t - 2)})
        w = cp.wires[0]
        self.assertGreaterEqual(w.damped, 1)
        self.assertLess(w.damp, 1.0)
        self.assertIn(("/sonicbin/damp", ["motion->density"]), sent)
        # slow drift (60 s) against a busy sound: no damping
        bus, cp, _ = loop(["motion -> density, gain 0.6, smoothing 2s"])
        run(bus, cp, 180, lambda t: {"motion": 0.5 + 0.35 * math.sin(2 * math.pi * t / 60)},
            lambda t: {"density": 0.3 + 0.2 * math.sin(2 * math.pi * t / 5)})
        self.assertEqual(cp.wires[0].damped, 0)

    def test_damper_ignores_the_beats_own_flicker(self):
        """2026-12-03 live: a picture wobbling every 20 s against a sound whose density
        flickers with the beat (~55 reversals a minute) was damped every ~40 s. The sound
        is smoothed like the wire before counting, so only a slow chase is damped."""
        wire = ["motion -> density, gain 0.6, smoothing 8s"]
        pic = lambda t: {"motion": 0.5 + 0.4 * math.sin(2 * math.pi * t / 20)}
        flicker = lambda t: {"density": 0.3 + (0.15 if (t // 1.1) % 2 else -0.15)}
        bus, cp, _ = loop(wire)
        run(bus, cp, 180, pic, flicker)
        self.assertEqual(cp.wires[0].damped, 0)
        chase = lambda t: {"density": 0.3 + 0.2 * math.sin(2 * math.pi * (t - 3) / 20)}
        bus, cp, _ = loop(wire)
        run(bus, cp, 180, pic, chase)
        self.assertGreaterEqual(cp.wires[0].damped, 1)


    def test_any_picture_gives_usable_values(self):
        """No hand-set ranges: very different pictures all read around 0.5 'as usual' and
        swing both ways when they change; a still picture stays neutral."""
        wob = lambda c, a, p: (lambda t: c + a * math.sin(2 * math.pi * t / p))
        pictures = {
            "tiny motion range": wob(0.03, 0.02, 20),        # raw 0.01-0.05: old ranges read ~0
            "always bright":     wob(0.93, 0.05, 30),        # old ranges read ~1
            "frantic":           lambda t: 0.5 + 0.45 * math.sin(2 * math.pi * t / 0.7),
        }
        for name, f in pictures.items():
            bus, cp, _ = loop(["motion -> density, gain 1"])
            vals = []
            for i in range(int(240 / 0.04)):
                t = i * 0.04
                bus.write("td/motion", f(t), t)
                cp.update(t, {"density": 0.3})
                if t > 120:
                    vals.append(cp.values["motion"])
            lo, hi, mid = np.percentile(vals, 5), np.percentile(vals, 95), np.mean(vals)
            self.assertAlmostEqual(mid, 0.5, delta=0.1, msg=name)
            if name != "frantic":                           # frantic flicker is smoothed out: fine
                self.assertTrue(lo < 0.3 and hi > 0.7, f"{name}: {lo:.2f}-{hi:.2f}")
        # still picture with jitter: neutral, not blown up into a swing
        bus, cp, _ = loop(["motion -> density, gain 1"])
        out, _ = run(bus, cp, 150, lambda t: {"motion": 0.2 + 0.001 * math.sin(t * 7)})
        self.assertLess(abs(cp.values["motion"] - 0.5), 0.05)
        self.assertTrue(all(abs(r.get("density", 0)) < 0.01 for _, r in out))
        # a sudden switch acts, then becomes the new usual
        bus, cp, _ = loop(["motion -> density, gain 1"])
        run(bus, cp, 120, lambda t: {"motion": 0.2 + 0.02 * math.sin(t / 3)})
        _, t = run(bus, cp, 10, lambda t: {"motion": 0.6}, t0=120)
        self.assertGreater(cp.values["motion"], 0.9)
        run(bus, cp, 180, lambda t: {"motion": 0.6}, t0=t)
        self.assertLess(abs(cp.values["motion"] - 0.5), 0.05)


def sensor_series(r, name):
    return np.array([e[3] for e in r.events if e[1] == "sensor" and e[2] == name])


class TestCoupledPiece(unittest.TestCase):
    def test_couple_command_moves_the_sound_the_right_way(self):
        base = render("homeostat", 60, capture_pre=False)
        up = render("homeostat", 60, capture_pre=False,
                    commands=[(5.0, ("cyber", ("couple", {"density": 0.2})))])
        tg = [e[3] for e in up.events if e[1] == "target" and e[2] == "density"]
        self.assertAlmostEqual(tg[-1], 0.5, places=3)                        # 0.30 + 0.20
        d0, d1 = sensor_series(base, "density")[-500:], sensor_series(up, "density")[-500:]
        self.assertGreater(d1.mean(), d0.mean() + 0.08)

    def test_empty_couple_is_identical(self):
        a = render("homeostat", 20, capture_pre=False)
        b = render("homeostat", 20, capture_pre=False, commands=[(3.0, ("cyber", ("couple", {})))])
        self.assertTrue(np.array_equal(a.audio, b.audio))
        self.assertEqual(a.events, b.events)


if __name__ == "__main__":
    unittest.main()
