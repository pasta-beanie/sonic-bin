"""Main-process side of the GUI.

The window runs in its own process (spawned), so a frozen or crashed window
can never take the interpreter away from the audio thread. Communication is
two bounded queues, and the main side only ever uses non-blocking calls; if
the window stops reading, messages are dropped, never waited on.

to_gui:   ("osc", address, args)   events, delivered at the moment they are heard
          ("snap", dict)           ~30 Hz compact status (Session.snapshot)
          ("tree", nodes)          the bounded ancestry slice, only when it changes (and every 10 s)
          ("quit",)
from_gui: ("play_toggle",) ("panic",) ("seed",) ("piece", index) ("section", +1|-1)
          ("mute", layer_name, on) ("auto",) ("vote", +1|-1) ("next",) ("training",) ("bookmark",) ("back",)
          ("freeze",) ("reset",) ("td", "toggle"|"up"|"down") ("quit",)
"""
from __future__ import annotations

import multiprocessing as mp
import queue

FORWARD = {"/sonicbin/onset", "/sonicbin/section", "/sonicbin/cut", "/sonicbin/piece"}


def _gui_entry(to_gui, from_gui, gui_cfg):
    from .app import main
    main(to_gui, from_gui, gui_cfg)


class GuiBridge:
    def __init__(self, gui_cfg: dict):
        ctx = mp.get_context("spawn")
        self.to_gui = ctx.Queue(maxsize=4000)
        self.from_gui = ctx.Queue(maxsize=500)
        self.proc = ctx.Process(target=_gui_entry, args=(self.to_gui, self.from_gui, gui_cfg),
                                name="sonic-bin-gui", daemon=True)
        self.dropped = 0

    def start(self):
        self.proc.start()

    @property
    def alive(self) -> bool:
        return self.proc.is_alive()

    def send(self, item) -> None:
        try:
            self.to_gui.put_nowait(item)
        except queue.Full:
            self.dropped += 1
        except (ValueError, OSError):      # queue closed during shutdown
            pass

    def on_event(self, addr, args):
        """EventPump listener: runs at the moment each event is heard."""
        if addr in FORWARD:
            self.send(("osc", addr, args))

    def commands(self):
        while True:
            try:
                yield self.from_gui.get_nowait()
            except queue.Empty:
                return
            except (ValueError, OSError):
                return

    def stop(self):
        self.send(("quit",))
        self.proc.join(timeout=1.5)
        if self.proc.is_alive():
            self.proc.terminate()
            self.proc.join(timeout=1.0)
        for q in (self.to_gui, self.from_gui):
            q.cancel_join_thread()
            q.close()
