"""Phase 3 tests: GUI state, headless drawing, non-blocking bridge, command routing."""
import os
import time
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.gui.app import GuiState, Renderer, tree_layout
from sonic_bin.gui.bridge import GuiBridge


def snap(**kw):
    d = dict(piece="test_pattern", bpm=120.0, playing=True, panicking=False,
             layers=["sine", "clicks", "noise"], mutes=[], section=None, pending=None, pieces=["test_pattern"],
             slot=0, auto=False, bars_left=None, warn=[], evo=None, td=None, tension=None, regulation="", event=None)
    d.update(kw)
    return d


ROWS = [dict(wire="motion \u2192 density", pic=0.8, shift=0.06, sound=0.55, damp=1.0),
        dict(wire="brightness \u2192 silence", pic=0.3, shift=0.04, sound=None, damp=0.4)]
TD = dict(linked=True, on=True, coupling=0.5, rows=ROWS,
          events=[(3.0, "motion \u2192 density turned down to 0.50"), (40.0, "picture linked")])
EVO = dict(ready=True, id="g00042", generation=7, turn=(12.5, 32), bookmarked=False)
TREE = [["g00001", "", "", 1, False], ["g00010", "g00001", "", 3, False], ["g00040", "g00010", "", 6, True],
        ["g00041", "g00010", "g00001", 6, True], ["g00042", "g00040", "", 7, True]]


class TestGuiState(unittest.TestCase):
    def test_feedback_rows_trace_and_flash(self):
        st = GuiState()
        for i in range(10):                                  # 2 s of snapshots at 30 Hz-ish
            rows = [dict(r, damp=r["damp"] * (0.5 if i >= 8 and r is ROWS[0] else 1.0)) for r in ROWS]
            st.on_snap(snap(td=dict(TD, rows=rows)), now=i * 0.21)
        self.assertEqual(len(st.trace["motion \u2192 density"]), 10)
        self.assertIn("motion \u2192 density", st.damp_flash)            # turned down: flashes
        self.assertNotIn("brightness \u2192 silence", st.damp_flash)


    def test_onsets_light_their_layer(self):
        s = GuiState()
        s.on_snap(snap())
        s.on_osc("/sonicbin/onset", [1, 0.8], 2.0)
        self.assertEqual((s.vel[1], s.flash[1]), (0.8, 2.0))

    def test_piece_change_resets(self):
        s = GuiState()
        s.on_osc("/sonicbin/piece", ["a", 1, 120.0], 0)
        s.on_osc("/sonicbin/onset", [0, 0.5], 0)
        s.on_osc("/sonicbin/piece", ["b", 1, 90.0], 0)
        self.assertEqual(s.flash, {})
        self.assertEqual(s.piece, "b")

    def test_cut_and_section(self):
        s = GuiState()
        s.on_osc("/sonicbin/cut", [1], 0)
        self.assertTrue(s.cut)
        s.on_osc("/sonicbin/cut", [0], 0)
        self.assertFalse(s.cut)
        s.on_osc("/sonicbin/section", [2, "drift"], 0)
        self.assertEqual(s.section, (2, "drift"))


class TestTreeLayout(unittest.TestCase):
    def test_line_of_descent_shares_a_row_and_siblings_branch_below(self):
        row, n = tree_layout(TREE)
        self.assertEqual(n, 2)                                  # two leaves: g00041, g00042
        self.assertEqual(row["g00001"], row["g00010"])
        self.assertEqual(row["g00010"], row["g00040"])
        self.assertEqual(row["g00040"], row["g00042"])
        self.assertNotEqual(row["g00041"], row["g00042"])

    def test_orphans_are_roots(self):
        row, n = tree_layout([["a", "gone", "", 4, True], ["b", "", "", 5, True]])
        self.assertEqual((sorted(row.values()), n), ([0, 1], 2))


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
        full = dict(evo=EVO, td=TD, tension=[0.1, 0.3, 0.2] * 50,
                    regulation="frozen", event=(12.0, "regulator density rewired"), section=(1, "b", 3))
        cases = [snap(mutes=["noise"], warn=["something went wrong"], section=(1, "b", 3), pending="next",
                      auto=True, bars_left=3),
                 snap(**full), snap(**dict(full, evo=dict(EVO, id=None, turn=None, ready=False))),
                 snap(**dict(full, evo=dict(EVO, turn=None), playing=False)), snap(layers=[], panicking=True)]
        for d in cases:
            st = GuiState()
            st.on_snap(d)
            st.on_tree(TREE if d.get("evo") else [])
            st.on_osc("/sonicbin/onset", [0, 0.25], 0)
            for ui in ({}, {"hide": True}, {"menu": True}, {"help": True}):
                for size in ((1280, 720), (640, 400), (1920, 1080), (400, 900)):
                    self.draw(st, ui, size, accent="#ff2a2a")

    def test_warning_and_panic_stay_through_a_cut(self):
        st = GuiState()
        st.on_snap(snap(warn=["MUTED: runaway"]))
        st.on_osc("/sonicbin/cut", [1], 0)
        a = self.draw(st, {})
        self.assertGreater(a.max(), 200)          # the warning is drawn bright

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
            self.assertIsNone(d["evo"])                  # handwritten piece: no organism, no tree
            self.assertIsNone(s.tree_message(0.0))
        finally:
            s.stop()


if __name__ == "__main__":
    unittest.main()
