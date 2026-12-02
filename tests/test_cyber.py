"""Phase 6: the self-listening instrument must sense correctly, regulate, respect
its limits, change its wiring when it fails, stay cheap, and leave other pieces alone."""
import math
import types
import unittest

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.cyber.effectors import GLOBAL_LIMITS, EffectorBank, EffectorSpec
from sonic_bin.cyber.regulator import TICK, CyberSpec
from sonic_bin.cyber.sensors import WINDOW, SensorSet
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.tools.offline import render

SR = 48000
DT = TICK / SR


def sense(x, keys=None):
    ss = SensorSet(SR, DT)
    hist = []
    for end in range(WINDOW, len(x), TICK):
        hist.append(dict(ss.update(x[end - WINDOW:end], TICK)))
    return ss, hist


def sine(hz, secs, amp=0.1):
    t = np.arange(int(secs * SR)) / SR
    return amp * np.sin(2 * np.pi * hz * t)


class TestSensors(unittest.TestCase):
    def test_loudness_tracks_level(self):
        vals = [sense(sine(1000, 4, 10 ** (db / 20)))[0].values["loudness"] for db in (-50, -30, -12)]
        self.assertTrue(vals[0] < vals[1] < vals[2])
        self.assertAlmostEqual(vals[2], (-12 - 3 + 60) / 54, delta=0.03)      # sine RMS is 3 dB below peak

    def test_density_counts_events_not_sustained_tones(self):
        for rate in (2, 4, 12):
            x = np.zeros(12 * SR)
            x[:: SR // rate] = 0.3
            ss, hist = sense(x)
            mean_rate = np.mean([-6 * math.log(1 - h["density"] + 1e-9) for h in hist[100:]])
            self.assertAlmostEqual(mean_rate, rate, delta=0.12 * rate)
        chord = sum(sine(220 * r, 10, 0.05) for r in (1, 1.25, 1.5, 15 / 8, 9 / 4))
        self.assertLess(sense(chord)[0].values["density"], 0.02)

    def test_brightness_low_vs_high(self):
        lo = sense(sine(200, 4))[0].values["brightness"]
        hi = sense(sine(6000, 4))[0].values["brightness"]
        self.assertLess(lo, 0.25)
        self.assertGreater(hi, 0.75)

    def test_roughness_dissonant_vs_consonant(self):
        rough = sense(sine(440, 4) + sine(466.2, 4))[0].values["roughness"]      # minor second
        smooth = sense(sine(440, 4) + sine(880, 4))[0].values["roughness"]       # octave
        self.assertGreater(rough, smooth + 0.3)

    def test_silence_share(self):
        x = np.concatenate([sine(1000, 3), np.zeros(3 * SR)])
        _, hist = sense(np.tile(x, 3))
        mean = np.mean([h["silence"] for h in hist[50:]])
        self.assertAlmostEqual(mean, 0.5, delta=0.1)

    def test_novelty_spikes_on_change(self):
        rng = np.random.default_rng(1)
        x = np.concatenate([sine(500, 8), rng.uniform(-0.1, 0.1, 8 * SR)])
        _, hist = sense(x)
        n = np.array([h["novelty"] for h in hist])
        k = int(8 / DT)
        self.assertLess(n[k - 20], 0.1)
        self.assertGreater(n[k:k + 60].max(), 0.4)


class TestEffectorLimits(unittest.TestCase):
    def test_global_limits_cannot_be_widened(self):
        s = EffectorSpec.make("delay_feedback", 0.5, 0.0, 5.0, 100.0)
        g = GLOBAL_LIMITS["delay_feedback"]
        self.assertLessEqual(s.hi, g[1])
        self.assertLessEqual(s.rate, g[2])

    def test_bank_never_exceeds_limits_or_rate(self):
        bank = EffectorBank([EffectorSpec.make("a", 0.5, 0.0, 1.0, 0.2)])
        rng = np.random.default_rng(3)
        prev = bank.value["a"]
        for _ in range(5000):
            bank.request("a", float(rng.uniform(-1e6, 1e6)))
            bank.step(DT)
            v = bank.value["a"]
            self.assertTrue(0.0 <= v <= 1.0)
            self.assertLessEqual(abs(v - prev), 0.2 * DT + 1e-12)
            prev = v
        bank.request("a", float("nan"))
        bank.step(DT)
        self.assertTrue(math.isfinite(bank.value["a"]))


def extreme_module():
    """An absurd piece: huge gains, impossible targets, disturbances every second."""
    m = types.ModuleType("extreme")
    m.NAME, m.BPM, m.LAYERS = "extreme", 140, ["a", "b"]
    m.TARGETS = {"density": (0.99, 0.01), "brightness": (0.0, 0.01), "loudness": (1.0, 0.01)}
    m.EFFECTORS = {"prob": (0.5, 0.0, 1.0, 0.3), "hz": (1000.0, 50.0, 12000.0, 2000.0),
                   "delay_feedback": (0.5, 0.0, 9.0, 99.0), "delay_mix": (0.5, 0.0, 9.0, 99.0),
                   "delay_time": (0.3, 0.0, 9.0, 99.0), "cutoff": (5000, 1, 99999, 99999), "gain:a": (1, 0, 9, 99)}
    m.REGULATORS = [("density", "prob", 1, 50, 5), ("brightness", "hz", 1, 50, 5), ("loudness", "delay_mix", 1, 50, 5),
                    ("loudness", "delay_feedback", 1, 50, 5)]
    m.ULTRASTABLE_AFTER_S = 3
    m.DISTURBANCES_PER_MINUTE = 60

    def step(p):
        if p.rng.random() < p.fx.get("prob", 0.5):
            p.blip("a", p.fx.get("hz", 1000.0), ms=40, amp=0.4)
            p.noise("b", ms=5, amp=0.4)
    m.step = step
    return m


class TestUnderExtremes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = render(PieceInstance(extreme_module(), 3, SR, defaults()["safety"]), 180.0, capture_pre=False)

    def test_no_effector_exceeds_its_limits_or_rate(self):
        cy = self.r.engine.cyber
        series = {}
        for e in self.r.events:
            if e[1] == "effector":
                series.setdefault(e[2], []).append((e[0] / SR, e[3]))
        self.assertTrue(series)
        for name, vals in series.items():
            s = cy.bank.specs[name]
            t, v = np.array(vals).T
            self.assertGreaterEqual(v.min(), s.lo - 1e-9, name)
            self.assertLessEqual(v.max(), s.hi + 1e-9, name)
            # effectors are announced when they move, so compare change with the time between announcements
            speed = np.abs(np.diff(v)) / np.maximum(np.diff(t), DT)
            self.assertLessEqual(speed.max(), s.rate * 1.0001 + 1e-3, name)
        self.assertLessEqual(cy.bank.specs["delay_feedback"].hi, GLOBAL_LIMITS["delay_feedback"][1])

    def test_output_stays_safe(self):
        a = self.r.audio
        self.assertTrue(np.isfinite(a).all())
        self.assertLessEqual(float(np.abs(a).max()), 10 ** (-1 / 20) + 1e-6)
        self.assertFalse(self.r.engine.bus.muted)

    def test_failing_regulators_step_change(self):
        cy = self.r.engine.cyber
        self.assertTrue(any("step change" in t for _, t in cy.log))
        self.assertGreater(sum(r.step_changes for r in cy.regs), 10)


class TestRunawayDamping(unittest.TestCase):
    def test_pinned_effector_gets_damped(self):
        m = types.ModuleType("pinned")
        m.NAME, m.BPM, m.LAYERS = "pinned", 120, ["a"]
        m.TARGETS = {"brightness": (0.95, 0.02)}            # unreachable: the effector runs to its limit
        m.EFFECTORS = {"level": (0.3, 0.1, 0.5, 0.5)}
        m.REGULATORS = [("brightness", "level", 1, 5.0, 1.0)]
        m.ULTRASTABLE_AFTER_S = 1000                         # no rewiring: only the damper can act
        m.step = lambda p: p.blip("a", 300, ms=50, amp=p.fx.get("level", 0.3))
        r = render(PieceInstance(m, 1, SR, defaults()["safety"]), 45.0, capture_pre=False)
        log = [t for _, t in r.engine.cyber.log]
        self.assertTrue(any("pinned at its limit" in t for t in log), log)
        self.assertLess(r.engine.cyber.regs[0].kp, 5.0)

    def test_oscillating_regulator_gets_damped(self):
        from sonic_bin.engine.piece import load_module
        m = load_module("test_pattern_cyber")
        m.REGULATORS = [("density", "click_prob", +1, 60.0, 5.0)]     # far too much gain
        m.DISTURBANCES_PER_MINUTE = 0
        r = render(PieceInstance(m, 1, SR, defaults()["safety"]), 120.0, capture_pre=False)
        log = [t for _, t in r.engine.cyber.log]
        self.assertTrue(any("oscillating" in t for t in log), log)
        self.assertLess(r.engine.cyber.regs[0].kp, 60.0)


class TestRegulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = render("test_pattern_cyber", 150.0, capture_pre=False)
        cls.cy = cls.r.engine.cyber

    def series(self, kind, name):
        return np.array([(e[0] / SR, e[3]) for e in self.r.events if e[1] == kind and e[2] == name])

    def test_settles_into_its_bands(self):
        for name, (tgt, tol) in self.cy.targets.items():
            s = self.series("sensor", name)
            late = s[s[:, 0] > 50, 1]
            inside = np.mean(np.abs(late - tgt) <= tol * 1.5)
            self.assertGreater(inside, 0.6, f"{name}: in band {inside:.0%} of the time after 50 s")

    def test_returns_after_disturbances(self):
        tension = np.array([(e[0] / SR, e[2]) for e in self.r.events if e[1] == "state"])
        dist = [t for t, txt in self.cy.log if txt.startswith("disturbance") and 40 < t < 125]
        self.assertTrue(dist)
        for t in dist:
            after = tension[(tension[:, 0] > t + 0.1) & (tension[:, 0] < t + 25), 1]
            self.assertLess(after.min(), 0.12, f"no recovery within 25 s after the disturbance at {t:.1f} s")

    def test_effectors_actually_move(self):
        cp = self.series("effector", "click_prob")[:, 1]
        self.assertLess(cp.min(), 0.6)                        # it really thinned the clicks
        self.assertEqual(self.cy.late, 0)


class TestUltrastability(unittest.TestCase):
    def piece(self):
        m = types.ModuleType("unreachable")
        m.NAME, m.BPM, m.LAYERS = "unreachable", 120, ["a"]
        m.TARGETS = {"brightness": (0.95, 0.02)}           # a 300 Hz tone can never be that bright
        m.EFFECTORS = {"level": (0.3, 0.1, 0.5, 0.2), "len": (50.0, 10.0, 100.0, 50.0)}
        m.REGULATORS = [("brightness", "level", 1, 1.0, 0.1)]
        m.ULTRASTABLE_AFTER_S = 10

        def step(p):
            p.blip("a", 300, ms=p.fx.get("len", 50), amp=p.fx.get("level", 0.3))
        m.step = step
        return m

    def run_(self, seed):
        r = render(PieceInstance(self.piece(), seed, SR, defaults()["safety"]), 65.0, capture_pre=False)
        return r, [(t, txt) for t, txt in r.engine.cyber.log if "step change" in txt]

    def test_step_changes_on_time_and_reproducible(self):
        r, a = self.run_(1)
        times = [t for t, _ in a]
        self.assertGreaterEqual(len(times), 4)
        self.assertAlmostEqual(times[0], 10.0 + 1.3, delta=1.5)   # ~10 s out of band (after the sensor warms up)
        self.assertTrue(all(8 <= b - a_ <= 12 for a_, b in zip(times, times[1:])))
        steps = [e for e in r.events if e[1] == "stepchange"]
        self.assertEqual(len(steps), len(a))
        _, b = self.run_(1)
        self.assertEqual(a, b)                                    # same seed, same ruptures
        _, c = self.run_(2)
        self.assertNotEqual([x for _, x in a], [x for _, x in c])  # another seed chooses differently


class TestDeterminismAndCost(unittest.TestCase):
    def test_same_seed_same_everything(self):
        a = render("homeostat", 40.0, capture_pre=False)
        b = render("homeostat", 40.0, capture_pre=False)
        self.assertTrue(np.array_equal(a.audio, b.audio))
        self.assertEqual(a.events, b.events)

    def test_thread_mode_equals_inline_mode(self):
        """Live, ticks are computed in another thread; as long as they are in time the
        result is identical to the inline (offline) computation."""
        from sonic_bin.engine.audio import Engine
        inl = render("test_pattern_cyber", 20.0, capture_pre=False)
        eng2 = Engine(SR, 4096, defaults()["safety"], event_log_max=None)
        eng2.cyber_inline = False
        total = int(round(20.1 * SR))
        eng2_out = np.zeros((total, 2), np.float32)
        i = 0
        while i < total:
            n = min(512, total - i)
            if i >= int(round(0.1 * SR)) and eng2.piece is None:
                eng2.commands.push("play", PieceInstance("test_pattern_cyber", None, SR, defaults()["safety"]))
            if i < int(round(0.1 * SR)) and i + n > int(round(0.1 * SR)):
                n = int(round(0.1 * SR)) - i
            eng2_out[i:i + n] = eng2.render(n)
            c = eng2.cyber
            while c is not None and c.due():                   # the "thread", always in time
                c.results.append(c.compute_next())
            i += n
        self.assertTrue(np.array_equal(inl.audio, eng2_out))

    def test_callback_cost_with_cyber_on(self):
        """The audio callback's share of the work (control ticks run elsewhere)."""
        import time
        from sonic_bin.engine.audio import Engine
        eng = Engine(SR, 4096, defaults()["safety"])
        eng.cyber_inline = False
        eng.commands.push("play", PieceInstance("homeostat", None, SR, defaults()["safety"]))
        times = []
        for _ in range(int(60 * SR / 512)):
            t = time.perf_counter()
            eng.render(512)
            times.append(time.perf_counter() - t)
            c = eng.cyber
            while c is not None and c.due():
                c.results.append(c.compute_next())
        p99 = np.percentile(times, 99) / (512 / SR)
        self.assertLess(p99, 0.5)

    def test_cyber_off_leaves_a_cyber_piece_on_defaults(self):
        from sonic_bin.engine.audio import Engine
        r = render("homeostat", 10.0, capture_pre=False)
        self.assertIsNotNone(r.engine.cyber)
        eng = Engine(SR, 4096, defaults()["safety"])
        eng.cyber_enabled = False
        eng.commands.push("play", PieceInstance("homeostat", None, SR, defaults()["safety"]))
        for _ in range(200):
            eng.render(512)
        self.assertIsNone(eng.cyber)
        self.assertEqual(eng.fx, {})


class TestFreezeAndReset(unittest.TestCase):
    def test_freeze_holds_and_reset_glides_home(self):
        r = render("test_pattern_cyber", 60.0, capture_pre=False,
                   commands=[(30.0, ("cyber", "freeze")), (40.0, ("cyber", "freeze")), (45.0, ("cyber", "reset"))])
        ev = [(e[0] / SR, e[3]) for e in r.events if e[1] == "effector" and e[2] == "click_prob"]
        held = [v for t, v in ev if 30.3 < t < 39.9]
        self.assertLess(max(held) - min(held), 1e-9)              # frozen: not moving
        # the reset command lands at 45 s; the glide takes 4 s; effector events carry the time
        # they take effect (+0.2 s control delay)
        at_end = [v for t, v in ev if 49.15 < t < 49.4]
        self.assertTrue(at_end and min(abs(v - 1.0) for v in at_end) < 1e-9)   # exactly back at its default
        during = [v for t, v in ev if 45.3 < t < 48.9]
        self.assertTrue(all(b >= a - 1e-12 for a, b in zip(during, during[1:])))   # a steady glide up
        log = [t for _, t in r.engine.cyber.log]
        self.assertIn("freeze on", log)
        self.assertIn("freeze off", log)


if __name__ == "__main__":
    unittest.main()


SENSED = []


def sensing_homeostat():
    """homeostat plus one sound whose level comes from ctx.sensor(): live parity of what a piece reads."""
    import importlib
    import types
    src = importlib.import_module("sonic_bin.pieces.homeostat")
    m = types.ModuleType("homeostat_sensing")
    m.__dict__.update({k: v for k, v in vars(src).items() if not k.startswith("__")})
    m.NAME = "homeostat_sensing"

    def step(p):
        src.step(p)
        if p.step % 4 == 0:
            v = p.sensor("loudness", 0.0)
            SENSED.append(v)
            p.click("clicks", 0.05 + 0.3 * v, pan=0.0)
    m.step = step
    return m


class TestControlProcess(unittest.TestCase):
    def test_live_control_process_matches_offline(self):
        """The real live path: audio rendered in real time, ticks computed in the separate
        control process. Every scheduled sound must match the offline render exactly."""
        import time as _t
        from sonic_bin.cyber.process import CyberLink
        from sonic_bin.engine.audio import Engine, NullStream
        secs = 12.0
        cfg = defaults()
        eng = Engine(SR, 4096, cfg["safety"], event_log_max=None)
        eng.cyber_inline = False
        link = CyberLink(eng)
        link.start()
        stream = NullStream(eng, cfg["audio"])
        try:
            eng.commands.push("play", PieceInstance(sensing_homeostat(), None, SR, cfg["safety"]))
            stream.start()
            _t.sleep(secs + 0.5)
        finally:
            stream.stop()
            late = eng.cyber.late
            st = eng.cyber.state()
            link.stop()
        live = [e for e in eng.events.drain() if e[1] in ("onset", "freq") and e[0] < secs * SR]
        off = render(PieceInstance(sensing_homeostat(), None, SR, cfg["safety"]), secs + 1, preroll=0.0,
                     capture_pre=False)
        ref = [e for e in off.events if e[1] in ("onset", "freq") and e[0] < secs * SR]
        self.assertEqual(late, 0)
        self.assertGreater(st["ticks"], 250)
        self.assertGreater(len(ref), 30)
        self.assertEqual(live, ref)
        self.assertGreater(max(SENSED), 0.1)           # the piece really heard the loudness sensor
