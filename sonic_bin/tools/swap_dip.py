"""How much the mix drops when an organism is swapped (6 Dec 2026, the smooth-swaps loop).

Ears' saved sessions are stitched into one loudness line (short-term LUFS, 3 s) on the engine's clock, and
each swap is measured: the median loudness in the BEFORE_S seconds before it, against the lowest point in the
AFTER_S seconds after it (the 8 s crossfade and what follows). The dip is that drop in LU: 0 = no drop.
The morning of 6 Dec: a quiet drone (level 0.08) took the mix from about -21 to -27 LUFS.

    python -m sonic_bin.tools.swap_dip SESSION [SESSION ...]     # saved Ears session folders, in order

The goal loop's target: every swap under TARGET_LU.
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

BEFORE_S = 20.0             # the level a swap is measured against: the median over this long before it
AFTER_S = 30.0              # the dip is the lowest point this long after it
SETTLE_S = 10.0             # "settled": the median over the last this-many seconds of AFTER_S
MIN_S = 5.0                 # a side with less audio than this (the gaps between chunks) is not measured
TARGET_LU = 2.0


def load(folder) -> tuple[list, list]:
    """One Ears session: its loudness points (seconds on the engine's clock, LUFS-S) and its swaps."""
    folder = Path(folder)
    cap = json.loads((folder / "capture.json").read_text())
    series = json.loads((folder / "features.json").read_text())["series"]
    sr = float(cap.get("sr", 48000))
    events = cap.get("events") or []
    timed = [e for e in events if "sample" in e and "t" in e]
    if not timed:
        return [], []
    start = (timed[0]["sample"] - timed[0]["t"] * sr) / sr          # where the chunk begins on the engine's clock
    points = [(start + t, l) for t, l in zip(series["t"], series["lufs_s"]) if l is not None and l > -70]
    swaps = [(e["sample"] / sr, e["role"], e.get("old", "?"), e.get("new", "?"), folder.name)
             for e in events if e.get("kind") == "swap" and "sample" in e]
    return points, swaps


def stitch(folders) -> tuple[list, list]:
    points, swaps = [], []
    for f in folders:
        p, s = load(f)
        points += p
        swaps += s
    points.sort()
    swaps.sort()
    return points, swaps


def _span(pts: list) -> float:
    if len(pts) < 2:
        return 0.0
    step = min(b[0] - a[0] for a, b in zip(pts, pts[1:]) if b[0] > a[0]) if len(pts) > 1 else 0.1
    return len(pts) * step


def dips(points: list, swaps: list) -> list[dict]:
    """Each swap's dip; a swap without MIN_S of audio on either side is left out."""
    out = []
    for at, role, old, new, folder in swaps:
        before = [p for p in points if at - BEFORE_S <= p[0] < at]
        after = [p for p in points if at <= p[0] < at + AFTER_S]
        if _span(before) < MIN_S or _span(after) < MIN_S:
            continue
        level = statistics.median(l for _, l in before)
        low_t, low = min(after, key=lambda p: p[1])
        tail = [l for t, l in after if t >= at + AFTER_S - SETTLE_S]
        out.append({"at": at, "role": role, "old": old, "new": new, "folder": folder,
                    "before": level, "low": low, "low_after_s": low_t - at, "dip": max(0.0, level - low),
                    "settled": statistics.median(tail) if tail else None})
    return out


def report(rows: list[dict]) -> str:
    if not rows:
        return "no swap with enough audio on both sides"
    lines = ["| swap | before (LUFS) | lowest after | dip (LU) | settled |", "|---|---|---|---|---|"]
    for r in rows:
        settled = f"{r['settled']:.1f}" if r["settled"] is not None else "-"
        lines.append(f"| {r['role']} {r['old']}->{r['new']} ({r['folder']}) | {r['before']:.1f} | "
                     f"{r['low']:.1f} at +{r['low_after_s']:.0f} s | {r['dip']:.1f} | {settled} |")
    worst = max(r["dip"] for r in rows)
    over = sum(r["dip"] > TARGET_LU for r in rows)
    lines.append(f"\n{len(rows)} swaps: worst dip {worst:.1f} LU, median {statistics.median(r['dip'] for r in rows):.1f} LU, "
                 f"{over} over the {TARGET_LU:.0f} LU target")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sonic_bin.tools.swap_dip")
    ap.add_argument("sessions", nargs="+", metavar="SESSION", help="saved Ears session folders, in order")
    a = ap.parse_args(argv)
    from ..ears.session import resolve
    print(report(dips(*stitch([resolve(s) for s in a.sessions]))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
