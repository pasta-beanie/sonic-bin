"""Moments: the sound around each of Ben's reactions on the habitat page (goal loop, 6-7 Dec 2026).

Every vote, note, kick-out, mute and save is a moment worth hearing again: what was playing when
he reacted? The engine already keeps its last minute of output for Ears (tap.py's ring, in this
process), so a moment costs the audio thread almost nothing (the copy goes in small slices with rests): AFTER_S seconds after the reaction, a
timer thread copies BEFORE_S + AFTER_S seconds out of the ring and writes

  ears/moments/<time>_<kind>_<id>/audio.wav      16-bit stereo, the speakers' signal
  ears/moments/<time>_<kind>_<id>/moment.json    {"t", "reactions": [{kind, id, role, t, text...}],
                                                  "playing": part -> id, "world", "sr", "before_s", "after_s"}

Reactions on the same organism within AFTER_S of a moment's first join that moment (Ben's twelve
quick down-votes are one moment, not twelve). Only the newest KEEP moments are kept. Nothing here
analyses the sound: that happens later, outside sonic-bin (evo/notes.py, `python -m sonic_bin.evo.notes`),
so the audio thread never shares its process with Ears' work.
"""
from __future__ import annotations

import json
import logging
import shutil
import threading
import time
import wave
from pathlib import Path

import numpy as np

from .tap import EARS_DIR

log = logging.getLogger("sonic-bin")

DIR = EARS_DIR / "moments"
BEFORE_S = 20.0             # seconds kept before the reaction (what he was reacting to)
AFTER_S = 10.0              # and after it (the swap or mute it caused)
KEEP = 120                  # moments kept (about 5.8 MB each)
FILE = "moment.json"


CHUNK_S = 0.25              # the save copies and converts this much at a time,
PAUSE_S = 0.003             # then lets go for this long, so the audio thread never waits on it


def read_ring(ring, f0: int, f1: int, pcm16: bool = False, sr: int = 0) -> np.ndarray | None:
    """Frames f0..f1 of the engine's ring (tap.RingWriter), or None if they are not all there.
    With pcm16 (and sr), the copy is made as 16-bit PCM in CHUNK_S slices with a PAUSE_S rest
    between them: one big copy and conversion held the GIL long enough to make an audio block
    run at twice its budget (goal loop round 4)."""
    cap = ring.capacity
    if f1 > ring.written or f0 < max(0, ring.written - cap) or f1 <= f0:
        return None
    if not pcm16:
        a, b = f0 % cap, f1 % cap
        out = np.concatenate([ring.ring[a:], ring.ring[:b]]) if b <= a else ring.ring[a:b]
        return np.array(out, dtype=np.float32)
    step = max(256, int(CHUNK_S * (sr or 48000)))
    out = np.empty((f1 - f0,) + tuple(ring.ring.shape[1:]), dtype=np.int16)
    f = f0
    while f < f1:
        n = min(step, f1 - f, cap - f % cap)        # never across the ring's wrap
        x = ring.ring[f % cap: f % cap + n]
        np.clip(x, -1.0, 1.0, out=(y := np.empty(x.shape, np.float32)))
        y *= 32767.0
        out[f - f0: f - f0 + n] = y
        f += n
        time.sleep(PAUSE_S)
    if f0 < ring.written - cap:                        # overwritten while copying: not all there
        return None
    return out


def write_wav(path, sr: int, pcm: np.ndarray) -> None:
    """16-bit WAV with the standard library's writer: importing scipy's on the first save held the
    GIL for ~0.2 s and made one audio block run at twice its budget (goal loop round 4)."""
    pcm = np.ascontiguousarray(pcm, dtype="<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1 if pcm.ndim == 1 else pcm.shape[1])
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm.tobytes())


class Moments:
    def __init__(self, ring, sr: int, playing=lambda: {}, world=lambda: "", folder=DIR,
                 before_s: float = BEFORE_S, after_s: float = AFTER_S, keep: int = KEEP):
        self.ring, self.sr = ring, int(sr)
        self.playing, self.world = playing, world
        self.folder = Path(folder)
        self.before_s, self.after_s, self.keep = float(before_s), float(after_s), int(keep)
        self._lock = threading.Lock()
        self._open: list = []           # moments waiting for their after_s: [moment, timer]
        self.saved = 0

    def mark(self, kind: str, gid: str = "", role: str = "", **extra) -> None:
        """A reaction now (from any thread): its moment is written after_s from now."""
        r = {"kind": kind, "id": gid, "role": role, "t": round(time.time(), 3),
             **{k: v for k, v in extra.items() if v not in (None, "")}}
        frame = int(self.ring.written)
        with self._lock:
            for m, _ in self._open:
                if gid and m["reactions"][0]["id"] == gid and frame - m["frame"] <= self.after_s * self.sr:
                    m["reactions"].append(r)
                    return
            try:
                playing = dict(self.playing() or {})
            except Exception:
                playing = {}
            m = {"t": r["t"], "frame": frame, "reactions": [r], "playing": playing,
                 "world": self.world() or "", "sr": self.sr, "before_s": self.before_s, "after_s": self.after_s}
            timer = threading.Timer(self.after_s + 0.5, self._due, args=(m,))
            timer.daemon = True
            self._open.append([m, timer])
        timer.start()

    def _due(self, m) -> None:
        with self._lock:
            self._open = [o for o in self._open if o[0] is not m]
        self._save(m)

    def flush(self) -> None:
        """Sonic-bin stops: every open moment now, with what the ring has (less after the reaction)."""
        with self._lock:
            pending, self._open = self._open, []
        for m, timer in pending:
            timer.cancel()
            self._save(m)

    def _save(self, m) -> Path | None:
        sr = self.sr
        end = min(int(self.ring.written), m["frame"] + int(self.after_s * sr))
        start = max(m["frame"] - int(self.before_s * sr), int(self.ring.written) - self.ring.capacity + sr)
        pcm = read_ring(self.ring, start, end, pcm16=True, sr=sr)
        if pcm is None or len(pcm) < sr:
            log.warning("moments: nothing to keep for %s", m["reactions"][0])
            return None
        r0 = m["reactions"][0]
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(m["t"]))
        out = self.folder / f"{stamp}_{r0['kind']}_{r0['id'] or r0['role'] or 'all'}"
        k = 2
        while out.exists():
            out = out.with_name(f"{out.name.split('~')[0]}~{k}")
            k += 1
        try:
            out.mkdir(parents=True)
            write_wav(out / "audio.wav", sr, pcm)
            rec = {k: v for k, v in m.items() if k != "frame"}
            rec["reaction_at_s"] = round((m["frame"] - start) / sr, 2)     # where in the clip he reacted
            rec["seconds"] = round(len(pcm) / sr, 2)
            (out / FILE).write_text(json.dumps(rec, indent=1, ensure_ascii=False))
        except OSError:
            log.exception("moments: could not write %s", out)
            return None
        self.saved += 1
        self.prune()
        log.info("moments: kept %s (%d reaction%s)", out.name, len(m["reactions"]), "" if len(m["reactions"]) == 1 else "s")
        return out

    def prune(self) -> None:
        kept = all_moments(self.folder)
        for old in kept[:max(0, len(kept) - self.keep)]:
            shutil.rmtree(old, ignore_errors=True)


def all_moments(folder=DIR) -> list:
    """Every kept moment's folder, oldest first."""
    folder = Path(folder or DIR)
    return sorted(p for p in folder.glob("*") if (p / FILE).exists()) if folder.exists() else []


def load(path) -> dict:
    return json.loads((Path(path) / FILE).read_text())


def find(gid: str, t: float, folder=DIR, slack_s: float = 15.0) -> Path | None:
    """The moment holding a reaction on gid at time t (a note's or kick's "t"), if one was kept."""
    best, gap = None, slack_s
    for p in all_moments(folder):
        try:
            m = load(p)
        except (OSError, ValueError):
            continue
        for r in m.get("reactions", []):
            if r.get("id") == gid and abs(float(r.get("t", 0)) - t) <= gap:
                best, gap = p, abs(float(r["t"]) - t)
    return best


HEARD = "ears.json"


def heard(path) -> dict:
    """What Ears hears in the part of a moment before the reaction (what Ben was reacting to),
    worked out once and kept beside it (ears.json). Run by /notes, never inside sonic-bin."""
    path = Path(path)
    cached = path / HEARD
    if cached.exists():
        try:
            return json.loads(cached.read_text())
        except ValueError:
            pass
    from scipy.io import wavfile
    from .features import analyse
    m = load(path)
    sr, x = wavfile.read(path / "audio.wav")
    x = x.astype(np.float32) / 32767.0 if x.dtype.kind == "i" else x.astype(np.float32)
    upto = int(round(float(m.get("reaction_at_s", len(x) / sr)) * sr))
    x = x[:max(upto, sr)]
    s = analyse(x, sr, None)["summary"]
    parts = (s.get("pitch") or {}).get("partials") or []
    loud = sorted(parts, key=lambda p: -p["level_db"])[:3]
    bands = (s.get("spectrum") or {}).get("bands_share") or {}
    d = {
        "seconds": round(len(x) / sr, 1),
        "lufs": s["loudness"].get("lufs_integrated"),
        "brightness_hz": s["spectrum"].get("centroid_median_hz"),
        "low_share": round(float(bands.get("sub", 0)) + float(bands.get("low", 0)), 2) if bands else None,
        "sharpness_acum": s["psycho"].get("sharpness_median"),
        "harsh_share": s["psycho"].get("high_loudness_share"),      # share of loudness at 2-5 kHz
        "loudest_tones_hz": [round(p["hz"]) for p in loud],
        "onsets_per_s": s["rhythm"].get("per_second"),
        "width": s["stereo"].get("width"),
    }
    cached.write_text(json.dumps(d, indent=1))
    return d


def describe(d: dict) -> str:
    """One line of what a moment sounded like, in plain words."""
    out = []
    if d.get("lufs") is not None:
        out.append(f"{d['lufs']:.0f} LUFS")
    if d.get("brightness_hz"):
        out.append(f"brightness {d['brightness_hz']:.0f} Hz")
    if d.get("low_share") is not None:
        out.append(f"{100 * d['low_share']:.0f}% under 250 Hz")
    if d.get("sharpness_acum") is not None:
        out.append(f"sharpness {d['sharpness_acum']:.2f} acum")
    if d.get("harsh_share") is not None:
        out.append(f"{100 * d['harsh_share']:.0f}% of loudness at 2-5 kHz")
    if d.get("loudest_tones_hz"):
        out.append("loudest tones " + "/".join(str(h) for h in d["loudest_tones_hz"]) + " Hz")
    if d.get("onsets_per_s") is not None:
        out.append(f"{d['onsets_per_s']:.2f} onsets/s")
    return ", ".join(out)
