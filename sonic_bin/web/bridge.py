"""The habitat page's side in the main process (send, on_event, commands, alive, start, stop):
it serves one HTML page from Python's built-in web server, on this Mac only (127.0.0.1).

GET /          the page (ambient.html, the ambient player)
GET /classic   the old habitat page (habitat.html), kept as a fallback while the new one is new
GET /workbench the Organism Workbench (workbench.html, sonic_bin/tools/workbench.py): one organism's genes
               as sliders, an edited copy heard for 10 s; read-only (nothing is written to the population)
GET /workbench/organisms, /workbench/genes?id=<id>   its JSON
POST /workbench/render   {"id", "edits", "world", "seconds", "warm"} -> audio/wav (the copy, mastered)
GET /stream    Server-Sent Events: "snap" (the status, sent only when it changed, at most 10 a
               second; "meters" holds each voice's level) and "o" (an onset: layer) and "s" (a step: step, bar; one a second), at the moment
               they are heard
GET /notes?ids=a,b,...   Ben's notes on those organisms and whether he kicked them out (evo/notes.py)
POST /verdict  Ben's verdict on one organism, by id (evo/verdicts.py), kept at once; the answer says
               what was recorded ({"id", "vote", "note", "kicked"}) for the page to show:
               {"id", "role", "world", "vote": 1 | -1 | 0, "text"}  a + / - vote, the note typed above it with it
                                                                    (vote 0: a note alone)
               {"id", "role", "world", "kick": true}                kick it out (confirmed on the page); the
                                                                    group lets it go at the next bar line
POST /cmd      {"cmd": "play_toggle" | "panic" | "td_toggle" | "td_up" | "td_down" | "save" | "load"},
               or {"cmd": "evo_rate", "value": 0-1} (the evolution rate slider),
               or {"cmd": "volume", "value": 0-1} (the master gain, before the limiter; it can only turn down),
               or {"cmd": "mute", "role": "texture", "on": true | false} (silence one voice, from the page only)

Closing the page quits sonic-bin: once a page has been open,
and the last one has gone for CLOSE_GRACE_S (long enough for a reload), commands() says quit.

Nothing here ever waits on the page: events go into a small queue per open page and are
dropped if the page stops reading. Commands need the X-Sonicbin header, which other web pages
can't send to this address, and the Host must be this Mac.
"""
from __future__ import annotations

import json
import logging
import math
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("sonicbin.web")

PAGE = Path(__file__).with_name("ambient.html")
CLASSIC = Path(__file__).with_name("habitat.html")
WORKBENCH = Path(__file__).with_name("workbench.html")
COMMANDS = {"play_toggle": ("play_toggle",), "panic": ("panic",), "td_toggle": ("td", "toggle"),
            "td_up": ("td", "up"), "td_down": ("td", "down"),
            "save": ("nodes", "save"), "load": ("nodes", "load"), "new": ("nodes", "new")}
VOTE_ROLES = ("drone", "pad", "texture", "accents")
SNAP_KEYS = ("piece", "playing", "layers", "warn", "td", "nodes", "volume", "meters", "mutes")
SNAP_EVERY_S = 0.1           # the status goes out at most this often (and only when it changed)
SNAP_ANYWAY_S = 5.0          # ... and at least this often, for a page that just opened
CLOSE_GRACE_S = 1.0          # the last page gone this long: quit (a reload is back within ~20 ms)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        """A page that closes or reloads drops its connection: normal, not worth a traceback."""
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        log.exception("habitat page: request from %s failed", client_address)


class WebBridge:
    def __init__(self, web_cfg: dict | None = None):
        cfg = web_cfg or {}
        self.port = int(cfg.get("port", 8765))
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.clients: list[queue.Queue] = []
        self.lock = threading.Lock()
        self.cmds: queue.Queue = queue.Queue(maxsize=100)
        self.dropped = 0
        self._snap = None             # the last status sent (as JSON) ...
        self._snap_t = 0.0            # ... and when
        self.quit_when_closed = bool(cfg.get("quit_when_closed", True))
        self._seen_page = False       # a page has been open ...
        self._gone_at = None          # ... and when the last one left (None while one is open)
        self.notes_root = cfg.get("notes_root")   # where the notes are kept (None: the population, evo/view.home())
        self.verdicts = None          # evo/verdicts.Verdicts, set by the app; None: built from notes_root on first use
        self.on_reaction = None       # the app's react(kind, id, role, **extra): each verdict's moment is kept
        self.silent_part = None       # the app's Console.silent(role, id): what plays instead of a silent part

    # --- the server ----------------------------------------------------------------------
    def start(self) -> None:
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):          # quiet: the terminal is sonic-bin's
                pass

            def _local(self) -> bool:
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
                return host in ("127.0.0.1", "localhost", "[::1]")

            def _reply(self, code: int, body: bytes = b"", ctype: str = "text/plain; charset=utf-8"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if not self._local():
                    return self._reply(403)
                path = self.path.split("?", 1)[0]          # "/?demo" is still the page
                if path in ("/", "/index.html"):
                    return self._reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
                if path in ("/classic", "/habitat.html"):
                    return self._reply(200, CLASSIC.read_bytes(), "text/html; charset=utf-8")
                if path == "/stream":
                    return self._stream()
                if path == "/workbench":
                    return self._reply(200, WORKBENCH.read_bytes(), "text/html; charset=utf-8")
                if path.startswith("/workbench/"):
                    return self._workbench_get(path, self.path.partition("?")[2])
                if path == "/notes":
                    return self._notes_get(self.path.partition("?")[2])
                return self._reply(404)

            def _notes_root(self):
                return bridge.verdicts_now().root            # where the verdicts are kept

            def _notes_get(self, query: str):
                from urllib.parse import parse_qs
                from ..evo import notes as N
                ids = [i for i in ",".join(parse_qs(query).get("ids") or [""]).split(",") if i][:16]
                try:
                    ids = [N.clean_id(i) for i in ids]
                except ValueError as ex:
                    return self._json({"error": str(ex)}, 400)
                return self._json(N.for_ids(self._notes_root(), ids))

            def _verdict_post(self):
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 16000:
                        return self._json({"error": "too long"}, 413)
                    body = json.loads(self.rfile.read(n) or b"{}")
                    role, world, text = body.get("role"), body.get("world") or "", body.get("text") or ""
                    vote = body.get("vote", 0)
                    if role not in VOTE_ROLES or not isinstance(world, str) or not isinstance(text, str):
                        raise ValueError("a verdict needs a part, a world and text")
                    instead = bridge.silent_part(role, str(body.get("id"))) if bridge.silent_part else None
                    if instead and (body.get("kick") is True or vote):     # a vote would judge what nobody hears
                        if bridge.on_reaction is not None:                  # still a reaction: to what he heard instead
                            bridge.on_reaction("refused", str(body.get("id")), role, heard=instead, text=text or None,
                                               vote=-3 if body.get("kick") is True else vote)
                        return self._json({"error": f"{body.get('id')} makes no sound in this world: what you hear "
                                           f"in the {role} is {instead}. Votes and kick-outs there aren't counted; "
                                           f"a note alone (⌘-Enter) is kept."}, 409)
                    if body.get("kick") is True:
                        d = bridge.verdicts_now().kick(body.get("id"), role, world)
                        bridge.put(("nodes", "kick", role, d["id"]))     # the group lets it go at the next bar line
                    else:
                        if isinstance(vote, bool):                      # true == 1: not a vote
                            raise ValueError("a vote is +1, -1 or 0")
                        d = bridge.verdicts_now().judge(body.get("id"), vote, role, world, text, heard=instead or "")
                except (ValueError, AttributeError, TypeError) as ex:
                    return self._json({"error": str(ex)}, 400)
                except OSError as ex:
                    log.exception("habitat page: a verdict could not be kept")
                    return self._json({"error": str(ex)}, 500)
                log.info("habitat: verdict on %s (%s)", d["id"], "kicked out" if d["kicked"]
                         else f"{d['vote']:+d}" + (" with a note" if d["note"] else ""))
                if bridge.on_reaction is not None:
                    kind = "kick" if d["kicked"] else ("vote" if d["vote"] else "note")
                    bridge.on_reaction(kind, d["id"], role, vote=d["vote"] or None, text=text or None,
                                       note_t=(d["note"] or {}).get("t"))
                return self._json(d)

            def _json(self, obj, code: int = 200):
                return self._reply(code, json.dumps(obj).encode(), "application/json")

            def _workbench_get(self, path: str, query: str):
                from urllib.parse import parse_qs
                from ..tools import workbench as W
                try:
                    if path == "/workbench/organisms":
                        return self._json({"organisms": W.organisms(), "worlds": list(W.WORLDS),
                                           "seconds": W.RENDER_S, "warm": W.WARM_S})
                    if path == "/workbench/genes":
                        return self._json(W.genes((parse_qs(query).get("id") or [""])[0]))
                except KeyError:
                    return self._json({"error": "no such organism in the current population"}, 404)
                except Exception as ex:                 # the live set carries on whatever the workbench does
                    log.exception("workbench: %s failed", path)
                    return self._json({"error": str(ex)}, 500)
                return self._reply(404)

            def _workbench_render(self):
                from ..tools import workbench as W
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 64000:
                        return self._json({"error": "too much"}, 413)
                    body = json.loads(self.rfile.read(n) or b"{}")
                    g, repairs = W.edited(str(body.get("id", "")), body.get("edits") or {})
                    wav, rep = W.render_wav(g, float(body.get("seconds", W.RENDER_S)), str(body.get("world", "ambient")),
                                            float(body.get("warm", W.WARM_S)))
                except KeyError:
                    return self._json({"error": "no such organism in the current population"}, 404)
                except (ValueError, TypeError, AttributeError) as ex:
                    return self._json({"error": str(ex)}, 400)
                except Exception as ex:
                    log.exception("workbench: render failed")
                    return self._json({"error": str(ex)}, 500)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(wav)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Workbench-Report", json.dumps({**rep, "repairs": repairs}))
                self.end_headers()
                self.wfile.write(wav)

            def do_POST(self):
                if not self._local() or self.headers.get("X-Sonicbin") != "1":
                    return self._reply(403)
                if self.path.split("?", 1)[0] == "/workbench/render":
                    return self._workbench_render()
                if self.path.split("?", 1)[0] == "/verdict":
                    return self._verdict_post()
                try:
                    n = min(int(self.headers.get("Content-Length") or 0), 1000)
                    body = json.loads(self.rfile.read(n) or b"{}")
                    cmd = COMMANDS.get(body.get("cmd"))
                    if body.get("cmd") == "evo_rate":     # the evolution rate slider: 0-1
                        v = float(body.get("value"))
                        cmd = ("evo_rate", v) if 0.0 <= v <= 1.0 else None
                    elif body.get("cmd") == "volume":     # the volume slider: 0-1 (the bus clamps it again)
                        v = float(body.get("value"))
                        cmd = ("volume", v) if math.isfinite(v) and 0.0 <= v <= 1.0 else None
                    elif body.get("cmd") == "mute":       # a voice's mute button
                        r, on = body.get("role"), body.get("on")
                        cmd = ("mute", r, on) if r in VOTE_ROLES and isinstance(on, bool) else None
                except (ValueError, AttributeError, TypeError):
                    cmd = None
                if cmd is None:
                    return self._reply(400)
                bridge.put(cmd)
                return self._reply(204)

            def _stream(self):
                q: queue.Queue = queue.Queue(maxsize=600)
                with bridge.lock:                   # listening before the page hears back
                    bridge.clients.append(q)
                    bridge._seen_page, bridge._gone_at = True, None
                    if bridge._snap is not None:
                        q.put_nowait(b"event: snap\ndata: " + bridge._snap + b"\n\n")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    while bridge.server is not None:
                        try:
                            chunk = q.get(timeout=10.0)
                        except queue.Empty:
                            chunk = b": still here\n\n"
                        if chunk is None:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    with bridge.lock:
                        if q in bridge.clients:
                            bridge.clients.remove(q)
                        if not bridge.clients:
                            bridge._gone_at = time.monotonic()

        for port in range(self.port, self.port + 10):   # the first free port from the configured one
            try:
                self.server = _Server(("127.0.0.1", port), Handler)
                break
            except OSError:
                continue
        if self.server is None:
            raise OSError(f"no free port for the habitat page in {self.port}-{self.port + 9}")
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.5},
                                       name="sonic-bin-web", daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    @property
    def alive(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def put(self, cmd: tuple) -> None:
        """A command for the main thread (dropped if it is 100 behind)."""
        try:
            self.cmds.put_nowait(cmd)
        except queue.Full:
            pass

    def verdicts_now(self):
        """Where the page's verdicts go: the app's (set before start), else the notes' population's,
        counted at its breeder's next start."""
        if self.verdicts is None:
            from ..evo.verdicts import for_habitat
            from ..evo.view import home
            self.verdicts = for_habitat({}, self.notes_root or home())
        return self.verdicts

    def stop(self) -> None:
        srv, self.server = self.server, None
        with self.lock:
            for q in self.clients:
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass
        if srv is not None:
            srv.shutdown()
            srv.server_close()

    # --- what the page receives ------------------------------------------------------------
    def _broadcast(self, chunk: bytes) -> None:
        with self.lock:
            for q in self.clients:
                try:
                    q.put_nowait(chunk)
                except queue.Full:
                    self.dropped += 1

    def send(self, item) -> None:
        """("snap", dict) from the main loop (~30 a second); anything else is ignored."""
        if item[0] != "snap":
            return
        if not self.clients:                # no page open: nothing to prepare (a page that opens
            self._snap = None               # gets the next one, within SNAP_EVERY_S)
            return
        now = time.monotonic()
        if now - self._snap_t < SNAP_EVERY_S:
            return
        d = item[1]
        body = json.dumps({k: d.get(k) for k in SNAP_KEYS}, separators=(",", ":"),
                          default=lambda o: o.item() if hasattr(o, "item") else str(o)).encode()
        if body == self._snap and now - self._snap_t < SNAP_ANYWAY_S:
            return
        self._snap, self._snap_t = body, now
        self._broadcast(b"event: snap\ndata: " + body + b"\n\n")

    def on_event(self, addr, args) -> None:
        """EventPump listener: runs at the moment each event is heard."""
        if not self.clients:
            return
        if addr == "/sonicbin/onset":
            self._broadcast(b"event: o\ndata: %d\n\n" % int(args[0]))
        elif addr == "/sonicbin/step":
            self._broadcast(b"event: s\ndata: %d %d\n\n" % (int(args[0]), int(args[1])))

    def commands(self):
        if (self.quit_when_closed and self._seen_page and self._gone_at is not None
                and time.monotonic() - self._gone_at > CLOSE_GRACE_S):
            self._gone_at = None
            yield ("quit",)
        while True:
            try:
                yield self.cmds.get_nowait()
            except queue.Empty:
                return
