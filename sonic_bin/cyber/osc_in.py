"""OSC in from TouchDesigner (Phase 7).

Listens on UDP (default port 7001) for /td/<name> value messages and writes them
to a sensor bus as "td/<name>", clipped to 0-1 and timestamped (wall clock).
coupling.py smooths them, fades them when TouchDesigner goes quiet, and turns
them into target shifts.
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("sonic-bin")


class OscIn:
    def __init__(self, bus, port: int = 7001, host: str = "0.0.0.0", clock=time.time):
        self.bus, self.port, self.host, self.clock = bus, int(port), host, clock
        self.server = None
        self.thread = None
        self.received = 0

    def _handler(self, address, *args):
        if not address.startswith("/td/") or not args:
            return
        try:
            v = float(args[0])
        except (TypeError, ValueError):
            return
        self.bus.write("td/" + address[4:], v, self.clock(), source="osc_in")
        self.received += 1

    def start(self) -> bool:
        from pythonosc.dispatcher import Dispatcher
        from pythonosc.osc_server import ThreadingOSCUDPServer
        d = Dispatcher()
        d.set_default_handler(self._handler)
        try:
            self.server = ThreadingOSCUDPServer((self.host, self.port), d)
        except OSError as ex:
            log.warning("OSC in: cannot listen on port %d (%s); TouchDesigner sensors off", self.port, ex)
            return False
        self.thread = threading.Thread(target=self.server.serve_forever, name="osc-in", daemon=True)
        self.thread.start()
        log.info("OSC in: listening for /td/... on port %d", self.port)
        return True

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
