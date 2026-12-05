"""Live session: audio stream + control loop (terminal keys + status line + logging).

The audio callback never waits on anything here: this thread only pushes
commands into the lock-free queue and reads plain numbers back for display.
"""
from __future__ import annotations

import gc
import logging
import os
import random
import sys
import time

from . import config as config_mod
from .engine.audio import AudioStream, Engine, NullStream
from .engine.piece import PieceInstance, list_pieces
from .engine.reload import Reloader
from . import setlist as setlist_mod
from . import styles as _styles

log = logging.getLogger("sonic-bin")


def setup_logging():
    d = config_mod.ROOT / "logs"
    d.mkdir(exist_ok=True)
    from logging.handlers import RotatingFileHandler
    h = RotatingFileHandler(str(d / "sonic-bin.log"), maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(h)


# --- terminal keys (macOS/Linux termios, Windows msvcrt) -----------------------
class Keys:
    def __init__(self, enabled=True):
        self.enabled = enabled and sys.stdin.isatty()
        self._old = None
        if self.enabled and os.name != "nt":
            import termios
            import tty
            self._old = termios.tcgetattr(sys.stdin)
            tty.setcbreak(sys.stdin.fileno())

    def restore(self):
        if self._old is not None:
            import termios
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self._old)
            self._old = None

    def read(self, timeout: float) -> str | None:
        """Return 'space', 'esc', 'left', 'right', a lowercase letter/digit, or None."""
        if not self.enabled:
            time.sleep(timeout)
            return None
        if os.name == "nt":
            import msvcrt
            end = time.time() + timeout
            while time.time() < end:
                if msvcrt.kbhit():
                    c = msvcrt.getwch()
                    if c in ("\x00", "\xe0"):
                        c2 = msvcrt.getwch()
                        return {"K": "left", "M": "right"}.get(c2)
                    return self._name(c)
                time.sleep(0.01)
            return None
        import select
        r, _, _ = select.select([sys.stdin], [], [], timeout)
        if not r:
            return None
        c = os.read(sys.stdin.fileno(), 1).decode(errors="ignore")
        if c == "\x1b":
            r, _, _ = select.select([sys.stdin], [], [], 0.03)
            if not r:
                return "esc"
            seq = os.read(sys.stdin.fileno(), 2).decode(errors="ignore")
            return {"[D": "left", "[C": "right"}.get(seq)
        return self._name(c)

    @staticmethod
    def _name(c: str) -> str | None:
        if c == " ":
            return "space"
        if c == "\x1b":
            return "esc"
        return c.lower() if c else None


def meter(x: float, width=10) -> str:
    import math
    db = 20 * math.log10(max(x, 1e-9))
    n = int(round(max(0.0, min(1.0, (db + 60) / 60)) * width))
    return "█" * n + "·" * (width - n)


class Session:
    def __init__(self, cfg: dict, piece: str | None = None, seed: int | None = None):
        self.cfg = cfg
        a = cfg["audio"]
        self.sr = a["samplerate"]
        self.engine = Engine(sr=self.sr, max_block=max(4096, a["blocksize"] * 2), safety=cfg["safety"])
        silent = str(a.get("device", "")).strip().lower() == "none"
        self.stream = NullStream(self.engine, a) if silent else AudioStream(self.engine, a)
        self.pump = None
        self.reloader = Reloader(self.sr, cfg["safety"])
        cy = cfg.get("cyber", {})
        self.engine.cyber_enabled = bool(cy.get("enabled", True))
        dp = cfg.get("depth", {})
        if dp.get("enabled", True):              # phase 8: bed, pulse and texture around the organism
            from .engine.depth import Depth
            self.engine.set_depth(Depth(self.sr, self.engine.max_block, dp, seed=int(time.time()),
                                        events=self.engine.events))
        self.engine.cyber_inline = False        # live: control ticks run in their own thread
        self.osc_in = None
        self._cyber_log_seen = 0
        self._cyber_obj = None
        self.setlist = setlist_mod.load()
        self._setlist_mtime = setlist_mod.mtime()
        self._setlist_t = time.time()
        perf = cfg["performance"]
        self.auto = bool(perf.get("auto_advance", False))
        self._auto_armed = True
        self.evolve = piece == "evolve"
        self.evo = None
        self.nodes_evo = None          # the four-node mode's newcomers, from the same breeder
        self._combo_i: dict = {}       # L: which saved combination each style is on
        if self.evolve:
            piece = self.setlist.names[0]              # placeholder until the first organism arrives
        start = piece or perf.get("start_piece") or self.setlist.names[0]
        self.slot = self.setlist.names.index(start) if start in self.setlist.names else None
        self.piece_name = start
        if seed is None and self.slot is not None:
            seed = self.setlist.entries[self.slot].seed
        self.seed = seed
        self.inst = None
        self._seen_error = None
        self._seen_mute = 0
        self._seen_xruns = 0
        self._seen_cb_error = None
        self.warning = ""
        self.gui = None
        self.quit_requested = False
        self.startup_notes: list[str] = []
        self.t_wall_start = time.time()

    def build(self, name: str, seed: int | None) -> PieceInstance:
        inst = PieceInstance(name, seed, self.sr, self.cfg["safety"])
        gc.freeze()     # keep long-lived objects out of future garbage-collector sweeps
        return inst

    @staticmethod
    def calm_gc():
        """Python's garbage collector pauses every thread (audio included) while it
        sweeps. Sweep once now, before audio starts, then freeze everything that
        exists so later sweeps only look at new, short-lived objects."""
        gc.collect()
        gc.freeze()

    def start(self):
        self.inst = self.build(self.piece_name, self.seed)
        self.seed = self.inst.seed
        self.reloader.watch(self.piece_name)
        # warm up every piece once (imports, cached tables) before the audio starts
        for name in self.pieces():
            try:
                PieceInstance(name, None, self.sr, self.cfg["safety"])
            except BaseException:
                log.exception("piece %s fails to load", name)
        self._start_cyber()                     # the control process is ready before the music starts
        self.calm_gc()
        self.stream.start()
        self.t_audio_start = time.perf_counter()
        self._start_pump()
        self._start_ears()
        log.info("audio started on %r, %d Hz, block %d, output latency %.1f ms",
                 self.stream.device_name, self.sr, self.cfg["audio"]["blocksize"],
                 1000 * self.stream.output_latency_samples / self.sr)
        dev_sr = self.stream.device_samplerate
        if dev_sr and int(dev_sr) != self.sr:
            log.warning("output device runs at %g Hz; the system resamples sonic-bin's %d Hz output", dev_sr, self.sr)
        if self.evolve:
            from .evo.live import Evolution
            self.evo = Evolution(self, self.cfg.get("evolution", {}))
            self.evo.start()
            self.reloader.path = None                  # organisms are not files to watch
        elif self.cfg["performance"]["autoplay"]:
            self.engine.commands.push("play", self.inst)
        if self.piece_name == "nodes" and self.cfg.get("nodes", {}).get("evolve", True):
            from .nodes.evolution import NodesEvolution
            style = getattr(getattr(self.inst, "module", None), "STYLE", "chip")
            nc = self.cfg.get("nodes", {})               # its own population; [nodes] breeder = "pi": bred there
            self.nodes_evo = NodesEvolution(self, self.cfg.get("evolution", {}), style=style,
                                            breeder=nc.get("breeder", "local"), pull_min=nc.get("pull_min", 10.0))
            self.nodes_evo.start()

    def _start_pump(self):
        from .osc.sender import EventPump, OscOut
        oc = self.cfg["osc"]
        osc = None
        if oc.get("enabled", True):
            try:
                osc = OscOut(oc)
            except Exception as ex:
                log.error("OSC disabled: %s", ex)
                self.warning = (self.warning + "\n" if self.warning else "") + f"OSC disabled: {ex}"
        self.pump = EventPump(self.engine, self.stream, oc, osc)
        self.pump.start()

    def _start_ears(self):
        """Live tap for Ears (python -m sonic_bin.ears listen)."""
        self.ears = None
        try:
            from .ears.tap import LiveTap
            self.ears = LiveTap(self.engine, lambda: {
                "device": self.stream.device_name, "xruns": self.stream.xruns,
                "callback_load": self.stream.load_stats()[0],
                "setlist": self.setlist.names, "slot": self.slot, "auto": self.auto})
            self.ears.start(self.pump)
        except Exception:
            log.exception("Ears live tap unavailable")
            self.ears = None

    def _start_cyber(self):
        """Live control loop: its own process (own Python), reading the sound from shared memory."""
        self.cyber_link = None
        if self.engine.cyber_enabled:
            from .cyber.process import CyberLink
            try:
                self.cyber_link = CyberLink(self.engine)
                self.cyber_link.start()
            except Exception:
                log.exception("control process failed to start; self-regulating pieces play on defaults")
                self.engine.cyber_enabled = False
        self._start_td()

    def _start_td(self):
        """Phase 7: /td/... from TouchDesigner on port 7001 -> coupling wires -> target shifts."""
        self.coupling = None
        td = self.cfg.get("td", {})
        if not td.get("enabled", True):
            return
        from .cyber.coupling import DEFAULT_WIRES, Coupling, parse_wires
        from .cyber.osc_in import OscIn
        from .cyber.sensors import SensorBus
        self.td_bus = SensorBus()
        self.osc_in = OscIn(self.td_bus, int(td.get("port", 7001)))
        if not self.osc_in.start():
            self.osc_in = None
            return
        self._td_wires_default = list(td.get("wires") or DEFAULT_WIRES)
        self.coupling = Coupling(self.td_bus, parse_wires(self._td_wires_default), float(td.get("coupling", 0.5)),
                                 bool(td.get("loop_on", True)), notify=self._td_notify)
        self._td_cyber = None
        self._td_t = 0.0
        self._td_announce = 0.0

    def _td_notify(self, addr, args):
        if self.pump is not None and self.pump.osc is not None:
            self.pump.osc.send(addr, args)

    def poll_td(self, now: float):
        """~25 times a second: feed the TD values through the wires to the playing controller."""
        cp = self.coupling
        if cp is None or now - self._td_t < 0.04:
            return
        self._td_t = now
        c = self.engine.cyber
        if c is not self._td_cyber:
            self._td_cyber = c
            p = self.engine.piece
            from .cyber.coupling import parse_wires
            cp.set_wires(parse_wires(getattr(getattr(p, "module", None), "COUPLING", None) or self._td_wires_default))
            cp.controller_changed()
        snap = self.cyber_snapshot() if c is not None else None
        shift = cp.update(now, snap.get("sensors") if snap else None)
        self.engine.picture = {"motion": float(cp.values.get("motion", 0.5)),
                               "weight": float(cp.effective) if cp.linked else 0.0}
        if shift is not None and c is not None:
            self.engine.commands.push("cyber", ("couple", shift))
        if now - self._td_announce > 2.0:            # a late-opened patch catches up
            self._td_announce = now
            self._td_notify("/sonicbin/coupling", [float(cp.effective)])
            self._td_notify("/sonicbin/td_link", [int(cp.linked)])

    def td_key(self, op: str):
        """C: loop on/off.  [ / ]: master coupling down / up."""
        if self.coupling is None:
            log.info("TD loop unavailable (port busy or [td] enabled = false)")
            return
        if op == "toggle":
            self.coupling.toggle()
        else:
            self.coupling.nudge(-0.05 if op == "down" else 0.05)

    def cyber_key(self, op: str):
        """Z (freeze / release) and X (glide back to defaults over 4 s)."""
        if self.engine.cyber is None:
            return
        self.engine.commands.push("cyber", op)
        log.info("cyber %s", op)

    def poll_cyber_log(self):
        c = self.engine.cyber
        if c is None:
            return
        if c is not self._cyber_obj:
            self._cyber_obj, self._cyber_log_seen = c, set()
        items = c.state().get("log", [])
        for t, text in items:
            if (t, text) not in self._cyber_log_seen:
                self._cyber_log_seen.add((t, text))
                log.info("cyber %.1fs: %s", t, text)

    def poll_reload(self):
        inst = self.reloader.poll(self.engine, self.seed)
        if inst is not None:
            self.inst = inst
            self.engine.commands.push("reload", inst)

    # --- actions ---------------------------------------------------------------
    def toggle_play(self):
        e = self.engine
        if e.playing and not e.panicking:
            e.commands.push("stop")
        else:
            self.inst = self.build(self.piece_name, self.seed)     # fresh run, same seed
            e.commands.push("play", self.inst)

    def new_seed(self):
        self.seed = random.randrange(1, 100000)
        self.inst = self.build(self.piece_name, self.seed)
        self.engine.commands.push("swap", self.inst)
        log.info("new seed %d", self.seed)

    def panic(self):
        self.engine.commands.push("panic")
        log.info("panic")

    def pieces(self) -> list[str]:
        """The setlist order (keys 1-9). setlist.toml edits are picked up live."""
        if time.time() - self._setlist_t > 1.0:
            self._setlist_t = time.time()
            m = setlist_mod.mtime()
            if m != self._setlist_mtime:
                self._setlist_mtime = m
                cur = self.setlist.names[self.slot] if self.slot is not None else None
                self.setlist = setlist_mod.load()
                for err in self.setlist.errors:
                    log.warning(err)
                self.slot = self.setlist.names.index(cur) if cur in self.setlist.names else None
                log.info("setlist reloaded: %s", ", ".join(self.setlist.names))
        return self.setlist.names

    def switch_piece(self, index: int, reason: str = "key"):
        """Keys 1-9: switch to the n-th setlist entry on the next bar line."""
        if self.evo is not None:
            log.info("evolution mode: keys 1-9 are off (restart without 'evolve' to play the setlist)")
            return
        names = self.pieces()
        if not 0 <= index < len(names):
            return
        entry = self.setlist.entries[index]
        name = entry.name
        try:
            inst = self.build(name, entry.seed)
        except BaseException as ex:
            from .engine.reload import short_error
            self.reloader.error = f"{name}: {short_error(ex)} — not switched"
            log.exception("could not load %s", name)
            return
        self.piece_name, self.seed, self.inst = name, inst.seed, inst
        self.slot = index
        self._auto_armed = True
        self.reloader.watch(name)
        self.engine.commands.push("swap", inst)
        if not self.engine.playing:
            self.engine.commands.push("play", inst)
        log.info("switching to %s at the next bar (%s)", name, reason)

    def toggle_auto(self):
        self.auto = not self.auto
        self._auto_armed = True
        log.info("auto-advance %s", "on" if self.auto else "off")

    def current_entry(self):
        if self.slot is None or self.slot >= len(self.setlist.entries):
            return None
        return self.setlist.entries[self.slot]

    def poll_auto(self):
        """Auto-advance: during the last bar of a piece's `bars`, queue the next one,
        so it starts exactly on the following bar line."""
        e = self.engine
        entry = self.current_entry()
        if not (self.auto and self._auto_armed and entry and entry.bars > 0 and e.playing and not e.panicking):
            return
        if e.pending is not None or e.piece is None or e.piece.name != entry.name:
            return
        if e.cur_bar >= entry.bars - 1:
            self._auto_armed = False
            nxt = self.slot + 1
            if nxt < len(self.setlist.entries):
                self.switch_piece(nxt, "auto-advance")
            elif self.setlist.loop:
                self.switch_piece(0, "auto-advance, setlist loops")
            else:
                e.commands.push("stop_at_bar")
                log.info("end of setlist: stopping at the next bar")

    def bars_left(self) -> int | None:
        entry = self.current_entry()
        if not (self.auto and entry and entry.bars > 0):
            return None
        return max(0, entry.bars - self.engine.cur_bar)

    def section(self, d: int):
        self.engine.commands.push("section", d)
        log.info("section %+d at the next bar", d)

    def set_mute(self, layer: str, on: bool):
        self.engine.commands.push("mute", layer, bool(on))
        log.info("%s layer %s", "mute" if on else "unmute", layer)

    def handle(self, cmd: tuple):
        """Commands from the GUI process."""
        op = cmd[0]
        log.info("window key: %s (+%.2f s)", cmd, time.perf_counter() - self.t_audio_start)
        if op == "play_toggle":
            self.toggle_play()
        elif op == "panic":
            self.panic()
        elif op == "seed":
            self.new_seed()
        elif op == "piece":
            self.switch_piece(int(cmd[1]))
        elif op == "section":
            self.section(int(cmd[1]))
        elif op == "mute":
            self.set_mute(cmd[1], cmd[2])
        elif op == "auto":
            self.toggle_auto()
        elif op in ("freeze", "reset"):
            self.cyber_key(op)
        elif op == "td":
            self.td_key(cmd[1])
        elif op == "vote" and self.evo is not None:
            self.evo.vote(int(cmd[1]))
        elif op == "bookmark" and self.evo is not None:
            self.evo.bookmark()
        elif op == "next" and self.evo is not None:
            self.evo.skip()
        elif op == "training" and self.evo is not None:
            self.evo.toggle_training()
        elif op == "back" and self.evo is not None:
            self.evo.back()
        elif op == "nodes":
            self.nodes_key(*cmd[1:])
        elif op == "evo_rate" and self.nodes_evo is not None:
            self.nodes_evo.rate = max(0.0, min(1.0, float(cmd[1])))
        elif op == "quit":
            self.quit_requested = True

    # --- GUI ---------------------------------------------------------------------
    def start_web(self):
        """The four-node mode's window: the habitat page, served from this process (no pygame)."""
        from .web.bridge import WebBridge
        self.gui = WebBridge(self.cfg.get("web", {}))
        self.gui.start()
        self.pump.listeners.append(self.gui.on_event)
        print(f"habitat: {self.gui.url}")
        if self.cfg.get("web", {}).get("open_browser", True):
            import webbrowser
            webbrowser.open(self.gui.url)

    def start_gui(self):
        from .gui.bridge import GuiBridge
        self.gui = GuiBridge(self.cfg["gui"])
        self.gui.start()
        self.pump.listeners.append(self.gui.on_event)

    def snapshot(self, warn: list[str]) -> dict:
        """The window's compact status, ~30 times a second (the ancestry slice goes separately,
        only when it changes: see tree_message)."""
        e = self.engine
        p = e.piece
        sec = None
        if p is not None and p.sections:
            sec = (e.sec_idx, p.sections[e.sec_idx][0], len(p.sections))
        cyb = self.cyber_snapshot()
        cp = getattr(self, "coupling", None)
        evo = None
        if self.evo is not None:
            ev = self.evo
            st = ev._state()
            evo = {"ready": ev.ready, "id": ev.current,
                   "generation": ev._lineage().get(ev.current, {}).get("generation", 0) if ev.current else 0,
                   "turn": ev.turn(), "bookmarked": ev.current in st.get("bookmarks", []), "training": ev.training}
        return {
            "piece": p.name if p else self.piece_name,
            "bpm": e.transport.bpm if e.transport else 0.0,
            "playing": e.playing and not e.panicking,
            "panicking": e.panicking,
            "layers": [l.name for l in p.layers] if p else [],
            "mutes": sorted(e.mutes),
            "section": sec,
            "pending": e.pending.name if e.pending is not None and e.pending.name != (p.name if p else None)
                       else None,
            "pieces": self.pieces() if self.evo is None else [],
            "slot": self.slot,
            "auto": self.auto,
            "bars_left": self.bars_left(),
            "warn": warn,
            "evo": evo,
            "td": self.td_snapshot(cp) if cp is not None else None,
            "tension": list(cyb.get("tension", [])) if cyb else None,
            "regulation": ("frozen" if cyb.get("frozen") else "resetting" if cyb.get("resetting") else "")
                          if cyb else "",
            "event": self.latest_event(cyb),
            "nodes": self.nodes_view(p),
        }

    def nodes_key(self, op: str, *args):
        """The four-node mode's own keys (Y: the next style, on the next 4-bar line)."""
        g = getattr(getattr(getattr(self.engine.piece, "ctx", None), "state", None), "group", None)
        if g is None:
            return
        if op == "style":
            log.info("nodes: style %s from the next 4-bar line", g.cycle_style())
            if self.cfg.get("nodes", {}).get("favourite_with_style", False):
                self.load_combo(g, newest=True)         # the style starts from its newest favourite
        elif op == "save":
            from .nodes import combos
            path = combos.save(g)
            g.combo = f"{g.style_name}/{path.stem}"
            w = int(self.cfg.get("nodes", {}).get("combo_votes", combos.VOTES))
            if self.nodes_evo is not None and w > 0:
                self.nodes_evo.vote_combo(g, w)
            log.info("nodes: saved %s (%d votes each for %s)", path, w if self.nodes_evo is not None else 0,
                     ", ".join(g.nodes[r].gid for r in ("bass", "harmony", "melody", "texture")))
        elif op == "load":
            self.load_combo(g)
        elif op == "vote" and self.nodes_evo is not None:      # the page's + / - on one node
            role, d = args
            self.nodes_evo.vote_node(g.nodes[role].gid, int(d), f"{'+' if d > 0 else '-'} on the habitat page ({role})")
            log.info("nodes: vote %+d for %s (%s)", d, g.nodes[role].gid, role)

    def load_combo(self, g, newest: bool = False):
        """L: the newest saved combination in the style playing (or asked for), then each older
        one, round and round. Its nodes are built here; the group plays them from the next 4-bar line."""
        from .nodes import combos
        from .nodes.group import NODES, load_genome
        style = g.next_style or g.style_name
        paths = combos.saved(style)
        if not paths:
            log.info("nodes: no saved combination in %s yet (S saves one)", style)
            return
        i = 0 if newest else (self._combo_i.get(style, -1) + 1) % len(paths)
        self._combo_i[style] = i
        try:
            c = combos.load(paths[i])
        except (OSError, ValueError) as ex:
            log.warning("nodes: %s", ex)
            return
        built, info = {}, {}
        for r in NODES:
            gid = c["nodes"][r]
            if gid == g.nodes[r].gid:
                continue
            try:
                built[r] = (gid, g.spec.new_node(r, gid, load_genome(gid)))
            except Exception as ex:                     # archived away, or no longer plays the part
                log.warning("nodes: %s can't play %s (%s); the %s plays on", gid, r, ex, r)
                continue
            if self.nodes_evo is not None:
                info[r] = self.nodes_evo.lineage_info(gid)
        pulse = c["nodes"]["pulse"]
        try:
            for name in g.spec.styles:
                g.spec.pulse_node(pulse, *g.spec.pulse_of(name))   # every style's variant, built here
        except Exception as ex:
            log.warning("nodes: pulse %s can't play (%s); the pulse plays on", pulse, ex)
            pulse = None
        g.pending = {"style": c["style"], "bpm": c["bpm"], "chord": c["chord"], "nodes": built, "pulse": pulse,
                     "info": info, "name": f"{style}/{paths[i].stem}"}
        log.info("nodes: %s from the next 4-bar line (%d of %d in %s)", paths[i].name, i + 1, len(paths), style)

    @staticmethod
    def nodes_view(p):
        """The four-node group's state for the window (rebuilt once a bar), or None for other pieces."""
        g = getattr(getattr(getattr(p, "ctx", None), "state", None), "group", None)
        return getattr(g, "view", None) or None

    def td_snapshot(self, cp) -> dict:
        """The window's feedback section: link and strength, one row per pairing, recent loop events."""
        now = time.time()
        evs = []
        for t, text in reversed(cp.events):
            plain = self._plain_event("td", text)
            if plain:
                evs.append((round(max(0.0, now - t), 1), plain))
            if len(evs) == 3:
                break
        return {"linked": cp.linked, "on": cp.on, "coupling": cp.coupling, "rows": cp.rows(), "events": evs}

    def tree_message(self, now: float):
        """("tree", nodes) for the window when the ancestry slice changed (and every 10 s, in
        case a message was dropped); else None."""
        if self.evo is None:
            return None
        nodes = self.evo.tree_view()
        sent = getattr(self, "_tree_sent", (None, 0.0))
        if nodes is sent[0] and now - sent[1] < 10.0:
            return None
        self._tree_sent = (nodes, now)
        return ("tree", nodes)

    @staticmethod
    def _plain_event(src: str, text: str) -> str | None:
        """The window's wording for a regulator or TD-loop note; None = not worth showing."""
        if src == "cyber":
            if text.startswith("step change: "):
                return "regulator " + text[len("step change: "):].split(" (")[0]
            if text.startswith("settled: "):
                return text.split(" back in its band")[0] + " back in its band"
            if text.startswith(("damped", "freeze", "reset")):
                return text.split(":")[0]
            return None
        if text.startswith("damped "):        # "damped motion->density to 0.33: ..."
            wire, _, rest = text[len("damped "):].partition(" to ")
            return f"{wire.replace('->', ' \u2192 ')} turned down to {rest.split(':')[0]}"
        if text == "TD linked":
            return "picture linked"
        if text.startswith("TD lost"):
            return "picture lost"
        if text.startswith("TD loop "):
            return "feedback " + text[len("TD loop "):]
        if text.startswith("coupling "):
            return "feedback strength " + text[len("coupling "):]
        return text.split(":")[0]

    def latest_event(self, cyb: dict | None) -> tuple | None:
        """(seconds ago, text): the newest of the evolution's, the regulators' and the TD loop's
        events. Notes from the other two carry no time, so a note is dated when it first appears."""
        now = time.time()
        seen = self.__dict__.setdefault("_ev_seen", {})
        found = []
        cp = getattr(self, "coupling", None)
        for src, text in (("cyber", (cyb or {}).get("last", "")), ("td", cp.log[-1] if cp is not None and cp.log else "")):
            if not text:
                continue
            if src not in seen or seen[src][0] != text:
                seen[src] = (text, now, self._plain_event(src, text))
            if seen[src][2]:
                found.append((seen[src][1], seen[src][2]))
        if self.evo is not None and self.evo.event:
            found.append(self.evo.event)
        if not found:
            return None
        t, text = max(found, key=lambda x: x[0])
        return (round(now - t, 1), text)

    # --- audio watchdog ----------------------------------------------------------
    def watchdog(self):
        """If the sound card stops asking for audio (device unplugged, Bluetooth
        dropped, driver hiccup), reopen the stream: on the configured device if it
        is back, otherwise on the system default. The engine carries on from
        exactly where it was."""
        st = self.stream
        if isinstance(st, NullStream):
            return
        now = time.time()
        if not hasattr(self, "_wd"):
            self._wd = {"ti": st.ti, "t": now, "retry": 0.0, "restarts": 0}
        w = self._wd
        if st.ti != w["ti"]:
            w["ti"], w["t"] = st.ti, now
            return
        alive = st.stream is not None and st.stream.active
        if alive and now - w["t"] < 1.0:
            return
        if now < w["retry"]:
            return
        log.error("audio stopped (device lost?) — reopening the audio output")
        try:
            st.stop()
        except Exception:
            st.stream = None
        try:
            import sounddevice as sd
            sd._terminate()
            sd._initialize()          # refresh the device list (unplug / replug)
        except Exception:
            pass
        for device in (self.cfg["audio"].get("device", ""), ""):
            try:
                st.cfg = dict(self.cfg["audio"], device=device)
                st.start()
                w["restarts"] += 1
                w["ti"], w["t"] = st.ti, time.time()
                self.reloader.notice = f"audio reopened on {st.device_name}"
                self.reloader.notice_t = time.time()
                log.warning("audio reopened on %r", st.device_name)
                return
            except Exception as ex:
                log.error("could not open audio on %r: %s", device or "system default", ex)
        w["retry"] = time.time() + 2.0

    # --- monitoring --------------------------------------------------------------
    def check(self) -> list[str]:
        """Log anything new; return short warnings for the status line."""
        e, s = self.engine, self.stream
        warn = []
        if e.bus.mute_count != self._seen_mute:
            self._seen_mute = e.bus.mute_count
            log.error("SAFETY MUTE: %s", e.bus.mute_reason)
        if e.bus.muted:
            warn.append(f"MUTED: {e.bus.mute_reason} (space to restart)")
        if e.piece_error and e.piece_error != self._seen_error:
            self._seen_error = e.piece_error
            log.error("piece crashed while playing; previous version takes over at the next bar: %s", e.piece_error)
            self.reloader.error = ("piece crashed: " + e.piece_error.strip().splitlines()[-1] +
                                   " — previous version resumes on the next bar")
        if self.startup_notes and time.time() - self.t_wall_start < 10:
            warn.extend(self.startup_notes)
        if self.reloader.error:
            warn.append(self.reloader.error)
        elif self.reloader.notice and time.time() - self.reloader.notice_t < 6:
            warn.append(self.reloader.notice)
        if s.xruns != self._seen_xruns:
            log.warning("audio dropouts: %d total", s.xruns)
            self._seen_xruns = s.xruns
        if s.callback_error and s.callback_error != self._seen_cb_error:
            self._seen_cb_error = s.callback_error
            log.error("audio callback error: %s", s.callback_error)
        return warn

    def status(self) -> str:
        e = self.engine
        name = e.piece.name if e.piece else self.piece_name
        seed = e.piece.seed if e.piece else self.seed
        bpm = e.transport.bpm if e.transport else 0
        state = "PANIC" if e.panicking else ("play" if e.playing else "stop")
        med, mx = self.stream.load_stats()
        extra = getattr(getattr(e.piece, "module", None), "status_text", None)
        try:
            extra = f"  {extra(e.piece.ctx)}" if extra else ""   # e.g. the four nodes' chord, score, swaps
        except Exception:
            extra = ""
        return (f"sonic-bin  {name}  seed {seed}  {bpm:g} bpm  {state}  "
                f"bar {e.cur_bar:4d} step {e.cur_step:2d}  "
                f"L {meter(e.bus.hold_l)} R {meter(e.bus.hold_r)}  "
                f"cpu {100 * med:3.0f}%  xruns {self.stream.xruns}{extra}")

    def osc_line(self) -> str:
        oc = self.cfg["osc"]
        if self.pump is None or self.pump.osc is None:
            return "OSC off"
        ports = f"{oc['port']}" + (f" / {self.pump.osc.mirror_port}" if self.pump.osc.mirror else "")
        return f"OSC -> {oc['host']}:{ports}  (timed to the sound; output latency {self.total_latency_ms():.1f} ms)"

    def total_latency_ms(self) -> float:
        return 1000 * (self.stream.output_latency_samples + self.engine.latency) / self.sr

    def cyber_snapshot(self) -> dict | None:
        c = self.engine.cyber
        if c is None:
            return None
        if c.remote_state is not None:
            d = dict(c.remote_state["gui"])
            d["late"] = c.late
            return d
        return c.gui_state()

    def stop(self):
        # fade out first: the rest closes in silence (the breeder can take seconds to leave)
        self.engine.commands.push("panic")
        t = time.time()
        while not self.engine.bus.silent and time.time() - t < 0.3:
            time.sleep(0.01)
        time.sleep(0.05)
        if self.evo is not None:
            self.evo.stop()
        if self.nodes_evo is not None:
            self.nodes_evo.stop()
        if self.osc_in is not None:
            self.osc_in.stop()
        if getattr(self, "ears", None) is not None:
            self.ears.stop()
        if self.gui is not None:
            self.gui.stop()
        if self.pump is not None:
            self.pump.stop()
        self.stream.stop()
        if getattr(self, "cyber_link", None) is not None:
            self.cyber_link.stop()              # after the audio, so no tick is ever counted late


def run(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="run.py", description="sonic-bin live engine")
    ap.add_argument("piece", nargs="?", default="evolve",
                    help=f"default: the evolving experiment. Or play one piece: {', '.join(list_pieces())}, or 'setlist'")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--device", help="output device (part of its name), or 'none' for silent (OSC only)")
    ap.add_argument("--seconds", type=float, help="quit automatically after this many seconds")
    ap.add_argument("--no-keys", action="store_true", help="ignore terminal keys")
    ap.add_argument("--no-gui", action="store_true", help="no window (terminal only)")
    ap.add_argument("--auto", action="store_true", help="start with auto-advance on (lengths from setlist.toml)")
    ap.add_argument("--no-cyber", action="store_true", help="self-regulating pieces play on their defaults, not listening")
    ap.add_argument("--no-depth", action="store_true", help="play the organism alone, without bed, pulse and texture")
    ap.add_argument("--osc-verbose", action="store_true",
                    help="send every OSC message (the /sonicbin/... set, CHOP mirror, tree), not only the /sb/ contract")
    ap.add_argument("--fast", action="store_true", help="evolve: fast mode (more helpers, shorter listens and lifetimes)")
    ap.add_argument("--coupling", type=float, help="TouchDesigner loop: start with the loop ON at this coupling 0-1 "
                         "(without it the loop starts off; C turns it on)")
    ap.add_argument("--style", choices=_styles.playable(),
                    help="nodes: start in this style (default: config.toml [nodes] style); Y moves on")
    args = ap.parse_args(argv)
    if args.style:
        os.environ["SONICBIN_NODES_STYLE"] = args.style     # read by pieces/nodes.py when it is built

    sys.setswitchinterval(0.001)     # let the audio thread get the interpreter quickly
    gc_pauses = []
    if os.environ.get("SONICBIN_DIAG"):
        _gc_t = {}

        def _gc_cb(phase, info):
            if phase == "start":
                _gc_t["s"] = time.perf_counter()
            elif time.perf_counter() - _gc_t.get("s", 0) > 0.003:
                gc_pauses.append((time.perf_counter(), info["generation"], time.perf_counter() - _gc_t["s"],
                                  info.get("collected", 0)))
        gc.callbacks.append(_gc_cb)
    cfg = config_mod.load()
    if args.device is not None:
        cfg["audio"]["device"] = args.device
    if args.auto:
        cfg["performance"]["auto_advance"] = True
    if args.fast:
        cfg.setdefault("evolution", {})["mode"] = "fast"
    if args.coupling is not None:
        cfg.setdefault("td", {})["coupling"] = max(0.0, min(1.0, args.coupling))
        cfg["td"]["loop_on"] = True
    if args.no_cyber:
        cfg.setdefault("cyber", {})["enabled"] = False
    if args.no_depth:
        cfg.setdefault("depth", {})["enabled"] = False
    if args.osc_verbose:
        cfg["osc"]["verbose"] = True
    setup_logging()
    if args.piece == "setlist":
        args.piece = None                         # the hand-written pieces, in setlist order
    if args.piece and args.piece != "evolve" and args.piece not in list_pieces():
        print(f"sonic-bin: no piece called {args.piece!r}. Pieces: {', '.join(list_pieces())}")
        return 1
    from . import checks
    print("sonic-bin — startup checks")
    results = checks.run_all(cfg, setlist_mod.load())
    for c in results:
        print(c.line())
        (log.info if c.status == "ok" else log.warning)("check: %s", c.text)
    if any(c.status == "fail" and c.text.startswith("Python") for c in results):
        return 1
    sess = Session(cfg, args.piece, args.seed)
    sess.startup_notes = [c.text for c in results if c.status != "ok" and not c.text.startswith("osc: nothing")]
    try:
        sess.start()
    except Exception as ex:
        print(f"sonic-bin: could not start audio: {ex}")
        log.exception("startup failed")
        return 1
    if not args.no_gui and cfg["gui"].get("enabled", True):
        try:
            if args.piece == "nodes":
                sess.start_web()
            else:
                sess.start_gui()
        except Exception as ex:
            print(f"sonic-bin: window could not start ({ex}); continuing in the terminal")
            log.exception("gui failed to start")

    keys = Keys(enabled=not args.no_keys)
    print()
    if sess.evo is not None:
        print("sonic-bin evolve — +: like   -: dislike   n: next   t: training   b: bookmark   0: back to bookmark   space: play/stop   p: panic   z/x: freeze/reset   c: TD loop   [ ]: coupling   esc/q: quit")
    elif sess.piece_name == "nodes":
        on = sess.cfg.get("nodes", {}).get("styles_on")
        y = "" if on is not None and len(on) < 2 else "y: next style   "     # chip only: nothing to move to
        print(f"sonic-bin nodes — {y}s: save this combination   l: load a saved one   space: play/stop   p: panic   c: TD loop   [ ]: coupling   esc/q: quit")
    else:
        print("sonic-bin — space: play/stop   p: panic   r: new seed   1-9: piece   arrows: section   a: auto-advance   z: freeze   x: reset   c: TD loop   [ ]: coupling   esc/q: quit")
    print(f"output: {sess.stream.device_name}  ({1000 * sess.stream.output_latency_samples / sess.sr:.1f} ms latency)")
    print(sess.osc_line())
    if sess.warning:
        print(sess.warning)
    t_start = time.time()
    last_line = last_poll = last_snap = last_freeze = 0.0
    live_line = sys.stdout.isatty()
    last_state = None
    gui_was_alive = sess.gui is not None
    try:
        while not sess.quit_requested:
            k = keys.read(0.01)
            if k in ("esc", "q"):
                break
            elif k == "space":
                sess.toggle_play()
            elif k == "p":
                sess.panic()
            elif k == "r":
                sess.new_seed()
            elif k in ("left", "right"):
                sess.section(-1 if k == "left" else 1)
            elif k and k.isdigit() and k != "0" and sess.evo is None:
                sess.switch_piece(int(k) - 1)
            elif k == "a":
                sess.toggle_auto()
            elif k in ("+", "=") and sess.evo is not None:
                sess.evo.vote(+1)
            elif k == "-" and sess.evo is not None:
                sess.evo.vote(-1)
            elif k == "b" and sess.evo is not None:
                sess.evo.bookmark()
            elif k == "n" and sess.evo is not None:
                sess.evo.skip()
            elif k == "t" and sess.evo is not None:
                sess.evo.toggle_training()
            elif k == "0" and sess.evo is not None:
                sess.evo.back()
            elif k == "z":
                sess.cyber_key("freeze")
            elif k == "x":
                sess.cyber_key("reset")
            elif k == "c":
                sess.td_key("toggle")
            elif k in ("[", "]"):
                sess.td_key("down" if k == "[" else "up")
            elif k == "y":
                sess.nodes_key("style")
            elif k == "s":
                sess.nodes_key("save")
            elif k == "l":
                sess.nodes_key("load")
            now = time.time()
            if sess.gui is not None:
                for cmd in sess.gui.commands():
                    sess.handle(cmd)
                if gui_was_alive and not sess.gui.alive:
                    gui_was_alive = False
                    log.warning("window closed or crashed; audio continues (terminal keys still work)")
            sess.poll_auto()
            sess.poll_td(now)
            if sess.evo is not None:
                sess.evo.poll()
            if sess.nodes_evo is not None:
                sess.nodes_evo.poll()
            if now - last_freeze > 5.0:
                # long-lived data (event logs, history) out of the garbage collector's
                # reach, so its sweeps stay short (normal freeing is unaffected)
                gc.freeze()
                last_freeze = now
            if now - last_poll > 0.25:
                sess.poll_reload()
                sess.watchdog()
                sess.poll_cyber_log()
                last_poll = now
            warn = sess.check()
            if sess.gui is not None and gui_was_alive and now - last_snap > 1 / 30:
                tree = sess.tree_message(now)
                if tree is not None:
                    sess.gui.send(tree)
                sess.gui.send(("snap", sess.snapshot(warn)))
                last_snap = now
            if now - last_line > 0.1:
                if live_line:
                    # a real terminal: one status line, redrawn in place
                    line = sess.status()
                    if warn:
                        line += "  ! " + "; ".join(warn)
                    import shutil
                    width = max(20, shutil.get_terminal_size((160, 20)).columns - 1)
                    sys.stdout.write("\r" + line[:width].ljust(width))
                    sys.stdout.flush()
                else:
                    # output panel / log: one plain line whenever something changes
                    e = sess.engine
                    sec = e.piece.sections[e.sec_idx][0] if e.piece and e.piece.sections else ""
                    state = (e.piece.name if e.piece else "", e.piece.seed if e.piece else 0,
                             "play" if e.playing else "stop", sec, tuple(warn))
                    if state != last_state:
                        last_state = state
                        msg = f"{state[0]}  seed {state[1]}  {state[2]}" + (f"  section {sec}" if sec else "")
                        print(msg + ("  ! " + "; ".join(warn) if warn else ""), flush=True)
                last_line = now
            if args.seconds and now - t_start > args.seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        keys.restore()
        sess.stop()
        print()
        med, mx = sess.stream.load_stats()
        log.info("stopped. xruns %d, callback load median %.1f%% max %.1f%%; slowest callback %.1f ms at +%.2f s",
                 sess.stream.xruns, 100 * med, 100 * mx, 1000 * sess.stream.worst,
                 sess.stream.worst_at - sess.t_audio_start)
        sl = sess.stream.slow
        if sl:
            log.info("callbacks over half the block time: %d (%s)", len(sl),
                     ", ".join(f"{1000 * d:.1f} ms at +{t - sess.t_audio_start:.1f} s" for t, d in sl[:30]))
        else:
            log.info("callbacks over half the block time: none")
        for t, g, d, col in gc_pauses:
            log.info("diag: garbage collection gen %d took %.1f ms at +%.1f s (%d freed)", g, 1000 * d,
                     t - sess.t_audio_start, col)
        c = sess.engine.cyber
        if c is not None:
            st = c.state()
            log.info("cyber: %d ticks, %d late, tension %.2f, %d step changes, safety mute %s",
                     st.get("ticks", c.k), c.late, st.get("tension", 0.0), st.get("step_changes", 0),
                     sess.engine.bus.muted)
            if c.late_at:
                log.info("cyber: late ticks at %s s", ", ".join(f"{(s_ - c.start) / sess.sr:.1f}" for s_ in c.late_at))
        print(f"stopped. dropouts: {sess.stream.xruns}   audio thread load: median {100 * med:.1f}%, worst {100 * mx:.1f}%")
    return 0
