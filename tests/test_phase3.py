"""Phase 3 tests: GUI state, headless drawing, non-blocking bridge, command routing."""
import os
import time
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.gui.app import GuiState, Renderer
from sonic_bin.gui.bridge import GuiBridge


def snap(**kw):
    d = dict(piece="test_pattern", seed=1, bpm=120.0, playing=True, panicking=False, steps_per_bar=16,
             layers=["sine", "clicks", "noise"], mutes=[], section=None, pending=None, pieces=["test_pattern"],
             hold=(0.5, 0.3), rms=(0.1, 0.1), warn=[], xruns=0, cpu=0.04, device="x", osc="osc",
             scope=np.zeros((2048, 2), np.float32).tobytes(), sr=48000)
    d.update(kw)
    return d


class TestGuiState(unittest.TestCase):
    def test_onsets_land_on_current_step_and_bars_roll(self):
        s = GuiState()
        s.on_snap(snap())
        s.on_osc("/sonicbin/step", [0, 0], 0)
        s.on_osc("/sonicbin/onset", [1, 0.8], 0)
        s.on_osc("/sonicbin/step", [5, 0], 0)
        s.on_osc("/sonicbin/onset", [2, 0.3], 0)
        self.assertEqual(s.cur[1][0], 0.8)
        self.assertEqual(s.cur[2][5], 0.3)
        s.on_osc("/sonicbin/step", [0, 1], 0)       # new bar
        self.assertEqual(s.prev[1][0], 0.8)
        self.assertNotIn(1, s.cur)

    def test_piece_change_resets(self):
        s = GuiState()
        s.on_osc("/sonicbin/piece", ["a", 1, 120.0], 0)
        s.on_osc("/sonicbin/onset", [0, 0.5], 0)
        s.on_osc("/sonicbin/bits", ["101"], 0)
        s.on_osc("/sonicbin/piece", ["b", 1, 90.0], 0)
        self.assertEqual(s.cur, {})
        self.assertEqual(s.bits, "")
        self.assertEqual((s.piece, s.bpm), ("b", 90.0))

    def test_cut_and_section(self):
        s = GuiState()
        s.on_osc("/sonicbin/cut", [1], 0)
        self.assertTrue(s.cut)
        s.on_osc("/sonicbin/cut", [0], 0)
        self.assertFalse(s.cut)
        s.on_osc("/sonicbin/section", [2, "drift"], 0)
        self.assertEqual(s.section, (2, "drift"))


class TestDraw(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import pygame
        pygame.init()
        cls.pg = pygame

    def draw(self, st, ui, size=(1280, 720), accent=""):
        surf = self.pg.Surface(size)
        Renderer(accent).draw(surf, st, dict(ui, now=0.0))
        return self.pg.surfarray.array3d(surf)

    def test_draws_before_any_message(self):
        self.draw(GuiState(), {})                  # window opens before the engine has said anything

    def test_all_modes_draw(self):
        st = GuiState()
        st.on_snap(snap(mutes=["noise"], warn=["something went wrong"], section=(1, "b", 3), pending="next"))
        st.on_osc("/sonicbin/bits", ["1011001"], 0)
        st.on_osc("/sonicbin/onset", [0, 0.25], 0)
        for ui in ({}, {"hide": True}, {"menu": True}):
            for size in ((1280, 720), (640, 400), (1920, 1080)):
                self.draw(st, ui, size, accent="#ff2a2a")

    def test_cut_blanks_screen(self):
        st = GuiState()
        st.on_snap(snap())
        st.on_osc("/sonicbin/cut", [1], 0)
        a = self.draw(st, {})
        self.assertLess(a.max(), 80)              # only a dim frame line

    def test_monochrome_without_accent(self):
        st = GuiState()
        st.on_snap(snap(warn=["error"]))
        a = self.draw(st, {}).reshape(-1, 3)
        self.assertTrue(np.all(a[:, 0] == a[:, 1]) and np.all(a[:, 1] == a[:, 2]))

    def test_hide_removes_text(self):
        st = GuiState()
        st.on_snap(snap())
        shown = self.draw(st, {})
        hidden = self.draw(st, {"hide": True})
        self.assertLess((hidden > 0).sum(), (shown > 0).sum())


class TestBridge(unittest.TestCase):
    def test_send_never_blocks_when_window_is_not_reading(self):
        b = GuiBridge(defaults()["gui"])           # never started: nobody reads the queue
        t = time.perf_counter()
        for i in range(6000):
            b.send(("osc", "/sonicbin/step", [i, 0]))
        self.assertLess(time.perf_counter() - t, 1.0)
        self.assertGreater(b.dropped, 0)
        b.to_gui.cancel_join_thread()
        b.from_gui.cancel_join_thread()


class TestSessionCommands(unittest.TestCase):
    def test_window_commands_reach_engine(self):
        from sonic_bin.app import Session
        cfg = defaults()
        cfg["audio"]["device"] = "none"
        cfg["osc"]["enabled"] = False
        s = Session(cfg, "test_pattern")
        s.start()
        try:
            time.sleep(0.3)
            s.handle(("mute", "clicks", True))
            s.handle(("section", 1))
            time.sleep(0.1)
            self.assertIn("clicks", s.engine.mutes)
            s.handle(("seed",))
            time.sleep(0.05)
            self.assertNotEqual(s.seed, 1)
            s.handle(("panic",))
            time.sleep(0.2)
            self.assertFalse(s.engine.playing)
            s.handle(("play_toggle",))
            time.sleep(0.1)
            self.assertTrue(s.engine.playing)
            s.handle(("quit",))
            self.assertTrue(s.quit_requested)
            d = s.snapshot([])
            self.assertEqual(d["layers"], ["sine", "clicks", "noise"])
            self.assertEqual(len(d["scope"]), 2048 * 2 * 4)
        finally:
            s.stop()


if __name__ == "__main__":
    unittest.main()
