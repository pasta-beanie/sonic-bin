"""Offline rendering through the exact same Engine.render() used live.
For testing and verification only.

    python -m sonic_bin.tools.offline test_pattern 30      -> renders/test_pattern.wav
"""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field

import numpy as np

from ..config import load
from ..engine.audio import Engine
from ..engine.piece import PieceInstance


@dataclass
class Render:
    audio: np.ndarray                  # (N, 2) float32, exactly what the sound card would get
    pre: np.ndarray | None             # (N, 2) float64 pre-bus mix (exact zeros where silent)
    events: list
    block_times: np.ndarray            # seconds per render() call
    block: int
    sr: int
    latency: int                       # bus latency in samples
    engine: Engine = field(repr=False)


def render(piece="test_pattern", seconds=30.0, seed=None, block=512, sr=None, solo=None, mutes=(),
           preroll=0.1, capture_pre=True, cfg=None, commands=None, depth: bool = False) -> Render:
    """commands: optional list of (seconds, cmd_tuple) to push during the render.
    depth: also play bed, pulse and texture around the piece, as the live session does (phase 8)."""
    cfg = cfg or load()
    sr = sr or cfg["audio"]["samplerate"]
    eng = Engine(sr=sr, max_block=max(block, 4096), safety=cfg["safety"], event_log_max=None)
    if depth:
        from ..engine.depth import Depth
        eng.set_depth(Depth(sr, eng.max_block, cfg.get("depth", {}), seed=seed or 0, events=eng.events))
    if capture_pre:
        eng.pre_tap = []
    inst = piece if isinstance(piece, PieceInstance) else PieceInstance(piece, seed, sr, cfg["safety"])
    if solo:
        eng.commands.push("solo", set(solo))
    for m in mutes:
        eng.commands.push("mute", m, True)
    total = int(round((seconds + preroll) * sr))
    play_at = int(round(preroll * sr))
    timeline = sorted([(play_at, ("play", inst))] +
                      [(int(round(t * sr)), c) for t, c in (commands or [])], key=lambda x: x[0])
    out = np.zeros((total, 2), np.float32)
    times = []
    control = []
    i = 0
    ti = 0
    while i < total:
        n = min(block, total - i)
        # commands land on the block boundary at or after their time (as live)
        while ti < len(timeline) and timeline[ti][0] <= i:
            eng.commands.push(*timeline[ti][1])
            ti += 1
        # keep blocks aligned to command times so offline timing is exact
        if ti < len(timeline) and timeline[ti][0] < i + n:
            n = timeline[ti][0] - i
        t0 = time.perf_counter()
        c0 = eng.inline_control_s
        buf = eng.render(n)
        took = time.perf_counter() - t0
        ctl = eng.inline_control_s - c0
        times.append(took - ctl)            # the audio callback's own work (live, control runs in its own process)
        control.append(ctl)
        out[i:i + n] = buf
        i += n
    pre = np.concatenate(eng.pre_tap) if capture_pre else None
    eng.pre_tap = None
    r = Render(out, pre, list(eng.events.drain()), np.array(times), block, sr, eng.latency, eng)
    r.control_s = float(np.sum(control))
    return r


def write_wav(path, r: Render):
    from scipy.io import wavfile
    wavfile.write(str(path), r.sr, r.audio)


def main(argv=None):
    from ..config import ROOT
    argv = argv if argv is not None else sys.argv[1:]
    piece = argv[0] if argv else "test_pattern"
    secs = float(argv[1]) if len(argv) > 1 else 30.0
    r = render(piece, secs, capture_pre=False)
    path = ROOT / "renders" / f"{piece}.wav"
    path.parent.mkdir(exist_ok=True)
    write_wav(path, r)
    print(f"wrote {path} ({secs:.0f} s)")


if __name__ == "__main__":
    main()
