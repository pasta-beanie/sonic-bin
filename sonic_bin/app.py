"""Live session: the four nodes (python3 run.py): audio stream + control loop
(terminal keys, the habitat page, status line, logging).

The audio callback never waits on anything here: this thread only pushes
commands into the lock-free queue and reads plain numbers back for display.
"""
from __future__ import annotations

import gc
import logging
import math
import os
import sys
import time

from . import config as config_mod
from .engine.audio import AudioStream, Engine, NullStream
from .engine.piece import PieceInstance
from .engine.reload import Reloader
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
    def __init__(self, cfg: dict, piece: str = "nodes", seed: int | None = None):
        self.cfg = cfg
        self.muted_roles: set[str] = set()     # voices muted from the page
        a = cfg["audio"]
        self.sr = a["samplerate"]
        self.engine = Engine(sr=self.sr, max_block=max(4096, a["blocksize"] * 2), safety=cfg["safety"])
        silent = str(a.get("device", "")).strip().lower() == "none"
        self.stream = NullStream(self.engine, a) if silent else AudioStream(self.engine, a)
        self.pump = None
        self.reloader = Reloader(self.sr, cfg["safety"])
        self.engine.cyber_enabled = False       # the four nodes have no regulators of their own
        dp = cfg.get("depth", {})
        if dp.get("enabled", True):              # the room and the echo (each style sets its own space)
            from .engine.depth import Depth
            self.engine.set_depth(Depth(self.sr, self.engine.max_block, dp, seed=int(time.time()),
                                        events=self.engine.events))
        self.osc_in = None
        self.nodes_evo = None          # the four nodes' newcomers, from the style's population
        self._combo_i: dict = {}       # L: which saved combination each style is on
        self.piece_name = piece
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
        self._start_td()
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
        self.engine.commands.push("play", self.inst)
        if self.piece_name == "nodes" and self.cfg.get("nodes", {}).get("evolve", True):
            from .nodes.evolution import NodesEvolution
            style = getattr(getattr(self.inst, "module", None), "STYLE", "ambient")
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
                "volume": self.engine.bus.volume_target})       # Ears hears what the speakers get
            self.ears.start(self.pump)
        except Exception:
            log.exception("Ears live tap unavailable")
            self.ears = None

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
        self._td_t = 0.0
        self._td_announce = 0.0

    def _td_notify(self, addr, args):
        if self.pump is not None and self.pump.osc is not None:
            self.pump.osc.send(addr, args)

    def poll_td(self, now: float):
        """~25 times a second: the picture's motion reaches the four nodes (it moves their activity)."""
        cp = self.coupling
        if cp is None or now - self._td_t < 0.04:
            return
        self._td_t = now
        cp.update(now, None)
        self.engine.picture = {"motion": float(cp.values.get("motion", 0.5)),
                               "weight": float(cp.effective) if cp.linked else 0.0}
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

    def panic(self):
        self.engine.commands.push("panic")
        log.info("panic")

    def handle(self, cmd: tuple):
        """Commands from the habitat page."""
        op = cmd[0]
        log.info("window key: %s (+%.2f s)", cmd, time.perf_counter() - self.t_audio_start)
        if op == "play_toggle":
            self.toggle_play()
        elif op == "panic":
            self.panic()
        elif op == "td":
            self.td_key(cmd[1])
        elif op == "nodes":
            self.nodes_key(*cmd[1:])
        elif op == "volume":
            self.engine.commands.push("volume", float(cmd[1]))
        elif op == "mute":
            self.mute_role(cmd[1], cmd[2])
        elif op == "evo_rate" and self.nodes_evo is not None:
            self.nodes_evo.rate = max(0.0, min(1.0, float(cmd[1])))
        elif op == "quit":
            self.quit_requested = True

    # --- the habitat page ----------------------------------------------------------
    def start_web(self):
        """The habitat page, served from this process."""
        from .web.bridge import WebBridge
        self.gui = WebBridge(self.cfg.get("web", {}))
        self.gui.start()
        self.pump.listeners.append(self.gui.on_event)
        print(f"habitat: {self.gui.url}")
        if self.cfg.get("web", {}).get("open_browser", True):
            import webbrowser
            webbrowser.open(self.gui.url)

    def snapshot(self, warn: list[str]) -> dict:
        """The habitat page's status, ~30 times a second (the page reads the four nodes from "nodes")."""
        e = self.engine
        p = e.piece
        cp = getattr(self, "coupling", None)
        return {
            "piece": p.name if p else self.piece_name,
            "bpm": e.transport.bpm if e.transport else 0.0,
            "playing": e.playing and not e.panicking,
            "panicking": e.panicking,
            "volume": round(e.bus.volume_target, 3),
            "layers": [l.name for l in p.layers] if p else [],
            "warn": warn,
            "td": self.td_snapshot(cp) if cp is not None else None,
            "nodes": self.nodes_view(p),
            "meters": self.nodes_meters(p),
            "mutes": sorted(self.muted_roles),
        }

    def nodes_key(self, op: str, *args):
        """The four-node mode's own keys (Y: the next world, on the next bar line)."""
        g = getattr(getattr(getattr(self.engine.piece, "ctx", None), "state", None), "group", None)
        if g is None:
            return
        if op == "style":
            log.info("nodes: style %s from the next 4-bar line", g.cycle_style())
            if self.cfg.get("nodes", {}).get("favourite_with_style", False):
                self.load_combo(g, newest=True)         # the style starts from its newest favourite
        elif op == "save":
            from .nodes import combos
            from .nodes.group import NODES
            path = combos.save(g)
            g.combo = f"{g.style_name}/{path.stem}"
            w = int(self.cfg.get("nodes", {}).get("combo_votes", combos.VOTES))
            if self.nodes_evo is not None and w > 0:
                self.nodes_evo.vote_combo(g, w)
            log.info("nodes: saved %s (%d votes each for %s)", path, w if self.nodes_evo is not None else 0,
                     ", ".join(g.nodes[r].gid for r in NODES))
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
        g.pending = {"style": c["style"], "chord": c["chord"], "nodes": built,
                     "info": info, "name": f"{style}/{paths[i].stem}"}
        log.info("nodes: %s from the next 4-bar line (%d of %d in %s)", paths[i].name, i + 1, len(paths), style)

    def nodes_meters(self, p):
        """Each voice's level right now, 0-1 (-60 dBFS -> 0), for the page's meters; None for other pieces."""
        g = getattr(getattr(getattr(p, "ctx", None), "state", None), "group", None)
        m = self.engine.layer_meter
        if g is None or m is None:
            return None
        from .nodes.group import ROLES, SLOTS
        out = {}
        for r in ROLES:
            e = sum(float(m.level[g.slot_index[n]]) for n in SLOTS[r] if n in g.slot_index)
            v = (10.0 * math.log10(e) + 60.0) / 60.0 if e > 0 else 0.0
            out[r] = round(min(1.0, max(0.0, v)), 2)
        return out

    def mute_role(self, role: str, on: bool):
        """The page's mute button on one voice: silences its layers until pressed again (not saved)."""
        from .nodes.group import SLOTS
        (self.muted_roles.add if on else self.muted_roles.discard)(role)
        for name in SLOTS[role]:
            self.engine.commands.push("mute", name, bool(on))
        log.info("nodes: %s %s", role, "muted" if on else "unmuted")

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

    @staticmethod
    def _plain_event(src: str, text: str) -> str | None:
        """The page's wording for a TD-loop note; None = not worth showing."""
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

    def stop(self):
        # fade out first: the rest closes in silence (the breeder can take seconds to leave)
        self.engine.commands.push("panic")
        t = time.time()
        while not self.engine.bus.silent and time.time() - t < 0.3:
            time.sleep(0.01)
        time.sleep(0.05)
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


def run(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="run.py", description="sonic-bin: a generative ambient soundscape")
    ap.add_argument("piece", nargs="?", default="nodes", choices=["nodes"],
                    help="optional; 'nodes' is the only mode (kept so 'run.py nodes' still works)")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--device", help="output device (part of its name), or 'none' for silent (OSC only)")
    ap.add_argument("--seconds", type=float, help="quit automatically after this many seconds")
    ap.add_argument("--no-keys", action="store_true", help="ignore terminal keys")
    ap.add_argument("--no-gui", action="store_true", help="no habitat page (terminal only)")
    ap.add_argument("--osc-verbose", action="store_true",
                    help="send every OSC message (the /sonicbin/... set, CHOP mirror, tree), not only the /sb/ contract")
    ap.add_argument("--coupling", type=float, help="TouchDesigner loop: start with the loop ON at this coupling 0-1 "
                         "(without it the loop starts off; C turns it on)")
    ap.add_argument("--style", choices=_styles.playable(),
                    help="start in this style (default: config.toml [nodes] style); Y moves on")
    ap.add_argument("--rate", type=float, help="how fast organisms are replaced, 0-1 (default: config.toml [nodes] "
                         "evolution_rate; the page's slider moves it); 1 = ~4 min each")
    args = ap.parse_args(argv)
    if args.rate is not None:
        os.environ["SONICBIN_NODES_RATE"] = str(min(1.0, max(0.0, args.rate)))   # read by pieces/nodes.py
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
    if args.coupling is not None:
        cfg.setdefault("td", {})["coupling"] = max(0.0, min(1.0, args.coupling))
        cfg["td"]["loop_on"] = True
    if args.osc_verbose:
        cfg["osc"]["verbose"] = True
    setup_logging()
    from . import checks
    print("sonic-bin — startup checks")
    results = checks.run_all(cfg)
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
    if not args.no_gui:
        try:
            sess.start_web()
        except Exception as ex:
            print(f"sonic-bin: the habitat page could not start ({ex}); continuing in the terminal")
            log.exception("habitat page failed to start")

    keys = Keys(enabled=not args.no_keys)
    print()
    on = sess.cfg.get("nodes", {}).get("styles_on")
    y = "" if on is not None and len(on) < 2 else "y: next style   "     # one style: nothing to move to
    print(f"sonic-bin — {y}s: save this combination   l: load a saved one   space: play/stop   p: panic   c: TD loop   [ ]: coupling   esc/q: quit")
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
                    log.warning("habitat page closed or failed; audio continues (terminal keys still work)")
            sess.poll_td(now)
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
                last_poll = now
            warn = sess.check()
            if sess.gui is not None and gui_was_alive and now - last_snap > 1 / 30:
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
                    state = (e.piece.name if e.piece else "", e.piece.seed if e.piece else 0,
                             "play" if e.playing else "stop", tuple(warn))
                    if state != last_state:
                        last_state = state
                        msg = f"{state[0]}  seed {state[1]}  {state[2]}"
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
        print(f"stopped. dropouts: {sess.stream.xruns}   audio thread load: median {100 * med:.1f}%, worst {100 * mx:.1f}%")
    return 0
