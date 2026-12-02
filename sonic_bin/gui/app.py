"""Presentation window (runs in its own process; see bridge.py).

Black background, white monospace, 1 px lines, no colour except one optional
accent. One glance: which organism plays and where it came from, how far its
turn has gone, whether TouchDesigner is feeding back, what the sound is doing,
and the latest thing that happened. Everything else lives behind ? (help).

Keys: Space play/stop · P panic · + / - like / dislike · N next · T training · B bookmark · 0 return ·
      C TD feedback on/off · [ ] feedback strength · Z freeze · X reset regulation ·
      1-9 piece · <- -> section · R new seed · A auto-advance · M mute menu
      (handwritten pieces) · F fullscreen · H hide text · ? help · Esc quit
"""
from __future__ import annotations

import math
import os
import queue
import time
from collections import deque

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
PULSE_S = 0.3            # how long a layer's pulse takes to fade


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


def tree_layout(nodes: list) -> tuple[dict, int]:
    """nodes: [id, parent, parent2, gen, alive], oldest first (evo.tree.recent).
    Returns ({id: row}, number of rows). A parent shares the row of its first child, so a
    line of descent reads straight across (o──o──●); later children open rows below (└──o)."""
    ids = {n[0] for n in nodes}
    kids: dict = {}
    roots = []
    for n in nodes:
        if n[1] in ids:
            kids.setdefault(n[1], []).append(n[0])
        else:
            roots.append(n[0])
    row: dict = {}
    stack = [(g, False) for g in reversed(roots)]
    nxt = 0
    while stack:                           # depth-first, children before their parent's row is known
        g, done = stack.pop()
        ks = kids.get(g, [])
        if done:
            row[g] = row[ks[0]]
        elif ks:
            stack.append((g, True))
            stack.extend((k, False) for k in reversed(ks))
        else:
            row[g] = nxt
            nxt += 1
    return row, nxt


def ago(s: float) -> str:
    s = max(0.0, float(s))
    if s < 5:
        return "just now"
    if s < 90:
        return f"{s:.0f} s ago"
    return f"{s / 60:.0f} min ago"


TRACE_S = 60.0           # feedback traces: the last minute
TRACE_DT_S = 0.2
TRACE_N = int(TRACE_S / TRACE_DT_S)
FLASH_S = 1.5            # a pairing that was just turned down is drawn inverted this long


class GuiState:
    """Everything the window shows; updated from messages only (no drawing here)."""

    def __init__(self):
        self.snap: dict = {}
        self.tree: list = []          # ancestry slice: [id, parent, parent2, gen, alive]
        self.piece = ""
        self.cut = False
        self.section: tuple | None = None
        self.vel: dict = {}           # layer -> velocity of its last onset
        self.vmax: dict = {}          # layer -> loudest velocity seen (for brightness)
        self.flash: dict = {}         # layer -> time of last onset
        self.trace: dict = {}         # pairing -> deque of (picture, sound), one point per TRACE_DT_S
        self.damp_flash: dict = {}    # pairing -> time it was last turned down
        self._damp: dict = {}
        self._trace_t = -1e9

    def on_osc(self, addr: str, args: list, now: float):
        if addr == "/sonicbin/onset":
            layer, v = int(args[0]), float(args[1])
            self.vel[layer] = v
            self.vmax[layer] = max(self.vmax.get(layer, 0.0), v)
            self.flash[layer] = now
        elif addr == "/sonicbin/cut":
            self.cut = bool(int(args[0]))
        elif addr == "/sonicbin/section":
            self.section = (int(args[0]), str(args[1]))
        elif addr == "/sonicbin/piece":
            name = str(args[0])
            if name != self.piece:
                self.vel, self.vmax, self.flash = {}, {}, {}
                self.section = None
            self.piece = name

    def on_snap(self, d: dict, now: float | None = None):
        self.snap = d
        now = time.perf_counter() if now is None else now
        rows = (d.get("td") or {}).get("rows") or []
        sample = now - self._trace_t >= TRACE_DT_S
        if sample:
            self._trace_t = now
        for r in rows:
            name = r["wire"]
            if r["damp"] < self._damp.get(name, r["damp"]) - 1e-3:
                self.damp_flash[name] = now
            self._damp[name] = r["damp"]
            if sample:
                self.trace.setdefault(name, deque(maxlen=TRACE_N)).append((r["pic"], r["sound"]))
        if not self.piece:
            self.piece = d.get("piece", "")
        sec = d.get("section")
        if sec is None:
            self.section = None
        elif self.section is None or self.section[0] != sec[0]:
            self.section = tuple(sec[:2])
        if not d.get("playing"):
            self.cut = False

    def on_tree(self, nodes: list):
        self.tree = list(nodes or [])


class Renderer:
    """Draws a GuiState onto a pygame surface."""

    def __init__(self, accent: str = ""):
        import pygame
        self.pg = pygame
        self.accent = parse_colour(accent)
        self._fonts: dict = {}
        self._text: dict = {}

    # --- text -------------------------------------------------------------------------
    def font(self, px: int):
        px = max(8, int(px))
        f = self._fonts.get(px)
        if f is None:
            f = self.pg.font.SysFont("menlo,consolas,dejavusansmono,liberationmono,couriernew,monospace", px)
            self._fonts[px] = f
        return f

    def fit(self, s: str, px: int, maxw: float) -> str:
        f = self.font(px)
        if maxw <= 0:
            return ""
        while s and f.size(s)[0] > maxw:
            s = s[:-2] + "…"
            if s == "…":
                return ""
        return s

    def text(self, surf, s, x, y, px, colour=WHITE, anchor="tl", maxw=None):
        if maxw is not None:
            s = self.fit(s, px, maxw)
        if not s:
            return 0, 0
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

    def rule(self, surf, y, m, W):
        self.pg.draw.line(surf, gray(0.35), (m, int(y)), (W - m, int(y)), 1)

    # --- frame ----------------------------------------------------------------------------
    def draw(self, surf, st: GuiState, ui: dict):
        W, H = surf.get_size()
        surf.fill(BLACK)
        hide = ui.get("hide", False)
        now = ui.get("now", time.perf_counter())
        snap = st.snap
        self.acc = self.accent or WHITE
        m = int(min(W, H) * 0.04)
        fs = max(11, int(H * 0.02))        # small text
        fm = max(13, int(H * 0.028))       # labels / header
        fb = max(18, int(min(H * 0.06, W * 0.04)))   # organism id
        lh = int(fs * 1.6)
        warn = snap.get("warn") or []

        if st.cut:
            # silence cut: the screen goes dark too; the frame, panic and warnings remain
            self.pg.draw.rect(surf, gray(0.25), (m // 2, m // 2, W - m, H - m), 1)
            self._header(surf, snap, m, W, fm, hide, dim=True)
            self._warnings(surf, warn, m, W, H - m, fs)
            return

        y = self._header(surf, snap, m, W, fm, hide)
        evo = snap.get("evo")
        # bottom-up: footer, warnings, the TD and activity sections; the rest goes to the top section
        foot_y = H - m
        n_foot = 2 if evo is not None else 1
        warn_y = foot_y - n_foot * lh
        bottom = warn_y - (lh if warn else 0)
        n_rows = len(((snap.get("td") or {}).get("rows")) or [])
        td_h = int(lh * (3.2 + (1.3 * n_rows + 2.6 if n_rows else 0)))
        ev_h = lh
        free = bottom - y - td_h - ev_h - lh * 2.5
        top_h = max(lh * 4, int(free * 0.62) if evo is not None else min(int(free * 0.4), lh * 6))
        act_h = max(lh * 2, free - top_h)

        self._top(surf, st, (m, y, W - 2 * m, top_h), evo, fs, fm, fb, lh, hide, now)
        y += top_h
        self.rule(surf, y, m, W)
        y += int(lh * 0.6)
        self._td(surf, snap.get("td"), (m, y, W - 2 * m, td_h), fs, fm, lh, hide, st, now)
        y += td_h
        self.rule(surf, y, m, W)
        y += int(lh * 0.6)
        self._activity(surf, st, (m, y, W - 2 * m, act_h + ev_h + lh), fs, fm, lh, hide, now)
        self.rule(surf, bottom - lh * 0.4, m, W)
        self._warnings(surf, warn, m, W, bottom + lh * 0.1 + fs, fs)
        if not hide:
            self._footer(surf, snap, evo, m, W, foot_y, fs, lh)
        if ui.get("menu"):
            self._mute_menu(surf, st, fm, fs)
        if ui.get("help"):
            self._help(surf, snap, fm, fs)

    def _header(self, surf, snap, m, W, fm, hide, dim=False):
        y = m
        col = gray(0.3) if dim else WHITE
        if snap.get("panicking"):
            state, scol = "PANIC", self.acc
        else:
            state, scol = ("PLAYING" if snap.get("playing") else "STOPPED"), col
        if not hide:
            self.text(surf, "SONIC-BIN", m, y, fm, col)
        pw, _ = self.text(surf, "P Panic", W - m, y, fm, gray(0.3) if dim else gray(0.6), "tr")
        sw, _ = self.text(surf, state, W - m - pw - fm * 2, y, fm, scol, "tr")
        if (snap.get("evo") or {}).get("training"):
            self.text(surf, "TRAINING", W - m - pw - sw - fm * 4, y, fm, col if dim else self.acc, "tr")
        y += int(fm * 1.6)
        if not dim:
            self.rule(surf, y, m, W)
        return y + int(fm * 0.8)

    def _warnings(self, surf, warn, m, W, y_bottom, fs):
        if warn:
            msg = "! " + "   ".join(warn)
            self.text(surf, msg, m, y_bottom, fs, self.acc if self.accent else WHITE, "bl", maxw=W - 2 * m)

    # --- population + now playing ----------------------------------------------------------
    def _top(self, surf, st, box, evo, fs, fm, fb, lh, hide, now):
        x, y, w, h = box
        snap = st.snap
        if evo is not None:
            tw = int(w * 0.55)
            if not hide:
                self.text(surf, "POPULATION", x, y, fs, gray(0.55))
            self._ancestry(surf, st.tree, evo.get("id"), (x, y + lh, tw - fs * 2, h - lh * 2.2), fs, hide)
            if not hide and st.tree:
                self.text(surf, "●  playing   ○  living   ·  ancestor", x, y + h - lh, max(9, fs - 2), gray(0.45),
                          maxw=tw - fs * 2)
            nx, nw = x + tw, w - tw
        else:
            nx, nw = x, w
        if hide:
            if evo is not None and evo.get("turn"):
                self._progress(surf, evo["turn"], nx, y + lh * 4, nw, fs, hide)
            return
        self.text(surf, "NOW PLAYING", nx, y, fs, gray(0.55))
        yy = y + lh
        if evo is not None and not evo.get("id"):
            self.text(surf, "pre-listening", nx, yy, fb, maxw=nw)
            yy += int(fb * 1.4)
            self.text(surf, "the founders are being heard before the first organism plays", nx, yy, fs,
                      gray(0.6), maxw=nw)
            return
        name = evo["id"] if evo is not None else (st.piece or snap.get("piece", ""))
        self.text(surf, name, nx, yy, fb, maxw=nw)
        yy += int(fb * 1.4)
        info = []
        if evo is not None:
            info.append(f"generation {evo.get('generation', 0)}")
        elif snap.get("bpm"):
            info.append(f"{snap['bpm']:g} bpm")
        sec = snap.get("section")
        if sec is not None and st.section is not None:
            info.append(f"section {st.section[0] + 1}/{sec[2]} {st.section[1]}")
        if evo is not None and evo.get("bookmarked"):
            info.append("bookmarked")
        self.text(surf, " · ".join(info), nx, yy, fs, gray(0.8), maxw=nw)
        yy += lh * 1.5
        if evo is not None:
            if evo.get("turn"):
                self._progress(surf, evo["turn"], nx, yy, nw, fs, hide)
            else:
                self.text(surf, "starting on the next bar", nx, yy, fs, gray(0.55), maxw=nw)
        else:
            # handwritten piece: the setlist's own clock, if it has one
            if snap.get("auto") and snap.get("bars_left") is not None:
                left = snap["bars_left"]
                self.text(surf, f"auto-advance in {left} bar{'s' if left != 1 else ''}", nx, yy, fs, gray(0.7),
                          maxw=nw)
                yy += lh
            if snap.get("pending"):
                self.text(surf, f"next bar → {snap['pending']}", nx, yy, fs, gray(0.7), maxw=nw)

    def _progress(self, surf, turn, x, y, w, fs, hide):
        done, of = turn
        if not hide:
            self.text(surf, f"turn  {int(done)} of {of} bars", x, y, fs, gray(0.7), maxw=w)
        by = int(y + fs * 1.8)
        x1 = x + max(10, int(w - fs))
        self.pg.draw.line(surf, gray(0.25), (x, by), (x1, by), 1)
        frac = max(0.0, min(1.0, done / of)) if of else 0.0
        if frac > 0:
            self.pg.draw.line(surf, WHITE, (x, by), (int(x + frac * (x1 - x)), by), 3)

    def _ancestry(self, surf, nodes, playing, box, fs, hide):
        pg = self.pg
        x, y, w, h = box
        if not nodes:
            if not hide:
                self.text(surf, "no lineage yet", x, y + fs, fs, gray(0.4))
            return
        row, n_rows = tree_layout(nodes)
        col = {g: i for i, g in enumerate(sorted({n[3] for n in nodes}))}   # gaps between generations close up
        r = max(2, int(fs * 0.3))
        pad = r * 2 + 2
        sx = min(fs * 3, (w - 2 * pad) / max(1, len(col) - 1))
        sy = min(fs * 1.3, (h - 2 * pad) / max(1, n_rows - 1)) if n_rows > 1 else 0
        pos = {n[0]: (int(x + pad + col[n[3]] * sx), int(y + pad + row[n[0]] * sy)) for n in nodes}
        for n in nodes:                    # second parents (crossover): a faint straight line
            if n[2] in pos:
                pg.draw.line(surf, gray(0.2), pos[n[2]], pos[n[0]], 1)
        for n in nodes:                    # first parents: an elbow, down then across
            if n[1] in pos:
                (px, py), (cx, cy) = pos[n[1]], pos[n[0]]
                if py != cy:
                    pg.draw.line(surf, gray(0.45), (px, py), (px, cy), 1)
                pg.draw.line(surf, gray(0.45), (px, cy), (cx, cy), 1)
        for n in nodes:
            p = pos[n[0]]
            if n[0] == playing:
                pg.draw.circle(surf, self.acc, p, r + 2, 0)
            elif n[4]:
                pg.draw.circle(surf, BLACK, p, r, 0)
                pg.draw.circle(surf, WHITE, p, r, 1)
            else:
                pg.draw.circle(surf, gray(0.5), p, max(1, r // 2), 0)

    # --- TouchDesigner ------------------------------------------------------------------------
    def _td(self, surf, td, box, fs, fm, lh, hide, st=None, now=0.0):
        x, y, w, h = box
        if hide:
            return
        self.text(surf, "FEEDBACK FROM TOUCHDESIGNER", x, y, fs, gray(0.55), maxw=w)
        y += lh
        if td is None:
            self.text(surf, "not listening (port busy, or [td] enabled = false)", x, y, fs, gray(0.5), maxw=w)
            return
        col = w / 3
        fm = fm if col > fm * 10 else fs              # narrow window: smaller, so nothing is cut
        self.text(surf, "Linked" if td.get("linked") else "Not linked", x, y, fm,
                  WHITE if td.get("linked") else gray(0.5), maxw=col - fs)
        on = td.get("on")
        self.text(surf, f"Feedback {'ON' if on else 'OFF'}", x + col, y, fm, WHITE if on else gray(0.5), maxw=col - fs)
        self.text(surf, f"Strength {td.get('coupling', 0.0):.2f}", x + 2 * col, y, fm,
                  WHITE if on else gray(0.5), maxw=col - fs)
        y += int(fm * 1.5)
        self.text(surf, "C Toggle", x + col, y, fs, gray(0.45), maxw=col - fs)
        self.text(surf, "[ ] Adjust", x + 2 * col, y, fs, gray(0.45), maxw=col - fs)
        rows = td.get("rows") or []
        if rows and st is not None:
            y += int(lh * 2.2)
            self._td_rows(surf, rows, st, (x, y, w), fs, lh, now, bool(on and td.get("linked")))
            y += int(lh * 1.3 * len(rows) + lh * 0.2)
            evs = td.get("events") or []
            line = "   ·   ".join(f"{ago(a)}  {t}" for a, t in evs) if evs else "no loop events yet"
            self.text(surf, "Loop:  " + line, x, y, fs, gray(0.7), maxw=w)

    def _td_rows(self, surf, rows, st, box, fs, lh, now, live):
        """One row per pairing: name | picture vs its usual | target shift | sound now | 60 s trace
        (picture white, sound grey) | strength. Rows are dim while the loop is off or unlinked."""
        pg = self.pg
        x, y, w = box
        cols = [0.0, 0.19, 0.33, 0.45, 0.56, 0.86, 1.0]          # column edges, fractions of w
        cx = [x + c * w for c in cols]
        bh = max(4, int(fs * 0.7))
        heads = ["pairing", "picture vs usual", "target", "sound", "last 60 s: picture / sound", "strength"]
        for i, hd in enumerate(heads):
            self.text(surf, hd, cx[i], y - lh * 0.95, max(9, fs - 2), gray(0.45), maxw=cx[i + 1] - cx[i] - fs * 0.5)
        for r in rows:
            name = r["wire"]
            fl = now - st.damp_flash.get(name, -1e9) < FLASH_S
            base = 1.0 if live else 0.45
            fg = gray(base)
            if fl:
                pg.draw.rect(surf, gray(0.85), (int(x), int(y - fs * 0.2), int(w), int(lh * 1.1)), 0)
                fg = BLACK
            self.text(surf, name, cx[0], y, fs, fg, maxw=cx[1] - cx[0] - fs * 0.5)
            mid = int(y + lh * 0.45)
            # picture vs usual: a bar from the centre, right = more than usual
            bx, bw = cx[1], cx[2] - cx[1] - fs
            c0 = bx + bw / 2
            pg.draw.line(surf, gray(0.35) if not fl else BLACK, (int(c0), mid - bh), (int(c0), mid + bh), 1)
            dv = (r["pic"] - 0.5) * 2
            if abs(dv) > 0.01:
                x0, x1 = sorted((c0, c0 + dv * bw / 2))
                pg.draw.rect(surf, fg, (int(x0), mid - bh // 2, max(1, int(x1 - x0)), bh), 0)
            self.text(surf, f"{r['shift']:+.2f}", cx[2], y, fs, fg, maxw=cx[3] - cx[2])
            snd = r.get("sound")
            self.text(surf, "-" if snd is None else f"{snd:.2f}", cx[3], y, fs, fg, maxw=cx[4] - cx[3])
            # trace: picture (white) and sound (grey), oldest at the left
            tx, tw = cx[4], cx[5] - cx[4] - fs
            ty, th = int(y - fs * 0.1), int(lh * 1.0)
            pg.draw.line(surf, gray(0.25), (int(tx), ty + th), (int(tx + tw), ty + th), 1)
            pts = st.trace.get(name) or ()
            n = len(pts)
            if n > 1:
                for k, colour in ((1, gray(0.5 * base) if not fl else gray(0.3)), (0, fg)):
                    line = [(tx + tw - (n - 1 - i) * tw / (TRACE_N - 1), ty + th - max(0.0, min(1.0, p[k])) * th)
                            for i, p in enumerate(pts) if p[k] is not None]
                    if len(line) > 1:
                        pg.draw.lines(surf, colour, False, line, 1)
            # strength: the pairing's current gain after any turn-down (1 = full)
            sx, sw = cx[5], cx[6] - cx[5]
            fw = int((sw - fs * 3) * max(0.0, min(1.0, r["damp"])))
            pg.draw.rect(surf, gray(0.35) if not fl else BLACK, (int(sx), mid - bh // 2, int(sw - fs * 3), bh), 1)
            if fw > 0:
                pg.draw.rect(surf, fg, (int(sx), mid - bh // 2, fw, bh), 0)
            self.text(surf, f"{r['damp']:.2f}", sx + sw, y, fs, fg, "tr")
            y += int(lh * 1.3)

    # --- sound activity ----------------------------------------------------------------------
    def _activity(self, surf, st, box, fs, fm, lh, hide, now):
        pg = self.pg
        x, y, w, h = box
        snap = st.snap
        if not hide:
            self.text(surf, "SOUND ACTIVITY", x, y, fs, gray(0.55))
        gy = y + lh
        gh = max(lh, h - lh * 2.3)
        tension = snap.get("tension")
        pw = w if tension is None else int(w * 0.5)
        # pulses: one square per layer, lit by its latest onset and fading
        layers = snap.get("layers", [])
        mutes = set(snap.get("mutes", []))
        if layers:
            cw = min(fs * 7, (pw - fs) / len(layers))
            sq = max(4, int(min(cw * 0.5, gh * 0.45, fs * 1.4)))
            for i, name in enumerate(layers):
                cx = int(x + i * cw)
                vmax = st.vmax.get(i, 1.0) or 1.0
                b = (st.vel.get(i, 0.0) / vmax) * math.exp(-max(0.0, now - st.flash.get(i, -1e9)) / PULSE_S)
                base = 0.4 if name in mutes else 1.0
                rect = (cx, int(gy), sq, sq)
                if b > 0.02:
                    pg.draw.rect(surf, gray((0.2 + 0.8 * b) * base), rect, 0)
                pg.draw.rect(surf, gray(0.3 * base), rect, 1)
                if not hide:
                    self.text(surf, name, cx, gy + sq + fs * 0.4, max(9, fs - 2), gray(0.6 * base), maxw=cw - fs * 0.5)
        # tension: the last 60 s
        if tension is not None:
            tx, tw = x + pw + fs, w - pw - fs
            ty, th = gy, max(lh, gh)
            pg.draw.line(surf, gray(0.25), (tx, ty + th), (tx + tw, ty + th), 1)
            if len(tension) > 1:
                n = len(tension)
                pts = [(max(tx, tx + tw - (n - 1 - k) * tw / 300), ty + th - max(0.0, min(1.0, v)) * th)
                       for k, v in enumerate(tension)]
                pg.draw.lines(surf, WHITE, False, pts, 1)
            if not hide:
                reg = snap.get("regulation") or ""
                self.text(surf, "tension, last 60 s" + (f"   regulation {reg}" if reg else ""), tx, ty - lh, fs,
                          gray(0.55), maxw=tw)
        ev = snap.get("event")
        if ev and not hide:
            self.text(surf, f"Latest event: {ev[1]}  ·  {ago(ev[0])}", x, y + h - lh, fs, gray(0.8), maxw=w)

    # --- footer, overlays --------------------------------------------------------------------
    def _footer(self, surf, snap, evo, m, W, y, fs, lh):
        if evo is not None and evo.get("id"):
            col = (W - 2 * m) / 5
            for i, s in enumerate(("+ Like", "− Dislike", "N Next", "B Bookmark", "0 Return")):
                self.text(surf, s, m + i * col, y - lh, fs, gray(0.75), "bl", maxw=col - fs)
        self.text(surf, "Space Play/stop", m, y, fs, gray(0.6), "bl")
        self.text(surf, "? Help", W - m, y, fs, gray(0.6), "br")

    def _box(self, surf, bw, bh):
        W, H = surf.get_size()
        bw, bh = min(bw, W - 8), min(bh, H - 8)
        bx, by = (W - bw) // 2, (H - bh) // 2
        self.pg.draw.rect(surf, BLACK, (bx, by, bw, bh), 0)
        self.pg.draw.rect(surf, WHITE, (bx, by, bw, bh), 1)
        return bx, by, bw, bh

    def _help(self, surf, snap, fm, fs):
        W, H = surf.get_size()
        evo = snap.get("evo") is not None
        rows = [("Space", "play / stop", True), ("P", "panic: fade everything out", True),
                ("+  −", "like / dislike the organism playing", evo), ("N", "next: move on at the next bar, no vote", evo),
                ("T", "training mode: short turns, unheard organisms first", evo), ("B", "bookmark it", evo),
                ("0", "return to the last bookmark", evo),
                ("C", "TouchDesigner feedback on / off", True), ("[  ]", "feedback strength down / up", True),
                ("Z", "freeze self-regulation (again: release)", True),
                ("X", "reset self-regulation to its defaults", True),
                ("1-9", "play setlist piece (next bar)", not evo), ("←  →", "previous / next section", not evo),
                ("R", "new seed", not evo), ("A", "auto-advance through the setlist", not evo),
                ("M", "mute layers", not evo),
                ("F", "fullscreen", True), ("H", "hide text", True), ("?", "this help", True), ("Esc", "quit", True)]
        lh = int(fs * 1.55)
        pieces = snap.get("pieces") or []
        bw = int(max(W * 0.6, fs * 46))
        plines = ["  ".join(f"{i + 1}{'*' if i == snap.get('slot') else ''} {p}" for i, p in enumerate(pieces[j:j + 5], j))
                  for j in range(0, min(9, len(pieces)), 5)]
        bh = int(fs * 2 + fm * 2 + (len(rows) + (len(plines) + 0.5 if plines else 0)) * lh + fs)
        bx, by, bw, bh = self._box(surf, bw, bh)
        self.text(surf, "HELP", bx + fs, by + fs, fm)
        self.text(surf, "? or Esc to close", bx + bw - fs, by + fs, fs, gray(0.5), "tr")
        yy = by + fs + fm * 2
        kw = fs * 6
        for key, what, on in rows:
            c = WHITE if on else gray(0.4)
            self.text(surf, key, bx + fs, yy, fs, c)
            self.text(surf, what + ("" if on else "   (handwritten pieces only)" if evo else "   (evolve only)"),
                      bx + fs + kw, yy, fs, c, maxw=bw - kw - fs * 2)
            yy += lh
        yy += lh * 0.5
        for i, line in enumerate(plines):
            self.text(surf, ("setlist " if i == 0 else "") + line, bx + fs + (0 if i == 0 else kw), yy, fs, gray(0.6),
                      maxw=bw - fs * 2)
            yy += lh

    def _mute_menu(self, surf, st, fm, fs):
        layers = st.snap.get("layers", [])
        mutes = set(st.snap.get("mutes", []))
        W, _ = surf.get_size()
        bx, by, bw, bh = self._box(surf, int(W * 0.34), int(fm * 3 + (len(layers) + 2) * fs * 1.6))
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
    ui = {"hide": False, "menu": False, "help": False}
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
    keymap = {"space": pygame.K_SPACE, "esc": pygame.K_ESCAPE, "left": pygame.K_LEFT, "right": pygame.K_RIGHT,
              "help": pygame.K_SLASH}
    t_start = time.perf_counter()

    frames = 0
    running = True
    while running:
        now = time.perf_counter()
        while script and now - t_start >= script[0][0]:
            name = script.pop(0)[1]
            key = keymap.get(name) or pygame.key.key_code(name)
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0,
                                                 unicode="?" if name == "help" else name))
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
            elif item[0] == "tree":
                st.on_tree(item[1])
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
                        continue
                    if k in (pygame.K_m, pygame.K_ESCAPE):
                        ui["menu"] = False
                        continue
                if ev.unicode == "?" or k == pygame.K_SLASH:
                    ui["help"] = not ui["help"]
                elif k == pygame.K_ESCAPE and ui["help"]:
                    ui["help"] = False
                elif k == pygame.K_ESCAPE:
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
                elif k == pygame.K_n:
                    send(("next",))
                elif k == pygame.K_t:
                    send(("training",))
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
