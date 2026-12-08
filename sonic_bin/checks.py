"""Startup checks: a short checklist printed before the music starts.

Each check returns Check(status, text) with status "ok", "warn" or "fail".
Checks may adjust the config to a safe fallback (e.g. a missing audio device
-> the system default) so a performance never fails to start.
"""
from __future__ import annotations

import socket
import sys
from dataclasses import dataclass

from .engine.piece import PieceInstance


@dataclass
class Check:
    status: str      # ok / warn / fail
    text: str

    def line(self) -> str:
        mark = {"ok": "ok  ", "warn": "note", "fail": "FAIL"}[self.status]
        return f"  [{mark}] {self.text}"


def python_version() -> Check:
    v = sys.version_info
    if v < (3, 11):
        return Check("fail", f"Python {v.major}.{v.minor}: sonic-bin needs 3.11 or newer")
    return Check("ok", f"Python {v.major}.{v.minor}.{v.micro}")


def audio(cfg: dict) -> list[Check]:
    from .config import section
    a = cfg["audio"] = section("audio", cfg)
    want = str(a["device"]).strip()
    if want.lower() == "none":
        return [Check("warn", "audio: silent mode (--device none): OSC and visuals only")]
    try:
        import sounddevice as sd
        devices = sd.query_devices()
    except Exception as ex:
        a["device"] = "none"
        return [Check("fail", f"audio: no sound system available ({ex}); running silent")]
    outs = [(i, d) for i, d in enumerate(devices) if d["max_output_channels"] >= 2]
    if not outs:
        a["device"] = "none"
        return [Check("fail", "audio: no stereo output device found; running silent")]
    out = []
    idx = None
    if want:
        match = [(i, d) for i, d in outs if want.lower() in d["name"].lower()]
        if match:
            idx = match[0][0]
        else:
            out.append(Check("warn", f"audio: device {want!r} not found; using the system default instead"))
            a["device"] = ""
    if idx is None:
        try:
            idx = sd.default.device[1]
            if idx is None or idx < 0:
                idx = outs[0][0]
        except Exception:
            idx = outs[0][0]
    d = devices[idx]
    try:
        sd.check_output_settings(device=idx, samplerate=a["samplerate"], channels=2, dtype="float32")
    except Exception as ex:
        out.append(Check("fail", f"audio: {d['name']} refuses {a['samplerate']} Hz stereo ({ex})"))
        return out
    rate = d["default_samplerate"]
    if int(rate) != int(a["samplerate"]):
        out.append(Check("warn", f"audio: {d['name']} runs at {rate / 1000:g} kHz; macOS/Windows will resample "
                                 f"(clicks slightly softened). Set it to {a['samplerate'] / 1000:g} kHz for exact clicks"))
    else:
        out.append(Check("ok", f"audio: {d['name']} at {rate / 1000:g} kHz"))
    if any(w in d["name"].lower() for w in ("airpods", "bluetooth", "wh-", "wf-", "bose", "beats")):
        out.append(Check("warn", "audio: looks like Bluetooth: expect ~150-250 ms extra delay; "
                                 "set osc.visual_offset_ms if visuals run ahead"))
    return out


def _udp_port_busy(port: int) -> bool | None:
    """True if a program already listens on this UDP port on this machine."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("0.0.0.0", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def osc(cfg: dict) -> list[Check]:
    from .config import section
    o = cfg["osc"] = section("osc", cfg)
    if not o["enabled"]:
        return [Check("warn", "osc: switched off in config.toml")]
    host, port = str(o["host"]), int(o["port"])
    verbose = bool(o["verbose"])
    ports = [port] + ([int(o["chop_port"])] if (verbose and o["chop_mirror"]) else [])
    bad = [p for p in ports if not 1 <= p <= 65535]
    if bad:
        o["enabled"] = False
        return [Check("fail", f"osc: port {bad[0]} is not a valid port number; OSC off")]
    try:
        socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        o["enabled"] = False
        return [Check("fail", f"osc: cannot find host {host!r}; OSC off (check osc.host in config.toml)")]
    local = host in ("127.0.0.1", "localhost", "0.0.0.0")
    if not local:
        return [Check("ok", f"osc: sending to {host}:{'/'.join(map(str, ports))} "
                            "(another computer: make sure its firewall allows UDP on these ports)")]
    out = []
    for p, what in zip(ports, ("OSC In DAT", "OSC In CHOP") if verbose else ("OSC In CHOP",)):
        busy = _udp_port_busy(p)
        if busy:
            out.append(Check("ok", f"osc: something is listening on port {p} (TouchDesigner {what}?)"))
        else:
            out.append(Check("warn", f"osc: nothing is listening on port {p} yet; "
                                     f"open TouchDesigner with an {what} on {p} whenever you like"))
    return out


def pieces(names: list[str], sr: int, safety: dict) -> list[Check]:
    bad = []
    for n in dict.fromkeys(names):
        try:
            PieceInstance(n, None, sr, safety)
        except BaseException as ex:
            from .engine.reload import short_error
            bad.append(f"{n} ({short_error(ex)})")
    if bad:
        return [Check("fail", f"pieces: {len(bad)} cannot load: {'; '.join(bad)}")]
    return [Check("ok", f"pieces: {', '.join(dict.fromkeys(names))} load{'s' if len(set(names)) == 1 else ''}")]


def run_all(cfg: dict, names=("nodes",)) -> list[Check]:
    out = [python_version()]
    out += audio(cfg)
    out += osc(cfg)
    out += pieces(list(names), cfg["audio"]["samplerate"], cfg["safety"])
    return out
