"""Claude votes alone during a live set (6 Dec 2026): Ears listens in 45 s chunks; when an organism comes in,
the two chunks before it are set against the two after its fade-in, and the newcomer gets a vote only at
the clear ends. Never from genes: only what Ears measured on the sound (the morning session: 8 of 10 calls
agreed with Ben, and both misses were guesses from genes).

    python -m sonic_bin.tools.live_judge                  # beside a running set, until it stops
    python -m sonic_bin.tools.live_judge --dry            # the same, but only say what it would vote
    python -m sonic_bin.tools.live_judge --replay A B ... # judge saved Ears sessions (always dry)

Votes go to the Pi like the page's (signed by: claude, half weight) and each is written to
docs/overnight/claude-live-votes.md, so Ben can overrule it.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from ..evo.view import home

ROOT = Path(__file__).resolve().parents[2]
POP = home()                                   # config.toml [nursery] root
LOG = ROOT / "docs" / "overnight" / "claude-live-votes.md"
CHUNK_S = 45.0
SIDE = 2                         # chunks before and after a swap

# The lines, revised with Ben on 6 Dec: 0.50-0.53 acum still sounded calm to him.
LIKE_ACUM, LIKE_HIGH, LIKE_TOP = 0.50, 1.5, 1000.0      # sharpness, % of loudness at 2-5 kHz, highest loud tone (Hz)
BAD_ACUM, BAD_HIGH, BAD_TOP = 0.70, 5.0, 2300.0


def measure(folder) -> dict:
    """One chunk: its sharpness, share at 2-5 kHz, highest loud steady tone, verdict, and the swaps in it."""
    folder = Path(folder)
    s = json.loads((folder / "features.json").read_text())["summary"]
    acum = float(s["psycho"]["sharpness_median"])
    high = 100.0 * float(s["psycho"]["high_loudness_share"])
    parts = s.get("pitch", {}).get("partials") or []
    loudest = max((p["level_db"] for p in parts), default=None)
    top = max((p["hz"] for p in parts if p["level_db"] >= loudest - 6), default=0.0) if parts else 0.0
    if acum <= LIKE_ACUM and high <= LIKE_HIGH and top < LIKE_TOP:
        verdict = "like"
    elif acum >= BAD_ACUM or high >= BAD_HIGH or top >= BAD_TOP:
        verdict = "dislike"
    else:
        verdict = "neutral"
    events = json.loads((folder / "capture.json").read_text())["events"]
    swaps = [(e["role"], e["old"], e["new"]) for e in events if e.get("kind") == "swap"]
    return {"folder": folder.name, "acum": acum, "high": high, "top": top, "verdict": verdict, "swaps": swaps}


def calls(chunks: list[dict]) -> list[dict]:
    """The votes these chunks support: each swap with SIDE chunks before it and SIDE after the one it happens in."""
    out = []
    for i, c in enumerate(chunks):
        before, after = chunks[max(0, i - SIDE):i], chunks[i + 1:i + 1 + SIDE]
        if len(before) < SIDE or len(after) < SIDE:
            continue
        for role, old, new in c["swaps"]:
            if role == "pad":
                continue                                  # the pad is silent in the ambient world
            a_acum = sum(x["acum"] for x in after) / SIDE
            b_acum = sum(x["acum"] for x in before) / SIDE
            if all(x["verdict"] == "like" for x in after) and a_acum <= b_acum + 0.03:
                value = 1
            elif any(x["verdict"] == "dislike" for x in after) and not any(x["verdict"] == "dislike" for x in before):
                value = -1
            else:
                continue
            why = (f"{role} {old}->{new}: mix {b_acum:.2f} -> {a_acum:.2f} acum, after "
                   + ", ".join(f"{x['verdict']} ({x['high']:.0f}% at 2-5k, top {x['top']:.0f} Hz)" for x in after))
            out.append({"id": new, "role": role, "value": value, "why": why,
                        "folders": [x["folder"] for x in before + [c] + after]})
    return out


def cast(call: dict) -> str:
    from ..evo.mailbox import OutboxBox
    mid = OutboxBox(POP).vote(call["id"], call["value"], "claude", "live judge: " + call["why"])
    new = not LOG.exists()
    with open(LOG, "a") as f:
        if new:
            f.write("# Claude's live votes (sonic_bin/tools/live_judge.py)\n\n"
                    "| time | organism | vote | why | Ears sessions |\n|---|---|---|---|---|\n")
        f.write(f"| {time.strftime('%Y-%m-%d %H:%M')} | {call['id']} | {call['value']:+d} | {call['why']} | "
                f"{call['folders'][0]} .. {call['folders'][-1]} |\n")
    return mid


def live(dry: bool) -> None:
    from ..ears import capture, session
    chunks, done = [], set()
    n = 0
    while True:
        try:
            cap = capture.from_live(CHUNK_S, progress=False)
        except (RuntimeError, OSError) as ex:              # the set has stopped (or never started)
            print(f"live judge: stopped ({ex})")
            break
        n += 1
        chunks.append(measure(session.save(cap, f"judge_{n:02d}", images=False)))
        c = chunks[-1]
        print(f"{c['folder']}: {c['verdict']} ({c['acum']:.2f} acum, {c['high']:.1f}% at 2-5k, top {c['top']:.0f} Hz)"
              + "".join(f" | swap {r} {o}->{w}" for r, o, w in c["swaps"]), flush=True)
        for call in calls(chunks):
            key = (call["id"], call["folders"][SIDE])
            if key in done:
                continue
            done.add(key)
            print(f"  {'would vote' if dry else 'vote'} {call['value']:+d} {call['id']}: {call['why']}", flush=True)
            if not dry:
                cast(call)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sonic_bin.tools.live_judge")
    ap.add_argument("--dry", action="store_true", help="say what it would vote, vote nothing")
    ap.add_argument("--replay", nargs="+", metavar="SESSION", help="judge saved Ears session folders, in order (dry)")
    a = ap.parse_args(argv)
    if a.replay:
        from ..ears.session import resolve
        for call in calls([measure(resolve(r)) for r in a.replay]):
            print(f"would vote {call['value']:+d} {call['id']}: {call['why']}")
        return 0
    live(a.dry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
