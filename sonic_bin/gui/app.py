"""Presentation window (runs in its own process; see bridge.py).

Black background, white monospace, 1 px lines, no colour except one optional
accent. Shows piece / seed / BPM / section, a step grid per layer, the live
bit pattern, a thin stereo level meter, an oscilloscope and a spectrum strip.

Keys: Space play/stop · 1-9 piece (next bar) · <- -> section · R new seed ·
      M mute menu · P panic · F fullscreen · H hide text · A auto-advance ·
      Z freeze self-regulation · X reset it to defaults · Esc quit
"""
from __future__ import annotations

import math
import os
import queue
import time

import numpy as np

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


def gray(v: float):
    c = int(max(0, min(255, v * 255)))
    return (c, c, c)


def parse_colour(s: str):
    s = (s or "").strip().lstrip("#")
    if len(s) != 6:
        return None
    try:
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


class GuiState:
    """Everything the window shows; updated from messages only (no drawing here)."""

    def __init__(self):
        self.snap: dict = {}
        self.piece = ""
        self.seed = 0
        self.bpm = 0.0
        self.step = 0
        self.bar = 0
        self.bits = ""
        self.cut = False
        self.section: tuple | None = None
        self.steps = 16
        self.cur: dict = {}       # layer -> velocities this bar
        self.prev: dict = {}      # layer -> velocities last bar
        self.vmax: dict = {}      # layer -> loudest velocity seen (for brightness)
        self.flash: dict = {}     # layer -> time of last onset
        self.freq: dict = {}
        self.scope = np.zeros((2048, 2), np.float32)
        self.sr = 48000

    def _row(self, d, layer):
        r = d.get(layer)
        if r is None or len(r) != self.steps:
            r = np.zeros(self.steps)
            d[layer] = r
        return r

    def _roll(self):
        self.prev = self.cur
        self.cur = {}

    def on_osc(self, addr: str, args: list, now: float):
        if addr == "/sonicbin/step":
            st, bar = int(args[0]), int(args[1])
            if bar != self.bar or st < self.step:
                self._roll()
            self.step, self.bar = st, bar
        elif addr == "/sonicbin/onset":
            layer, v = int(args[0]), float(args[1])
            row = self._row(self.cur, layer)
            i = self.step % self.steps
            row[i] = max(row[i], v)
            self.vmax[layer] = max(self.vmax.get(layer, 0.0), v)
            self.flash[layer] = now
        elif addr == "/sonicbin/bits":
            self.bits = str(args[0])
        elif addr == "/sonicbin/cut":
            self.cut = bool(int(args[0]))
        elif addr == "/sonicbin/section":
            self.section = (int(args[0]), str(args[1]))
        elif addr == "/sonicbin/freq":
            self.freq[int(args[0])] = float(args[1])
        elif addr == "/sonicbin/piece":
            name = str(args[0])
            if name != self.piece or int(args[1]) != self.seed:
                self.cur, self.prev, self.vmax, self.freq = {}, {}, {}, {}
                self.bits = ""
                self.section = None
            self.piece, self.seed, self.bpm = name, int(args[1]), float(args[2])

    def on_snap(self, d: dict):
        self.snap = d
        spb = int(d.get("steps_per_bar", 16))
        if spb != self.steps:
            self.steps = spb
            self.cur, self.prev = {}, {}
        self.sr = d.get("sr", 48000)
        sc = d.get("scope")
        if sc:
            self.scope = np.frombuffer(sc, np.float32).reshape(-1, 2)
        if not self.piece:
            self.piece = d.get("piece", "")
            self.seed = d.get("seed", 0)
        if d.get("section") is not None and self.section is None:
            self.section = tuple(d["section"][:2])
        if not d.get("playing"):
            self.cut = False


class Renderer:
    """Draws a GuiState onto a pygame surface."""

    def __init__(self, accent: str = ""):
        import pygame
        self.pg = pygame
        self.accent = parse_colour(accent)
        self._fonts: dict = {}
        self._text: dict = {}
        self._spec_map = None

    # --- text -------------------------------------------------------------------------
    def font(self, px: int):
        px = max(8, int(px))
        f = self._fonts.get(px)
        if f is None:
            f = self.pg.font.SysFont("menlo,consolas,dejavusansmono,liberationmono,couriernew,monospace", px)
            self._fonts[px] = f
        return f

    def text(self, surf, s, x, y, px, colour=WHITE, anchor="tl"):
        key = (s, int(px), colour)
        img = self._text.get(key)
        if img is None:
            if len(self._text) > 600:
                self._text.clear()
            img = self.font(px).render(s, True, colour)
            self._text[key] = img
        w, h = img.get_size()
        if anchor[1] == "r":
            x -= w
        if anchor[0] == "b":
            y -= h
        surf.blit(img, (int(x), int(y)))
        return w, h

    # --- frame ----------------------------------------------------------------------------
    def draw(self, surf, st: GuiState, ui: dict):
        pg = self.pg
        W, H = surf.get_size()
        surf.fill(BLACK)
        hide = ui.get("hide", False)
        now = ui.get("now", time.perf_counter())
        acc = self.accent or WHITE
        m = int(min(W, H) * 0.04)
        fs = max(11, int(H * 0.019))       # small text
        fm = max(13, int(H * 0.028))       # medium
        fb = max(18, int(H * 0.058))       # big
        snap = st.snap

        if st.cut:
            # silence cut: the screen goes dark too, only the frame remains
            pg.draw.rect(surf, gray(0.25), (m // 2, m // 2, W - m, H - m), 1)
            return

        # header ------------------------------------------------------------
        y = m
        if not hide:
            self.text(surf, "sonic-bin", m, y, fm)
            state = "PANIC" if snap.get("panicking") else ("PLAY" if snap.get("playing") else "STOP")
            right = f"{state}   bar {st.bar:04d}   step {st.step + 1:02d}/{st.steps:02d}"
            self.text(surf, right, W - m, y, fm, acc if state == "PANIC" else WHITE, "tr")
            sub = []
            if snap.get("auto"):
                left = snap.get("bars_left")
                sub.append("auto" + (f"  {left} bar{'s' if left != 1 else ''} left" if left is not None else ""))
            if snap.get("pending"):
                sub.append(f"next bar -> {snap['pending']}")
            if sub:
                self.text(surf, "   ".join(sub), W - m, y + fm * 1.4, fs, gray(0.7), "tr")
        y += int(fm * 1.6)
        pg.draw.line(surf, gray(0.5), (m, y), (W - m, y), 1)
        y += int(fm * 0.9)

        # piece info ---------------------------------------------------------------
        if not hide:
            self.text(surf, st.piece or snap.get("piece", ""), m, y, fb)
            sec = ""
            if st.section is not None:
                total = snap.get("section", (0, "", 0))
                n = total[2] if total else 0
                sec = f"   section {st.section[0] + 1}/{n}  {st.section[1]}"
            info = f"seed {st.seed}   {st.bpm:g} bpm{sec}"
            evo = snap.get("evo")
            if evo:
                if evo.get("id"):
                    info = (f"generation {evo['generation']}   fitness {evo['fitness']}   "
                            f"population {evo['population']}   born {evo['births']}"
                            + ("   bookmarked" if evo.get("bookmarked") else ""))
                else:
                    info = "evolution: pre-listening the founders..."
                if evo.get("flash"):
                    self.text(surf, evo["flash"][:120], W - m, y + fb * 0.35, fs, acc if self.accent else WHITE, "tr")
            self.text(surf, info, m, y + fb * 1.25, fs, gray(0.7))
        y += int(fb * 1.25 + fs * 2.6)

        # step grid ------------------------------------------------------------------------
        layers = snap.get("layers", [])
        mutes = set(snap.get("mutes", []))
        n_rows = max(1, len(layers))
        label_w = 0 if hide else int(W * 0.17)
        gx0 = m + label_w
        gw = W - m - gx0
        steps = st.steps
        cw = gw / steps
        grid_bottom = int(H * 0.62)
        rh = min((grid_bottom - y) / n_rows, cw * 0.9, H * 0.085)
        cell_h = max(3, int(rh * 0.66))
        gap = max(2, int(cw * 0.12))
        for r, name in enumerate(layers):
            ry = int(y + r * rh)
            muted = name in mutes
            base = 0.35 if muted else 1.0
            if not hide:
                fl = now - st.flash.get(r, -10)
                lab_col = gray(base * (1.0 if fl < 0.06 else 0.75))
                self.text(surf, f"{r}", m, ry + (cell_h - fs) // 2, fs, gray(0.5 * base))
                self.text(surf, name + ("  (muted)" if muted else ""), m + fs * 1.6, ry + (cell_h - fs) // 2, fs, lab_col)
            cur = st.cur.get(r)
            prev = st.prev.get(r)
            vmax = st.vmax.get(r, 1.0) or 1.0
            for i in range(steps):
                cx = int(gx0 + i * cw)
                rect = (cx, ry, max(1, int(cw - gap)), cell_h)
                v = 0.0
                ghost = False
                if cur is not None and len(cur) == steps and cur[i] > 0:
                    v = cur[i]
                elif prev is not None and len(prev) == steps and prev[i] > 0 and i > st.step:
                    v, ghost = prev[i], True       # last bar's hit, not yet reached this bar
                if v > 0:
                    b = (0.35 + 0.65 * min(1.0, v / vmax)) * base * (0.28 if ghost else 1.0)
                    pg.draw.rect(surf, gray(b), rect, 0)
                else:
                    pg.draw.rect(surf, gray(0.18 * base), rect, 1)
        # playhead
        if layers:
            px = int(gx0 + (st.step % steps) * cw)
            yb = int(y + n_rows * rh)
            pg.draw.line(surf, acc, (px, yb), (px + max(1, int(cw - gap)), yb), 1)
            pg.draw.line(surf, acc, (px, y - 6), (px + max(1, int(cw - gap)), y - 6), 1)
        y = int(y + n_rows * rh) + int(fs * 1.4)

        # bit pattern ---------------------------------------------------------------------
        bits = st.bits
        if bits:
            bx = gx0
            if not hide:
                self.text(surf, "bits", m, y, fs, gray(0.5))
                self.text(surf, bits, m + fs * 4, y, fs, WHITE)
            bw = min(cw, gw / max(1, len(bits)))
            bh = max(3, int(fs * 0.8))
            for i, c in enumerate(bits):
                rect = (int(bx + i * bw), y + 2, max(1, int(bw - gap)), bh)
                pg.draw.rect(surf, WHITE if c == "1" else gray(0.25), rect, 0 if c == "1" else 1)
        y += int(fs * 1.9)

        # level meters ----------------------------------------------------------------------
        hold = snap.get("hold", (0.0, 0.0))
        sp = max(8, int(fs * 0.75))
        for ch, lv in enumerate(hold):
            my = y + ch * sp
            if not hide:
                self.text(surf, "LR"[ch], m, my - (fs - 3) // 2 - 1, max(9, fs - 3), gray(0.5))
            x0, x1 = gx0, W - m
            pg.draw.line(surf, gray(0.2), (x0, my), (x1, my), 1)
            db = 20 * math.log10(max(lv, 1e-9))
            frac = max(0.0, min(1.0, (db + 60) / 60))
            if frac > 0:
                over = db > -1.5
                pg.draw.line(surf, acc if over else WHITE, (x0, my), (int(x0 + frac * (x1 - x0)), my), 3)
        if not hide:
            for d in (-48, -24, -12, -6, 0):
                tx = int(gx0 + (d + 60) / 60 * (W - m - gx0))
                pg.draw.line(surf, gray(0.35), (tx, y + sp + 4), (tx, y + sp + 7), 1)
                self.text(surf, f"{d}", tx, y + sp + 8, max(9, fs - 3), gray(0.4), "tr" if d == 0 else "tl")
        y += int(sp + fs * 2.2)

        # cybernetics panel (pieces that listen to themselves) ------------------------------
        cyb = snap.get("cyber")
        if cyb:
            ph = int(H * 0.17)
            self._cyber_panel(surf, cyb, (m, y, W - 2 * m, ph), hide, fs, acc)
            y += ph + int(fs * 1.0)

        # scope + spectrum ---------------------------------------------------------------------
        warn = [] if hide else (snap.get("warn") or [])
        foot = 0 if hide else int(fs * (3.6 if warn else 2.2))
        sy0, sy1 = y, H - m - foot
        if sy1 - sy0 > 20:
            mid = W // 2
            self._scope(surf, st, (m, sy0, mid - m - m // 2, sy1 - sy0), hide, fs)
            self._spectrum(surf, st, (mid + m // 2, sy0, W - m - mid - m // 2, sy1 - sy0), hide, fs)

        # footer -------------------------------------------------------------------------------
        if not hide:
            fy = H - m
            pieces = snap.get("pieces", [])
            x = m
            slot = snap.get("slot")
            if snap.get("evo"):
                ev = snap["evo"]
                pieces = []
                line = ev.get("event") or ""
                if ev.get("taste") and ev.get("taste_pred") is not None and not ev["taste"].startswith("no votes"):
                    line = f"taste: {ev['taste']}   (this one: {ev['taste_pred']:.0%})"
                    if not ev.get("taste_weight"):
                        line += "   not steering yet"
                self.text(surf, ("evolving   " + line)[:120], m, fy, fs, gray(0.55), "bl")
            for i, p in enumerate(pieces[:9]):
                current = (i == slot) if slot is not None else (p == st.piece)
                col = WHITE if current else gray(0.45)
                w, _ = self.text(surf, f"{i + 1} {p}", x, fy, fs, col, "bl")
                x += w + fs * 2
            self.text(surf, snap.get("osc", "")[:90], W - m, fy, fs, gray(0.4), "br")
            if warn:
                # notes / errors get their own line above the footer, cut to fit the width
                msg = warn[0]
                maxw = W - 2 * m
                while msg and self.font(fs).size(msg)[0] > maxw:
                    msg = msg[:-4] + "…"
                self.text(surf, msg, W - m, fy - int(fs * 1.4), fs, acc if self.accent else WHITE, "br")

        if ui.get("menu"):
            self._mute_menu(surf, st, fm, fs, acc)

    def _scope(self, surf, st, box, hide, fs):
        pg = self.pg
        x, y, w, h = box
        pg.draw.rect(surf, gray(0.3), box, 1)
        if not hide:
            self.text(surf, "scope 21 ms", x + 4, y + 3, max(9, fs - 3), gray(0.4))
        n = 1024
        sc = st.scope[-n:]
        cols = max(2, w - 2)
        k = max(1, n // cols)
        cols = n // k
        cy = y + h / 2
        amp = h / 2 - 2
        for ch, col in ((1, gray(0.45)), (0, WHITE)):
            seg = sc[:cols * k, ch].reshape(cols, k)
            lo, hi = seg.min(axis=1), seg.max(axis=1)
            xs = x + 1 + np.arange(cols) * (w - 2) / cols
            pts = np.empty((cols * 2, 2))
            pts[0::2, 0] = xs
            pts[1::2, 0] = xs
            pts[0::2, 1] = cy - np.clip(hi, -1, 1) * amp
            pts[1::2, 1] = cy - np.clip(lo, -1, 1) * amp
            pg.draw.lines(surf, col, False, pts.tolist(), 1)

    def _spectrum(self, surf, st, box, hide, fs):
        pg = self.pg
        x, y, w, h = box
        pg.draw.rect(surf, gray(0.3), box, 1)
        sr = st.sr
        N = 2048
        mono = st.scope[-N:].astype(np.float64).mean(axis=1)
        if self._spec_map is None or self._spec_map[0] != (w, sr):
            win = np.hanning(N)
            cols = max(2, w - 2)
            f = 20.0 * (sr / 2 / 20.0) ** (np.arange(cols + 1) / cols)
            b = np.clip((f / sr * N).astype(int), 1, N // 2)
            self._spec_map = ((w, sr), win, b, f)
        _, win, b, f = self._spec_map
        mag = np.abs(np.fft.rfft(mono * win)) / (N / 4)
        db = 20 * np.log10(np.maximum(mag, 1e-9))
        # loudest bin in each pixel column's frequency range (log scale, 20 Hz - Nyquist)
        cm = np.maximum.reduceat(db, b[:-1])
        vals = np.clip((cm + 110) / 100, 0, 1)
        xs = x + 1 + np.arange(len(vals)) * (w - 2) / len(vals)
        ys = y + h - 1 - vals * (h - 2)
        pg.draw.lines(surf, WHITE, False, np.column_stack([xs, ys]).tolist(), 1)
        # frequency ticks (16 kHz marks the reduced-level zone)
        for fq, lab in ((100, "100"), (1000, "1k"), (10000, "10k"), (16000, "16k")):
            if fq >= sr / 2:
                continue
            tx = x + 1 + math.log(fq / 20.0) / math.log(sr / 2 / 20.0) * (w - 2)
            pg.draw.line(surf, gray(0.3), (tx, y + h - 4), (tx, y + h - 1), 1)
            if not hide:
                self.text(surf, lab, tx + 2, y + h - 3, max(9, fs - 3), gray(0.4), "bl")
        if not hide:
            self.text(surf, "spectrum", x + 4, y + 3, max(9, fs - 3), gray(0.4))

    def _cyber_panel(self, surf, cyb, box, hide, fs, acc):
        """Sensors (bar + target band), effectors (small bars), 60 s tension line with step changes."""
        pg = self.pg
        x, y, w, h = box
        small = max(9, fs - 3)
        colw = w // 3
        # sensors
        sens = cyb.get("sensors", {})
        tg = cyb.get("targets", {})
        names = list(sens)
        rowh = h / max(1, len(names))
        lab = 0 if hide else int(fs * 6)
        for i, name in enumerate(names):
            ry = int(y + i * rowh + rowh / 2)
            if not hide:
                self.text(surf, name, x, ry - small // 2 - 1, small, gray(0.55))
            x0, x1 = x + lab, x + colw - fs
            pg.draw.line(surf, gray(0.2), (x0, ry), (x1, ry), 1)
            v = max(0.0, min(1.0, sens[name]))
            pg.draw.line(surf, WHITE, (x0, ry), (int(x0 + v * (x1 - x0)), ry), 3)
            if name in tg:
                t, tol = tg[name]
                a, b = int(x0 + max(0, t - tol) * (x1 - x0)), int(x0 + min(1, t + tol) * (x1 - x0))
                inside = abs(v - t) <= tol
                col = gray(0.7) if inside else acc
                pg.draw.line(surf, col, (a, ry - 5), (a, ry + 5), 1)
                pg.draw.line(surf, col, (b, ry - 5), (b, ry + 5), 1)
                pg.draw.line(surf, col, (a, ry - 5), (b, ry - 5), 1)
        # effectors
        effs = cyb.get("effectors", {})
        ex = x + colw
        n = max(1, len(effs))
        rowh2 = h / n
        lab2 = 0 if hide else int(fs * 8)
        for i, (name, v) in enumerate(effs.items()):
            ry = int(y + i * rowh2 + rowh2 / 2)
            if not hide:
                self.text(surf, name[:14], ex, ry - small // 2 - 1, small, gray(0.55))
            x0, x1 = ex + lab2, ex + colw - fs
            pg.draw.rect(surf, gray(0.25), (x0, ry - 2, x1 - x0, 5), 1)
            pg.draw.rect(surf, gray(0.8), (x0, ry - 2, max(1, int(v * (x1 - x0))), 5), 0)
        # tension over the last 60 s
        tx, tw = x + 2 * colw, colw
        pg.draw.rect(surf, gray(0.3), (tx, y, tw, h), 1)
        ten = cyb.get("tension", [])
        if len(ten) > 1:
            pts = [(tx + 1 + (tw - 2) * (1 - (len(ten) - 1 - k) * 0.2 / 60), y + h - 2 - v * (h - 4))
                   for k, v in enumerate(ten)]
            pts = [(max(tx + 1, px), py) for px, py in pts]
            pg.draw.lines(surf, WHITE, False, pts, 1)
        for ago in cyb.get("marks", []):
            mx = int(tx + tw - 1 - ago / 60 * (tw - 2))
            pg.draw.line(surf, acc, (mx, y + 1), (mx, y + h - 2), 1)
        if not hide:
            state = "FROZEN" if cyb.get("frozen") else ("RESET" if cyb.get("resetting") else "")
            self.text(surf, "tension 60 s" + (f"   {state}" if state else ""), tx + 4, y + 3, small, gray(0.5))
            last = cyb.get("last", "")
            if last:
                self.text(surf, last[:int(tw / (small * 0.62))], tx + 4, y + h - small - 3, small, gray(0.5))

    def _mute_menu(self, surf, st, fm, fs, acc):
        pg = self.pg
        W, H = surf.get_size()
        layers = st.snap.get("layers", [])
        mutes = set(st.snap.get("mutes", []))
        bw = int(W * 0.34)
        bh = int(fm * 3 + (len(layers) + 2) * fs * 1.6)
        bx, by = (W - bw) // 2, (H - bh) // 2
        pg.draw.rect(surf, BLACK, (bx, by, bw, bh), 0)
        pg.draw.rect(surf, WHITE, (bx, by, bw, bh), 1)
        self.text(surf, "MUTE", bx + fs, by + fs, fm)
        yy = by + fs + fm * 1.8
        for i, name in enumerate(layers[:9]):
            on = name in mutes
            self.text(surf, f"{i + 1}  [{'x' if on else ' '}]  {name}", bx + fs, yy, fs, gray(0.5) if on else WHITE)
            yy += fs * 1.6
        self.text(surf, "1-9 toggle   m / esc close", bx + fs, by + bh - fs * 1.8, fs, gray(0.5))


def main(to_gui, from_gui, cfg: dict, max_frames: int | None = None):
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    import pygame
    pygame.init()
    pygame.display.set_caption("sonic-bin")
    size = (int(cfg.get("width", 1280)), int(cfg.get("height", 720)))
    full = bool(cfg.get("fullscreen", False))

    # A pygame.Window with allow_high_dpi draws at the screen's real resolution
    # (2x on Retina), so text is sharp and 1 px lines are true hairlines.
    win = None
    if hasattr(pygame, "Window"):
        try:
            win = pygame.Window("sonic-bin", size, allow_high_dpi=True, resizable=True)
        except Exception:
            win = None

    def make_window(fullscreen):
        if win is not None:
            if fullscreen:
                win.set_fullscreen(desktop=True)
            else:
                win.set_windowed()
            return win.get_surface()
        if fullscreen:
            return pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        return pygame.display.set_mode(size, pygame.RESIZABLE)

    def surface():
        return win.get_surface() if win is not None else pygame.display.get_surface()

    def present():
        if win is not None:
            win.flip()
        else:
            pygame.display.flip()

    screen = make_window(full) if (full or win is None) else win.get_surface()
    pygame.mouse.set_visible(not full)
    rend = Renderer(cfg.get("accent", ""))
    st = GuiState()
    ui = {"hide": False, "menu": False}
    clock = pygame.time.Clock()
    fps = int(cfg.get("fps", 60))
    parent = os.getppid()

    def send(cmd):
        try:
            from_gui.put_nowait(cmd)
        except Exception:
            pass

    # testing hook: SONICBIN_GUI_SCRIPT="1.5:m,2.0:3,..." presses keys at those times (s after
    # start); SONICBIN_GUI_SHOTS=<dir> saves a screenshot 0.3 s after each scripted key.
    script = []
    for item in filter(None, os.environ.get("SONICBIN_GUI_SCRIPT", "").split(",")):
        t, name = item.split(":")
        script.append((float(t), name))
    shots_dir = os.environ.get("SONICBIN_GUI_SHOTS")
    shots = [(t + 0.3, f"{i:02d}_{name}") for i, (t, name) in enumerate(script)] if shots_dir else []
    keymap = {"space": pygame.K_SPACE, "esc": pygame.K_ESCAPE, "left": pygame.K_LEFT, "right": pygame.K_RIGHT}
    t_start = time.perf_counter()

    frames = 0
    running = True
    while running:
        now = time.perf_counter()
        while script and now - t_start >= script[0][0]:
            name = script.pop(0)[1]
            key = keymap.get(name) or pygame.key.key_code(name)
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode=name))
        # 1. messages from the engine (never block)
        last_snap = None
        for _ in range(20000):
            try:
                item = to_gui.get_nowait()
            except queue.Empty:
                break
            except (EOFError, OSError, ValueError):
                running = False
                break
            if item[0] == "osc":
                st.on_osc(item[1], item[2], now)
            elif item[0] == "snap":
                last_snap = item[1]
            elif item[0] == "quit":
                running = False
        if last_snap is not None:
            st.on_snap(last_snap)

        # 2. keys
        for ev in pygame.event.get():
            if ev.type in (pygame.QUIT, getattr(pygame, "WINDOWCLOSE", -1)):
                send(("quit",))
                running = False
            elif ev.type == pygame.KEYDOWN:
                k = ev.key
                digit = None
                if pygame.K_1 <= k <= pygame.K_9:
                    digit = k - pygame.K_1
                elif pygame.K_KP1 <= k <= pygame.K_KP9:
                    digit = k - pygame.K_KP1
                if ui["menu"]:
                    if digit is not None:
                        layers = st.snap.get("layers", [])
                        if digit < len(layers):
                            name = layers[digit]
                            send(("mute", name, name not in set(st.snap.get("mutes", []))))
                    elif k in (pygame.K_m, pygame.K_ESCAPE):
                        ui["menu"] = False
                    continue
                if k == pygame.K_ESCAPE:
                    send(("quit",))
                    running = False
                elif k == pygame.K_SPACE:
                    send(("play_toggle",))
                elif digit is not None:
                    send(("piece", digit))
                elif k == pygame.K_LEFT:
                    send(("section", -1))
                elif k == pygame.K_RIGHT:
                    send(("section", 1))
                elif k == pygame.K_r:
                    send(("seed",))
                elif k == pygame.K_m:
                    ui["menu"] = True
                elif k == pygame.K_p:
                    send(("panic",))
                elif k == pygame.K_a:
                    send(("auto",))
                elif k in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    send(("vote", 1))
                elif k in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    send(("vote", -1))
                elif k == pygame.K_b:
                    send(("bookmark",))
                elif k in (pygame.K_0, pygame.K_KP0):
                    send(("back",))
                elif k == pygame.K_z:
                    send(("freeze",))
                elif k == pygame.K_x:
                    send(("reset",))
                elif k == pygame.K_c:
                    send(("td", "toggle"))
                elif k in (pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET):
                    send(("td", "down" if k == pygame.K_LEFTBRACKET else "up"))
                elif k == pygame.K_h:
                    ui["hide"] = not ui["hide"]
                elif k == pygame.K_f:
                    full = not full
                    screen = make_window(full)
                    pygame.mouse.set_visible(not full)

        # 3. draw
        ui["now"] = now
        screen = surface()             # may change size after a resize / fullscreen toggle
        rend.draw(screen, st, ui)
        present()
        while shots and now - t_start >= shots[0][0]:
            pygame.image.save(screen, os.path.join(shots_dir, shots.pop(0)[1] + ".png"))
        clock.tick(fps)
        frames += 1
        if max_frames is not None and frames >= max_frames:
            running = False
        if os.name != "nt" and os.getppid() != parent:     # engine process is gone
            running = False
    pygame.quit()
