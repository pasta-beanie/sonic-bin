"""Live session: the four nodes (python3 run.py): audio stream + control loop
(terminal keys, the habitat page, status line, logging).

The audio callback never waits on anything here: this thread only pushes
commands into the lock-free queue and reads plain numbers back for display.
"""
from __future__ import annotations

import gc
import logging
import os
import sys
import time

from . import config as config_mod
from .engine.audio import AudioStream, Engine, NullStream
from .engine.piece import PieceInstance
from .engine.reload import Reloader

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
        self.cfg = cfg = config_mod.complete(cfg)
        a = cfg["audio"]
        self.sr = a["samplerate"]
        self.engine = Engine(sr=self.sr, max_block=max(4096, a["blocksize"] * 2), safety=cfg["safety"])
        silent = str(a["device"]).strip().lower() == "none"
        self.stream = NullStream(self.engine, a) if silent else AudioStream(self.engine, a)
        self.pump = None
        self.reloader = Reloader(self.sr, cfg["safety"])
        self.engine.cyber_enabled = False       # the four nodes have no regulators of their own
        dp = cfg["depth"]
        if dp["enabled"]:              # the room and the echo (each style sets its own space)
            from .engine.depth import Depth
            self.engine.set_depth(Depth(self.sr, self.engine.max_block, dp, seed=int(time.time()),
                                        events=self.engine.events))
        self.osc_in = None
        self.nodes_evo = None          # the four nodes' newcomers, from the style's population
        self.verdicts = None           # Ben's votes, notes and kick-outs (evo/verdicts.py)
        self.steward = None            # holds the four, auditions when the mix stays unhealthy (nodes/steward_live.py)
        from .nodes.console import Console
        self.console = Console(lambda: self.engine.piece)   # the main thread's one hand on the group
        from .nodes.reactions import Reactions
        self.reactions = Reactions(self.console, combo_votes=int(cfg["nodes"]["combo_votes"]),
                                   mute=lambda name, on: self.engine.commands.push("mute", name, on))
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
        if self.piece_name == "nodes" and self.cfg["nodes"]["evolve"]:
            from .nodes.evolution import NodesEvolution
            style = getattr(getattr(self.inst, "module", None), "STYLE", "ambient")
            nc = self.cfg["nodes"]                       # its own population; [nodes] breeder = "pi": bred there
            self.nodes_evo = NodesEvolution(self.console, self.cfg["evolution"], style=style,
                                            breeder=nc["breeder"], pull_min=nc["pull_min"])
            self.nodes_evo.start()
        if self.piece_name == "nodes":                      # the habitat's verdicts reach the breeder
            from .evo.verdicts import Verdicts, for_habitat
            ev = self.nodes_evo
            self.verdicts = (Verdicts(ev.root, ev.box, ev.main_root) if ev is not None
                             else for_habitat(self.cfg["nodes"]))
            self.reactions.verdicts, self.reactions.evolution = self.verdicts, ev
            from .nodes.steward_live import for_session       # [steward] mode: off, shadow or act
            self.steward = for_session(self.cfg["steward"], self.console,
                                       getattr(self.ears, "ring", None), self.sr, ev,
                                       sounding=lambda: bool(self.engine.playing), engine=self.engine)

    def _start_pump(self):
        from .osc.sender import EventPump, OscOut
        oc = self.cfg["osc"]
        osc = None
        if oc["enabled"]:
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
        self.moments = None             # the sound around each of Ben's reactions (ears/moments.py)
        if self.ears is not None:
            from .ears.moments import Moments
            self.moments = Moments(self.ears.ring, self.engine.sr, playing=self.console.playing,
                                   world=lambda: self.console.world() or "")
            self.reactions.moments = self.moments

    def _start_td(self):
        """Phase 7: /td/... from TouchDesigner on port 7001 -> coupling wires -> target shifts."""
        self.coupling = None
        td = self.cfg["td"]
        if not td["enabled"]:
            return
        from .cyber.coupling import DEFAULT_WIRES, Coupling, parse_wires
        from .cyber.osc_in import OscIn
        from .cyber.sensors import SensorBus
        self.td_bus = SensorBus()
        self.osc_in = OscIn(self.td_bus, int(td["port"]))
        if not self.osc_in.start():
            self.osc_in = None
            return
        self._td_wires_default = list(td["wires"] or DEFAULT_WIRES)
        self.coupling = Coupling(self.td_bus, parse_wires(self._td_wires_default), float(td["coupling"]),
                                 bool(td["loop_on"]), notify=self._td_notify)
        self._td_t = 0.0
        self._td_announce = 0.0

    def _td_notify(self, addr, args):
        if self.pump is not None and self.pump.osc is not None:
            self.pump.osc.send(addr, args)

    def poll_td(self, now: float):
        """~25 times a second: the picture's motion, edges and brightness reach the four nodes
        (nodes/group.py _picture: accents and drone, texture, pad)."""
        cp = self.coupling
        if cp is None or now - self._td_t < 0.04:
            return
        self._td_t = now
        cp.update(now, None)
        self.engine.picture = {"motion": float(cp.values.get("motion", 0.5)),
                               "edges": float(cp.values.get("edges", 0.5)),
                               "brightness": float(cp.values.get("brightness", 0.5)),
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
            self.reactions.mute(cmd[1], cmd[2])
        elif op == "evo_rate" and self.nodes_evo is not None:
            self.nodes_evo.rate = max(0.0, min(1.0, float(cmd[1])))
        elif op == "quit":
            self.quit_requested = True

    # --- the habitat page ----------------------------------------------------------
    def start_web(self):
        """The habitat page, served from this process."""
        from .web.bridge import WebBridge
        self.gui = WebBridge(self.cfg["web"])
        self.gui.verdicts = self.verdicts
        self.gui.reactions = self.reactions             # votes, notes and kick-outs (nodes/reactions.py)
        self.reactions.later = self.gui.put             # a kick-out reaches the group on the main thread
        self.gui.start()
        self.pump.listeners.append(self.gui.on_event)
        print(f"habitat: {self.gui.url}")
        if self.cfg["web"]["open_browser"]:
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
            "nodes": self.console.view(),
            "meters": self.console.meters(e.layer_meter),
            "mutes": sorted(self.reactions.muted),
        }

    def nodes_key(self, op: str, *args):
        """The four-node mode's own keys and buttons: S save, L load, N new sound, and a kicked-out
        organism leaving the group (its verdict is already kept: evo/verdicts.py, from the page)."""
        c = self.console
        playing = c.playing()
        if playing is None:
            return
        if op == "save":
            self.reactions.save()
        elif op == "load":
            self.load_combo()
        elif op == "new" and self.nodes_evo is not None:          # the page's "new sound": all four at once
            self.nodes_evo.new_sound()
        elif op == "kick":                                      # kicked out on the page: it leaves the group
            self.reactions.kick(*args)

    def load_combo(self, newest: bool = False):
        """L: the next saved combination (Console.queue_combo), from the next 4-bar line."""
        return self.console.queue_combo(newest, self.nodes_evo.lineage_info if self.nodes_evo is not None else None)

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
        for device in (self.cfg["audio"]["device"], ""):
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
        if getattr(self, "moments", None) is not None:
            self.moments.flush()                                # before the ring goes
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
    ap.add_argument("--no-browser", action="store_true", help="serve the habitat page but don't open it (for tests)")
    ap.add_argument("--keep-playing", action="store_true",
                    help="closing the habitat page doesn't quit (the menu-bar launcher uses this; it stops sonic-bin itself)")
    ap.add_argument("--osc-verbose", action="store_true",
                    help="send every OSC message (the /sonicbin/... set, CHOP mirror, tree), not only the /sb/ contract")
    ap.add_argument("--coupling", type=float, help="TouchDesigner loop: start with the loop ON at this coupling 0-1 "
                         "(without it the loop starts off; C turns it on)")
    ap.add_argument("--rate", type=float, help="how fast organisms are replaced, 0-1 (default: config.toml [nodes] "
                         "evolution_rate; the page's slider moves it); 1 = ~4 min each")
    args = ap.parse_args(argv)

    sys.setswitchinterval(0.001)     # let the audio thread get the interpreter quickly
    import signal

    def _polite_stop(*_):            # the launcher's Stop (or kill) ends the set the same way as Esc: a fade, then a tidy close
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _polite_stop)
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
    try:
        cfg = config_mod.load()
    except config_mod.SettingsError as ex:           # a misspelt setting: one plain line, no start
        print(f"sonic-bin can't start: {ex}")
        return 1
    if args.device is not None:
        cfg["audio"]["device"] = args.device
    if args.coupling is not None:
        cfg["td"]["coupling"] = max(0.0, min(1.0, args.coupling))
        cfg["td"]["loop_on"] = True
    if args.osc_verbose:
        cfg["osc"]["verbose"] = True
    if args.keep_playing:
        cfg["web"]["quit_when_closed"] = False
    if args.no_browser:
        cfg["web"]["open_browser"] = False
    if args.rate is not None:
        cfg["nodes"]["evolution_rate"] = min(1.0, max(0.0, args.rate))
    config_mod.use(cfg)                              # this run's settings, for the group and every page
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
    print(f"sonic-bin — s: save this combination   l: load a saved one   space: play/stop   p: panic   c: TD loop   [ ]: coupling   esc/q: quit")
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
            if sess.steward is not None:
                sess.steward.poll()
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
