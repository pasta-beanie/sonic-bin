"""Ears must hear known test signals correctly before it is trusted on music."""
import json
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

from sonic_bin.ears import features as fx

SR = 48000
rng = np.random.default_rng(7)


def stereo(m):
    return np.column_stack([m, m]).astype(np.float32)


def sine(hz, secs, amp=0.3):
    t = np.arange(int(secs * SR)) / SR
    return amp * np.sin(2 * np.pi * hz * t)


class TestKnownSignals(unittest.TestCase):
    def test_sine_sweep_raises_the_centroid(self):
        secs = 10
        t = np.arange(secs * SR) / SR
        f0, f1 = 100, 10000
        phase = 2 * np.pi * f0 * secs / np.log(f1 / f0) * (np.exp(t / secs * np.log(f1 / f0)) - 1)
        F = fx.analyse(stereo(0.3 * np.sin(phase)), SR)
        c = np.array(F["series"]["centroid"], float)
        c = c[np.isfinite(c)]
        self.assertGreater(np.corrcoef(np.arange(len(c)), np.log(c))[0, 1], 0.98)   # rises steadily
        self.assertLess(np.median(c[:5]), 200)
        self.assertGreater(np.median(c[-5:]), 7000)

    def test_click_train_density_and_periodicity(self):
        x = np.zeros(10 * SR)
        pos = np.arange(0, 10 * SR, 6000) + 1000               # 8 per second
        x[pos] = 0.5
        F = fx.analyse(stereo(x), SR)
        rh = F["summary"]["rhythm"]
        self.assertEqual(rh["count"], len(pos))
        self.assertAlmostEqual(rh["per_second"], 8.0, delta=0.1)
        self.assertAlmostEqual(rh["periods"][0]["lag_s"], 0.125, delta=0.003)
        self.assertGreater(rh["regularity"], 0.8)
        self.assertEqual(F["summary"]["onset_kinds"]["click"], len(pos))
        got = np.array([o["sample"] for o in F["onsets"]])
        self.assertEqual(int(np.max(np.abs(got - pos))), 0)    # sample-exact

    def test_clicks_under_a_loud_sustained_tone(self):
        x = sine(1000, 6, 0.3) + sine(14000, 6, 0.05)
        pos = np.arange(SR // 4, 6 * SR - 100, SR // 2)
        x[pos] += 0.3
        F = fx.analyse(stereo(x), SR)
        got = np.array([o["sample"] for o in F["onsets"] if o["sample"] > 1000])
        self.assertEqual(len(got), len(pos))
        self.assertLessEqual(int(np.max(np.abs(got - pos))), 1)

    def test_white_noise_reads_as_flat(self):
        F = fx.analyse(np.column_stack([rng.uniform(-0.3, 0.3, 8 * SR), rng.uniform(-0.3, 0.3, 8 * SR)]).astype(np.float32), SR)
        s = F["summary"]
        self.assertGreater(s["spectrum"]["flatness_median"], 0.4)
        self.assertLess(abs(s["stereo"]["correlation"]), 0.05)          # independent channels
        self.assertAlmostEqual(s["stereo"]["width"], 0.5, delta=0.05)
        tone = fx.analyse(stereo(sine(1000, 4)), SR)["summary"]
        self.assertLess(tone["spectrum"]["flatness_median"], 0.01)
        self.assertGreater(tone["stereo"]["correlation"], 0.99)          # mono
        self.assertLess(tone["stereo"]["width"], 0.01)

    def test_hard_panned_tone_and_clicks_read_one_sided(self):
        x = np.zeros((4 * SR, 2), np.float32)
        x[:, 0] = sine(1000, 4)
        s = fx.analyse(x, SR)["summary"]
        self.assertLess(s["stereo"]["pan"], -0.99)
        y = np.zeros((4 * SR, 2), np.float32)
        y[np.arange(10, 4 * SR, SR // 2), 1] = 0.5                     # clicks hard right only
        F = fx.analyse(y, SR)
        self.assertTrue(all(o["pan"] > 0.99 for o in F["onsets"]))

    def test_silent_gap_measured_to_the_right_length(self):
        a = rng.uniform(-0.2, 0.2, 2 * SR)
        x = np.concatenate([a, np.zeros(int(0.25 * SR)), a])
        cuts = fx.analyse(stereo(x), SR)["summary"]["silence"]["cuts"]
        self.assertEqual(len(cuts), 1)
        self.assertAlmostEqual(cuts[0]["t"], 2.0, delta=0.001)
        self.assertAlmostEqual(cuts[0]["ms"], 250.0, delta=0.1)

    def test_loudness_calibration(self):
        # a 1 kHz sine at -20 dBFS in both channels reads -20 LUFS (ITU-R BS.1770)
        s = fx.analyse(stereo(sine(1000, 6, 0.1)), SR)["summary"]
        self.assertAlmostEqual(s["loudness"]["lufs_integrated"], -20.0, delta=0.2)
        self.assertAlmostEqual(s["loudness"]["crest_db"], 3.0, delta=0.1)   # a sine's crest factor

    def test_beating_pair_and_partials(self):
        s = fx.analyse(stereo(sine(1000, 12, 0.2) + sine(1003, 12, 0.2)), SR)["summary"]
        b = s["pitch"]["beating"]
        self.assertTrue(b)
        self.assertAlmostEqual(b[0]["rate"], 3.0, delta=0.05)
        self.assertGreater(b[0]["depth"], 0.9)
        p = fx.analyse(stereo(sine(440, 6, 0.2) + sine(2000, 6, 0.1)), SR)["summary"]["pitch"]
        hz = [g["hz"] for g in p["partials"]]
        self.assertTrue(any(abs(h - 440) < 1 for h in hz) and any(abs(h - 2000) < 2 for h in hz))
        self.assertFalse(p["beating"])                                   # steady tones do not beat

    def test_stereo_flip_found(self):
        x = np.zeros((10 * SR, 2), np.float32)
        x[: 5 * SR, 0] = sine(1000, 5)
        x[: 5 * SR, 1] = sine(1003, 5)                                   # split: one tone per ear
        m = sine(1000, 5) + sine(1003, 5)
        x[5 * SR:, 0] = x[5 * SR:, 1] = 0.5 * m                          # then mono
        flips = fx.analyse(x, SR)["summary"]["stereo"]["flips"]
        self.assertEqual(len(flips), 1)
        self.assertAlmostEqual(flips[0], 5.0, delta=0.3)

    def test_onset_kinds(self):
        x = np.zeros(6 * SR)
        x[SR] = 0.5                                                       # click
        x[2 * SR:2 * SR + 480] = rng.uniform(-0.3, 0.3, 480)              # 10 ms noise burst
        t = np.arange(4800) / SR
        x[3 * SR:3 * SR + 4800] = 0.3 * np.sin(2 * np.pi * 800 * t) * np.minimum(1, np.arange(4800) / 48)   # tone
        on = fx.analyse(stereo(x), SR)["onsets"]
        self.assertEqual([o["kind"] for o in on], ["click", "noise", "tone"])
        self.assertAlmostEqual(on[2]["hz"], 800, delta=10)
        self.assertAlmostEqual(on[1]["length_ms"], 10, delta=2)

    def test_repetition_and_novelty(self):
        bar = np.concatenate([sine(500, 0.5), sine(1500, 0.5)])
        rep = np.tile(bar, 10)                                            # repeats every 1 s
        st = fx.analyse(stereo(rep), SR)["summary"]["structure"]
        self.assertGreater(st["repetition"], 0.9)
        self.assertAlmostEqual(st["repeat_lags"][0]["lag_s"] % 1.0, 0.0, delta=0.01)
        change = np.concatenate([sine(300, 6), rng.uniform(-0.3, 0.3, 6 * SR)])   # one big change at 6 s
        b = fx.analyse(stereo(change), SR)["summary"]["structure"]["boundaries"]
        self.assertTrue(any(abs(x - 6.0) <= 0.5 for x in b))

    def test_silence_still_gets_its_summary_sentences(self):
        from sonic_bin.ears import describe
        from sonic_bin.ears.capture import Capture
        cap = Capture(np.zeros((2 * SR, 2), np.float32), SR, "wav", "silent")
        F = fx.analyse(cap.audio, cap.sr)
        self.assertTrue(describe.bullets(F, cap))


class TestS4Measures(unittest.TestCase):
    """The s4 measures in analyse()'s summary (docs/ears.md)."""
    def test_low_correlation_reads_the_bass_alone(self):
        from tests import s4_signals as S
        t = S.t_(20)
        low = 0.1 * np.sin(2 * np.pi * 80 * t)
        wide = np.column_stack([0.3 * S.band_noise(20, 1500, 2500, 1), 0.3 * S.band_noise(20, 1500, 2500, 2)])
        st = fx.analyse((wide + np.column_stack([low, low])).astype(np.float32), SR)["summary"]["stereo"]
        self.assertGreater(st["low_correlation"], 0.9)                 # the bass is mono ...
        self.assertGreater(st["width"], 0.4)                           # ... under a wide top
        st = fx.analyse(np.column_stack([low, -low]).astype(np.float32), SR)["summary"]["stereo"]
        self.assertLess(st["low_correlation"], -0.8)

    def test_swell_and_loudness_range_and_jumps(self):
        from tests import s4_signals as S
        ld = fx.analyse(S.pad(60, swell_db=10.0), SR)["summary"]["loudness"]
        self.assertGreater(ld["lra_lu"], 6.0)                          # a 10 dB swell, 10-90th percentile
        self.assertGreater(ld["swell_lu"], 3.0)                        # the slow curve moves too
        self.assertLess(ld["max_jump_db"], 2.0)                        # smoothly
        c = S.clicks(30) + 0.01 * np.sin(2 * np.pi * 220 * S.t_(30))
        self.assertGreater(fx.analyse(stereo(c), SR)["summary"]["loudness"]["max_jump_db"], 10.0)

    def test_sub_and_air_shares(self):
        from tests import s4_signals as S
        sub = fx.analyse(stereo(sine(18, 10) + sine(220, 10, 0.1)), SR)["summary"]["spectrum"]
        self.assertGreater(sub["sub25_share"], 0.5)
        air = fx.analyse(stereo(S.band_noise(10, 11000, 20000, 3) * 0.2 + sine(220, 10, 0.05)), SR)["summary"]["spectrum"]
        self.assertGreater(air["air10k_share"], 0.5)
        self.assertLess(air["sub25_share"], 0.01)

    def test_timbral_motion(self):
        t = np.arange(int(30 * SR)) / SR
        sweep = 0.2 * np.sin(2 * np.pi * np.cumsum(300 * 2 ** (2 * (0.5 + 0.5 * np.sin(2 * np.pi * t / 15)))) / SR)
        moving = fx.analyse(stereo(sweep), SR)["summary"]["spectrum"]["timbral_motion_oct"]
        still = fx.analyse(stereo(sine(440, 30)), SR)["summary"]["spectrum"]["timbral_motion_oct"]
        self.assertGreater(moving, 1.0)
        self.assertLess(still, 0.15)


class TestPrune(unittest.TestCase):
    def test_old_audio_goes_everything_else_stays(self):
        from sonic_bin.ears.session import prune
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("20261120-120000_old", "20261201-120000_new"):
                (root / name).mkdir()
                (root / name / "audio.wav").write_bytes(b"x" * 1000)
                (root / name / "summary.md").write_text("s")
            now = time.mktime(time.strptime("20261202-120000", "%Y%m%d-%H%M%S"))
            n, mb = prune(7, root, now)
            self.assertEqual(n, 1)
            self.assertFalse((root / "20261120-120000_old" / "audio.wav").exists())
            self.assertTrue((root / "20261120-120000_old" / "summary.md").exists())
            self.assertTrue((root / "20261201-120000_new" / "audio.wav").exists())


    def test_dream_sources_and_logged_sessions_keep_their_audio(self):
        from sonic_bin.ears.session import protected, prune
        with tempfile.TemporaryDirectory() as tmp:
            root, dreams, log = Path(tmp) / "sessions", Path(tmp) / "dreams", Path(tmp) / "log.md"
            names = ("20261120-120000_plain", "20261120-130000_source", "20261120-140000_logged")
            for name in names:
                (root / name).mkdir(parents=True)
                (root / name / "audio.wav").write_bytes(b"x" * 1000)
            (dreams / "20261207-130940_from-20261120-130000_source").mkdir(parents=True)
            log.write_text("Ben picked `ears/sessions/20261120-140000_logged` over the others.")
            keep = protected(names, dreams, [log, Path(tmp) / "no-such-log.md"])
            self.assertEqual(keep, {"20261120-130000_source", "20261120-140000_logged"})
            now = time.mktime(time.strptime("20261202-120000", "%Y%m%d-%H%M%S"))
            n, mb = prune(7, root, now, keep)
            self.assertEqual(n, 1)
            self.assertFalse((root / names[0] / "audio.wav").exists())
            self.assertTrue((root / names[1] / "audio.wav").exists())
            self.assertTrue((root / names[2] / "audio.wav").exists())


class TestDiskRoom(unittest.TestCase):
    def test_a_nearly_full_disk_stops_the_command_in_plain_words(self):
        from sonic_bin.tools import disk
        disk.room("test", min_gb=0.0)                       # room enough: says nothing
        with self.assertRaises(SystemExit) as stop:
            disk.room("render_styles", min_gb=1e9)
        self.assertIn("render_styles: not started", str(stop.exception))
        self.assertIn("GB free", str(stop.exception))


class TestCaptureAndSession(unittest.TestCase):
    def test_offline_capture_events_line_up_with_heard_onsets(self):
        from sonic_bin.ears.capture import from_offline
        cap = from_offline("test_pattern", 8)
        F = fx.analyse(cap.audio, cap.sr, cap.events)
        ce = F["summary"]["cause_effect"]
        self.assertEqual(ce["heard_as_onsets"], ce["scheduled"])
        heard = np.array([o["t"] for o in F["onsets"]])
        clicks = [e["t"] for e in cap.events if e["kind"] == "onset" and e["layer_name"] == "clicks"]
        err = [np.min(np.abs(heard - t)) for t in clicks]
        self.assertLess(max(err), 1.5 / SR)                               # events are placed where they are heard

    def test_eight_bit_unsigned_wav_reads_at_its_true_level(self):
        from scipy.io import wavfile
        from sonic_bin.ears.capture import from_wav
        u8 = np.round(sine(440, 1.0, 0.5) * 127 + 128).astype(np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "tone8.wav"
            wavfile.write(wav, SR, np.column_stack([u8, u8]))
            cap = from_wav(str(wav))
        self.assertAlmostEqual(float(np.abs(cap.audio).max()), 0.5, delta=0.02)

    def test_an_ambiguous_session_name_is_refused(self):
        from sonic_bin.ears import session
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("20261120-120000_take", "20261121-120000_take"):
                (root / name).mkdir()
                (root / name / "features.json").write_text("{}")
            with mock.patch.object(session, "SESSIONS", root):
                with self.assertRaises(SystemExit):
                    session.resolve("take")
                self.assertEqual(session.resolve("20261121").name, "20261121-120000_take")

    def test_a_full_session_name_resolves_to_its_own_folder_even_with_a_suffixed_twin(self):
        from sonic_bin.ears import session
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("20261122-120000_twin", "20261122-120000_twin-2"):
                (root / name).mkdir()
                (root / name / "features.json").write_text("{}")
            with mock.patch.object(session, "SESSIONS", root):
                self.assertEqual(session.resolve("20261122-120000_twin").name, "20261122-120000_twin")
                self.assertEqual(session.resolve("20261122-120000_twin-2").name, "20261122-120000_twin-2")

    def test_session_files_and_compare(self):
        from sonic_bin.ears import session, compare as cmp
        from sonic_bin.ears.capture import from_offline
        a = session.save(from_offline("test_pattern", 6), "unittest-a")
        b = session.save(from_offline("test_pattern", 6, mutes=["clicks"]), "unittest-b")
        try:
            for f in ("audio.wav", "capture.json", "engine_state.json", "features.json", "summary.md",
                      "spectrogram.png", "waveform.png", "features.png", "selfsimilarity.png", "stereo_rhythm.png"):
                self.assertTrue((a / f).exists(), f)
            out = cmp.compare(str(a), str(b), "unittest")
            rows = {r["metric"]: r for r in json.loads((out / "diff.json").read_text())["rows"]}
            self.assertTrue(rows["click onsets per s"]["meaningful"])     # muting clicks removes clicks
            self.assertLess(rows["click onsets per s"]["b"], rows["click onsets per s"]["a"])
        finally:
            import shutil
            for d in (a, b):
                shutil.rmtree(d, ignore_errors=True)
            shutil.rmtree(out, ignore_errors=True)

    def test_compare_skips_the_stacked_spectrograms_when_one_side_has_none(self):
        from sonic_bin.ears import session, compare as cmp
        from sonic_bin.ears.capture import from_offline
        import shutil
        a = session.save(from_offline("test_pattern", 6), "unittest-na")
        b = session.save(from_offline("test_pattern", 6), "unittest-nb")
        out = None
        try:
            (b / "spectrogram.png").unlink()                                 # a listen made with --no-images
            out = cmp.compare(str(a), str(b), "unittest-noimg")
            self.assertTrue((out / "diff.json").exists())
            self.assertFalse((out / "compare_spectrograms.png").exists())
        finally:
            for d in (a, b):
                shutil.rmtree(d, ignore_errors=True)
            if out is not None:
                shutil.rmtree(out, ignore_errors=True)


class TestEventChunks(unittest.TestCase):
    """IDEAS 38: a live listen fetches its events in chunks, and gets exactly what one answer gave."""

    def test_chunks_add_up_to_the_one_answer(self):
        from sonic_bin.ears.tap import EventRecorder
        rec = EventRecorder(maxlen=1000)
        for i in range(1500):                                   # the oldest 500 are gone
            rec((i * 10 - (15 if i % 7 == 0 else 0), "onset", i))   # almost in time order
        want = rec.since(7000)
        got, start, until, n = [], None, None, 0
        while True:
            r = rec.chunk(7000, start, until, 64, slack=100)
            self.assertLessEqual(len(r["events"]), 64)
            got += r["events"]
            n += 1
            if not r["more"]:
                break
            start, until = r["next"], r["until"]
            rec((99999, "late", 0))                             # arrives meanwhile: not part of this answer
        self.assertEqual(got, want)
        self.assertGreaterEqual(n, len(want) // 64)             # many answers, none longer than asked


class TestLiveTap(unittest.TestCase):
    def test_live_capture_through_shared_memory(self):
        from sonic_bin.config import defaults
        from sonic_bin.ears import capture, tap
        from sonic_bin.engine.audio import Engine, NullStream
        from sonic_bin.engine.piece import PieceInstance
        from sonic_bin.osc.sender import EventPump
        tmp = Path(tempfile.mkdtemp())
        old_dir, old_file = tap.EARS_DIR, tap.LIVE_FILE
        tap.EARS_DIR, tap.LIVE_FILE = tmp, tmp / "live.json"            # never disturb a running sonic-bin
        cfg = defaults()
        eng = Engine(SR, 4096, cfg["safety"])
        stream = NullStream(eng, cfg["audio"])
        pump = EventPump(eng, stream, dict(cfg["osc"]), None)
        lt = tap.LiveTap(eng)
        try:
            stream.start()
            pump.start()
            lt.start(pump)
            eng.commands.push("play", PieceInstance("test_pattern", None, SR, cfg["safety"]))
            time.sleep(0.6)
            with mock.patch.object(tap, "EVENTS_CHUNK", 25):     # many small chunks (IDEAS 38)
                cap = capture.from_live(3.0, progress=False)
            self.assertAlmostEqual(cap.seconds, 3.0, delta=0.01)
            self.assertEqual(cap.state_start["piece"]["name"], "test_pattern")
            F = fx.analyse(cap.audio, cap.sr, cap.events)
            ce = F["summary"]["cause_effect"]
            self.assertGreater(ce["scheduled"], 30)
            self.assertEqual(ce["heard_as_onsets"], ce["scheduled"])     # live events line up with the audio
            heard = np.array([o["t"] for o in F["onsets"]])
            clicks = [e["t"] for e in cap.events if e["kind"] == "onset" and e["layer_name"] == "clicks"]
            self.assertLess(max(np.min(np.abs(heard - t)) for t in clicks), 2 / SR)
            med, worst = stream.load_stats()
            self.assertLess(worst, 0.5)                                    # the tap costs the audio thread nothing visible
        finally:
            lt.stop()
            pump.stop()
            stream.stop()
            tap.EARS_DIR, tap.LIVE_FILE = old_dir, old_file
        self.assertFalse((tmp / "live.json").exists())


class Goniometer(unittest.TestCase):
    def test_only_negative_low_end_correlation_is_out_of_phase(self):
        import matplotlib.axes
        from types import SimpleNamespace
        from sonic_bin.ears import plots
        cap = SimpleNamespace(audio=rng.standard_normal((4000, 2)))
        real_text = matplotlib.axes.Axes.text
        for lc, word in ((0.9, "solid"), (0.5, "LOOSE"), (0.1, "SMEARED"), (-0.6, "OUT OF PHASE")):
            F = {"summary": {"stereo": {"correlation": 0.1, "width": 0.5, "low_correlation": lc}},
                 "onsets": [], "rhythm_detail": {}}
            texts = []

            def spy(self, x, y, s, *a, **k):
                texts.append(str(s))
                return real_text(self, x, y, s, *a, **k)
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(matplotlib.axes.Axes, "text", spy):
                plots.goniometer(cap, F, Path(tmp) / "g.png")
            line = next(t for t in texts if t.startswith("correlation"))
            self.assertTrue(line.endswith(word), (lc, line))


if __name__ == "__main__":
    unittest.main()
