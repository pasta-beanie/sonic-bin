"""Render the six motif test clips (pieces/motif_test.py), let Ears listen to each with its
usual metrics plus the motif report, and score the report against what each clip played.

    python -m sonic_bin.tools.motif_test            all six clips
    python -m sonic_bin.tools.motif_test B D        some of them

Each clip becomes an Ears session (ears/sessions/<time>_motif_<clip>/) with motifs.md (with the
per-layer stems: stem margin) and motifs_mixonly.md (the mix alone: mix salience). The clips
are matched to one loudness. Offline only: nothing here touches the Pi, the live loop or the
sound engine.
"""
from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager

import numpy as np

LUFS = -16.2
SECONDS = 16.5
PRE = 0.1


@contextmanager
def capture_stems(names_out: list, blocks_out: list):
    """While active, every render keeps each layer's own sound, before the master (the same
    buffer the layer meter reads), as (engine sample, block): the piece starts after the
    preroll, so blocks must be placed by where they start, not just joined."""
    from ..engine.audio import Engine
    orig = Engine._render_voices

    def rv(self, mix_all, bstart, n):
        orig(self, mix_all, bstart, n)
        nl = len(self.piece.layers) if self.piece is not None else 0
        if nl:
            blocks_out.append((bstart, self.layer_buf[:nl, :n].astype(np.float32).copy()))
            if not names_out:
                names_out.extend(L.name for L in self.piece.layers)
    Engine._render_voices = rv
    try:
        yield
    finally:
        Engine._render_voices = orig


def render_clip(clip: str):
    """(capture, stems {layer: (N, 2)}) for one clip, the mix at LUFS."""
    from ..config import load
    from ..ears.capture import Capture, _event_dict, split_cyber
    from ..ears.features import loudness
    from ..engine.piece import PieceInstance
    from .offline import render
    os.environ["SONICBIN_MOTIF_CLIP"] = clip
    cfg = load()
    sr = cfg["audio"]["samplerate"]
    inst = PieceInstance("motif_test", None, sr, cfg["safety"])
    names, blocks = [], []
    with capture_stems(names, blocks):
        r = render(inst, SECONDS, capture_pre=False, preroll=PRE, cfg=cfg)
    start = int(PRE * sr)
    audio = r.audio[start:].astype(np.float64)
    end = max(b0 + blk.shape[1] for b0, blk in blocks)
    pre = np.zeros((len(names), end, 2), np.float32)     # engine clock; the WAV's sample i is engine sample start - latency + i
    for b0, blk in blocks:
        pre[:, b0:b0 + blk.shape[1]] = blk
    s0 = start - r.latency
    stems = {n: pre[i, s0:s0 + len(audio)].astype(np.float64) for i, n in enumerate(names)}
    g = 10 ** ((LUFS - loudness(audio, sr, sr // 10)["integrated"]) / 20)
    audio *= g
    events = [_event_dict(e, start, r.latency, sr) for e in r.events]
    events = [e for e in events if 0 <= e["t"] < len(audio) / sr]
    events, _ = split_cyber(events)
    cap = Capture(audio.astype(np.float32), sr, "offline", f"motif_test {clip}", events)
    return cap, stems


def score(clip: str, C: dict, expect: dict) -> list[tuple[str, bool, str]]:
    """(check, passed, detail) for one clip's claims against what it played."""
    out = [("changed endings at the right bars", C["changed"] == expect["changed"],
            f"report {C['changed'] or 'none'}, played {expect['changed'] or 'none'}"),
           ("varied returns at the right bars", C["varied"] == expect["varied"],
            f"report {C['varied'] or 'none'}, played {expect['varied'] or 'none'}"),
           ("brighter with the notes unchanged (timbre, not development)", C["timbre_only"] == expect["timbre_only"],
            f"report {C['timbre_only']} (mix brighter: {C['brighter']})")]
    tc = C["sound_change"].get("texture")
    out.append(("texture change at the right bar", tc == expect["texture_change"],
                f"report {tc or 'none'}, played {expect['texture_change'] or 'none'}"))
    if expect["changed"]:
        heard = [v == "supported" for v in C["changed_audio"]]
        ok = all(heard) if expect["audible"] else not any(heard)
        out.append(("audio verdict on the changed notes", ok, ", ".join(C["changed_audio"]) or "none"))
    return out


def main(argv=None):
    from ..ears import motifs, session
    from ..pieces import motif_test as piece
    clips = [c.upper() for c in (argv if argv is not None else sys.argv[1:])] or list("ABCDEF")
    total, passed = 0, 0
    for clip in clips:
        cap, stems = render_clip(clip)
        out = session.save(cap, f"motif_{clip}")
        E = motifs.analyse(cap.events, cap.audio, cap.sr, stems)
        (out / "motifs.md").write_text(motifs.report(E, f"clip {clip} (with stems)"))
        Em = motifs.analyse(cap.events, cap.audio, cap.sr, None)
        (out / "motifs_mixonly.md").write_text(motifs.report(Em, f"clip {clip} (mix only)"))
        C, Cm = motifs.claims(E), motifs.claims(Em)
        (out / "motifs.json").write_text(json.dumps({"with_stems": C, "mix_only": Cm}, indent=1))
        print(f"\nclip {clip}  -> {out}")
        for name, cl in (("with stems", C), ("mix only", Cm)):
            for check, ok, detail in score(clip, cl, piece.CLIP_EXPECT[clip]):
                total += 1
                passed += ok
                print(f"  [{'PASS' if ok else 'FAIL'}] {name:10s} {check}: {detail}")
    print(f"\n{passed}/{total} checks passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
