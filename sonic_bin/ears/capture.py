"""A Capture is what Ears listens to: stereo audio plus what the engine did meanwhile.

Three sources, one shape:
  live      the running engine (shared-memory ring + state server)
  offline   a render through the same engine code (tools/offline.py)
  wav       any WAV file (no engine information)

Times: audio[i] is output time t = i / sr seconds from the start of the capture.
Every event carries 't' = when it is heard, on the same clock.
"""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Capture:
    audio: np.ndarray                  # (N, 2) float32
    sr: int
    source: str                        # live / offline / wav
    label: str                         # piece name, "live", wav name
    events: list = field(default_factory=list)     # dicts: t, kind, args...
    state_start: dict | None = None
    state_end: dict | None = None
    notes: dict = field(default_factory=dict)

    @property
    def seconds(self) -> float:
        return len(self.audio) / self.sr


def _event_dict(e, t0_engine: int, latency: int, sr: int) -> dict:
    """Engine event tuple -> dict with its heard time t (s) relative to the capture."""
    s, kind, *args = e
    d = {"t": (int(s) + latency - t0_engine) / sr, "sample": int(s), "kind": kind}
    if kind == "onset":
        d.update(layer=args[0], velocity=args[1], layer_name=args[2], voice=args[3],
                 length=args[4] if len(args) > 4 else 0)
    elif kind == "freq":
        d.update(layer=args[0], hz=args[1])
    elif kind == "step":
        d.update(step=args[0], bar=args[1])
    elif kind == "section":
        d.update(index=args[0], name=args[1])
    elif kind == "bits":
        d.update(bits=args[0])
    elif kind == "cut":
        d.update(on=args[0])
    elif kind == "piece":
        d.update(name=args[0], seed=args[1], bpm=args[2])
    elif kind in ("sensor", "effector", "target"):
        d.update(name=args[0], value=args[1])
    elif kind in ("stepchange", "settle"):
        d.update(regulator=args[0])
    elif kind == "state":
        d.update(tension=args[0])
    elif kind == "chord":
        d.update(index=args[0], name=args[1])
    elif kind == "swap" and len(args) >= 3:     # nodes: (role, old id, new id, why)
        d.update(role=args[0], old=args[1], new=args[2])
    return d


CYBER_KINDS = ("sensor", "effector", "target", "state")


def split_cyber(events: list) -> tuple[list, dict]:
    """Musical events stay a list; the 25 Hz control streams become compact series
    {"sensor": {name: [[t, v], ...]}, "effector": {...}, "target": {...}, "tension": [[t, v], ...]}."""
    keep, series = [], {"sensor": {}, "effector": {}, "target": {}, "tension": []}
    for e in events:
        k = e["kind"]
        if k == "state":
            series["tension"].append([round(e["t"], 3), e["tension"]])
        elif k in CYBER_KINDS:
            series[k].setdefault(e["name"], []).append([round(e["t"], 3), e["value"]])
        else:
            keep.append(e)
    return keep, (series if series["tension"] or series["sensor"] else {})


def from_live(seconds: float, progress=True) -> Capture:
    """Listen to the running engine for `seconds`, starting now."""
    from .tap import EVENTS_CHUNK, LiveClient
    c = LiveClient()
    try:
        st0 = c.request(cmd="state")
        f0, head0 = c.counters()
        e_out0 = head0                                 # engine output time of frame f0
        need = int(round(seconds * c.sr))
        chunks = []
        got = 0
        t_start = time.time()
        while got < need:
            time.sleep(0.25)
            w, _ = c.counters()
            take = min(w - (f0 + got), need - got)
            if take > 0:
                chunks.append(c.read(f0 + got, f0 + got + take))
                got += take
            if progress:
                sys.stdout.write(f"\r  listening... {got / c.sr:5.1f} / {seconds:g} s")
                sys.stdout.flush()
            if time.time() - t_start > seconds + 10:
                raise RuntimeError("the engine stopped producing audio while listening")
        if progress:
            print()
        st1 = c.request(cmd="state")
        latency = c.latency
        raw, start, until = [], None, None
        while True:                            # in chunks, so sonic-bin is never held long (IDEAS 38)
            r = c.request(cmd="events", since=e_out0 - latency - 1, start=start, until=until, limit=EVENTS_CHUNK)
            if "next" not in r:                # an older sonic-bin: everything at once
                raw = r["events"]
                break
            raw += r["events"]
            if not r["more"]:
                break
            start, until = r["next"], r["until"]
    finally:
        c.close()
    audio = np.concatenate(chunks)[:need]
    events = [_event_dict(e, e_out0, latency, c.sr) for e in raw]
    events = [e for e in events if 0 <= e["t"] < len(audio) / c.sr]
    events, cyb = split_cyber(events)
    name = (st0.get("piece") or {}).get("name", "live")
    return Capture(audio, c.sr, "live", name, events, st0, st1, notes={"cyber": cyb} if cyb else {})


def from_offline(piece: str, seconds: float, seed=None, solo=None, mutes=(), skip: float = 0.0,
                 depth: bool = False) -> Capture:
    """Render through the engine and capture it exactly like a live listen.
    skip: seconds of the piece to render first and leave out (to listen later in a piece)."""
    from ..ears.tap import engine_state
    from ..tools.offline import render
    r = render(piece, seconds + skip, seed=seed, solo=solo, mutes=mutes, capture_pre=False, preroll=0.1, depth=depth)
    # (piece may be a name or a ready PieceInstance, e.g. an evolved genome)
    sr = r.sr
    start = int(round((0.1 + skip) * sr))
    audio = r.audio[start:]
    events = [_event_dict(e, start, r.latency, sr) for e in r.events]
    events = [e for e in events if 0 <= e["t"] < len(audio) / sr]
    events, cyb = split_cyber(events)
    st = engine_state(r.engine, {"device": "offline render", "solo": list(solo or []), "skip": skip})
    label = r.engine.piece.name + (f"[{','.join(solo)}]" if solo else "")
    return Capture(audio.astype(np.float32), sr, "offline", label, events, st, st, notes={"cyber": cyb} if cyb else {})


def from_wav(path: str) -> Capture:
    from scipy.io import wavfile
    sr, x = wavfile.read(path)
    if x.dtype.kind == "i":
        x = x.astype(np.float32) / np.iinfo(x.dtype).max
    elif x.dtype.kind == "u":                   # 8-bit WAV: unsigned, centred on 128
        half = 2 ** (8 * x.dtype.itemsize - 1)
        x = (x.astype(np.float32) - half) / half
    x = np.asarray(x, np.float32)
    bad = int((~np.isfinite(x)).sum())
    if bad:                                     # one broken sample would turn every loudness number into nothing
        import sys
        print(f"ears: {bad} broken samples (not numbers) in {path}: heard as silence", file=sys.stderr)
        x = np.where(np.isfinite(x), x, np.float32(0))
    if x.ndim == 1:
        x = np.column_stack([x, x])
    from pathlib import Path
    return Capture(x[:, :2], int(sr), "wav", Path(path).stem)


def from_session(path) -> Capture:
    """Reload a saved session (audio.wav + capture.json)."""
    import json
    from pathlib import Path
    p = Path(path)
    cap = from_wav(str(p / "audio.wav"))
    meta = json.loads((p / "capture.json").read_text())
    cap.source, cap.label = meta["source"], meta["label"]
    cap.events = meta["events"]
    cap.state_start, cap.state_end = meta.get("state_start"), meta.get("state_end")
    if meta.get("cyber"):
        cap.notes["cyber"] = meta["cyber"]
    return cap
