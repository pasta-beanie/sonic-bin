"""What Ben's reactions so far can and can't tell us (7 Dec day session, read-only).

Reads the local copy of the ambient population (evo/styles/ambient: lineage.json's votes and Ears
pre-listens, habitat-notes.jsonl, genomes/) and ears/moments/. Writes nothing to evo/; prints a
report (or --out a markdown file). Notes' text is summarised by tone only unless --quote.

    python -m sonic_bin.tools.reaction_history [--out renders/day-2026-12-07/reaction_history.md]

Rules it follows: a save's votes to four organisms count as one event (a mixture, not four views);
votes by Claude are kept apart from Ben's; a mute or kick is "ambiguous" (someone may have walked
in); sessions are runs of Ben's reactions less than 30 minutes apart.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
POP = ROOT / "evo" / "styles" / "ambient"
GAP_S = 30 * 60


def kind_of(why: str) -> tuple[str, str | None]:
    """(kind, role): a page vote, a clip-page vote, a save, a kick; the role when the page said it."""
    m = re.search(r"\((drone|pad|texture|accents)", why)
    role = m.group(1) if m else None
    if why.startswith("saved in a combination"):
        return "save", role
    if why.startswith("kicked out"):
        return "kick", role
    if "clip page" in why:
        return "clip", role
    if "habitat page" in why:
        return "page", role
    return "other", role


def load():
    L = json.loads((POP / "lineage.json").read_text())
    votes, pre = [], {}
    for gid, x in L.items():
        for f in x.get("fitness", []):
            if f.get("kind") == "vote":
                k, role = kind_of(f.get("why", ""))
                votes.append({"id": gid, "t": f["t"], "value": f["value"], "by": f.get("by"), "kind": k, "role": role,
                              "why": f.get("why", "")})
            elif f.get("kind") == "prelisten":
                pre[gid] = f
    notes = []
    p = POP / "habitat-notes.jsonl"
    if p.exists():
        notes = [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    moments = sorted((ROOT / "ears" / "moments").glob("*/moment.json")) if (ROOT / "ears" / "moments").exists() else []
    return L, votes, pre, notes, moments


def sessions(ts: list) -> list:
    ts = sorted(ts)
    out, cur = [], []
    for t in ts:
        if cur and t - cur[-1] > GAP_S:
            out.append(cur)
            cur = []
        cur.append(t)
    if cur:
        out.append(cur)
    return out


def diversity(L: dict) -> list:
    """Spread of the genomes born each day (mean distance to that day's centre in genome.descriptor
    space): from births, not from reaction clips (which see only what was playing)."""
    from sonic_bin.evo.genome import GenomeError, descriptor, load as gload, validate
    by_day = defaultdict(list)
    for p in sorted((POP / "genomes").glob("*.toml")):
        gid = p.stem
        born = (L.get(gid) or {}).get("born")
        if not born:
            continue
        try:
            g = validate(gload(p))[0]
        except (GenomeError, ValueError, OSError):
            continue
        by_day[datetime.fromtimestamp(born).strftime("%d %b")].append((born, descriptor(g), (L[gid].get("generation") or 0)))
    rows = []
    for day, items in sorted(by_day.items(), key=lambda kv: min(i[0] for i in kv[1])):
        D = np.array([i[1] for i in items])
        spread = float(np.linalg.norm(D - D.mean(axis=0), axis=1).mean()) if len(D) > 1 else float("nan")
        rows.append((day, len(items), round(spread, 3), int(np.median([i[2] for i in items]))))
    return rows


def report(quote: bool = False) -> str:
    L, votes, pre, notes, moments = load()
    ben = [v for v in votes if v["by"] in (None, "user")]     # the oldest votes carry no 'by': they are Ben's
    claude = [v for v in votes if v["by"] == "claude"]
    # one event per save (its votes share a time to within a second)
    events, seen_saves = [], set()
    for v in sorted(ben, key=lambda v: v["t"]):
        if v["kind"] == "save":
            key = round(v["t"])
            if key in seen_saves:
                continue
            seen_saves.add(key)
        events.append(v)
    ses = sessions([e["t"] for e in events] + [n["t"] for n in notes])
    kinds = Counter(e["kind"] for e in events)
    out = ["# Ben's reactions: what they can and can't tell us yet", "",
           f"Read {datetime.now():%d %b %Y %H:%M} from the Mac's local copy of the ambient population (read only).", "",
           "## What there is", "",
           f"- Ben's votes recorded: {len(ben)}; as events (a save's four votes counted once): {len(events)}. "
           f"By kind: {dict(kinds)}.",
           f"- Claude's votes (kept apart, not Ben's taste): {len(claude)}.",
           f"- Notes and kick-outs in habitat-notes.jsonl: {len(notes)} "
           f"({Counter(n.get('tone', n.get('kind')) for n in notes)}).",
           f"- Sessions (reactions under 30 min apart): {len(ses)}; reactions per session: {[len(s) for s in ses]}; "
           f"dates: {sorted({datetime.fromtimestamp(s[0]).strftime('%d %b %H:%M') for s in ses})}.",
           f"- Saved moments (30 s of audio around a reaction, since the 6-7 Dec goal loop): {len(moments)}.",
           f"- Organisms with an Ears pre-listen score: {len(pre)}.", ""]
    # by role and sign
    sign = Counter((e["role"] or "?", "+" if e["value"] > 0 else "-") for e in events if e["kind"] in ("page", "clip"))
    out += ["## Ben's page and clip votes by part", "", "| part | + | - |", "|---|---|---|"]
    for r in ("drone", "pad", "texture", "accents", "?"):
        out.append(f"| {r} | {sign.get((r, '+'), 0)} | {sign.get((r, '-'), 0)} |")
    out += ["", "Every pad vote was cast while the ambient world muted the pad organism (at -60 dB since 5 Dec; found on "
            "the night of 6-7 Dec): they judged the world's wash, not the pad.", ""]
    # Q4: liked despite Ears, and the reverse
    rows = []
    net = defaultdict(float)
    for e in events:
        if e["kind"] in ("page", "clip", "save"):
            net[e["id"]] += e["value"]
    for gid, n in net.items():
        if gid in pre and n != 0:
            rows.append((gid, n, pre[gid]["value"]))
    if rows:
        fit = np.array([r[2] for r in rows])
        lo, hi = np.percentile(fit, 25), np.percentile(fit, 75)
        liked_low = sorted([r for r in rows if r[1] > 0 and r[2] <= lo], key=lambda r: r[2])
        disliked_high = sorted([r for r in rows if r[1] < 0 and r[2] >= hi], key=lambda r: -r[2])
        pos = [r[2] for r in rows if r[1] > 0]
        neg = [r[2] for r in rows if r[1] < 0]
        out += ["## Q4: liked despite a poor Ears score, and the reverse", "",
                f"{len(rows)} organisms have both Ben's net vote and a pre-listen score. Median Ears score of the ones he "
                f"liked: {np.median(pos) if pos else float('nan'):.3f} (n={len(pos)}); disliked: "
                f"{np.median(neg) if neg else float('nan'):.3f} (n={len(neg)}). Ears' quartiles here: {lo:.3f} / {hi:.3f}.", ""]
        if len(pos) >= 3 and len(neg) >= 3:
            from scipy.stats import mannwhitneyu
            u = mannwhitneyu(pos, neg)
            out += [f"Do liked ones score higher? Mann-Whitney p = {u.pvalue:.2f} (a simple check, not corrected, "
                    "and the votes are not independent: many come from one evening).", ""]
        out += ["Liked although Ears scored them in its bottom quarter:", ""]
        out += [f"- {g}: net {n:+.0f}, Ears {f:.3f}: {(L[g].get('describe') or '')[:110]}" for g, n, f in liked_low[:6]] or ["- none"]
        out += ["", "Disliked although Ears scored them in its top quarter:", ""]
        out += [f"- {g}: net {n:+.0f}, Ears {f:.3f}: {(L[g].get('describe') or '')[:110]}" for g, n, f in disliked_high[:6]] or ["- none"]
        out += [""]
    # Q5 diversity
    out += ["## Q5: is variety shrinking across generations?", "",
            "From births (every genome born, by day), not from reaction clips. Spread = mean distance from that day's "
            "centre in the 12-number gene descriptor (each about 0-1).", "", "| day | born | spread | median generation |",
            "|---|---|---|---|"]
    out += [f"| {d} | {n} | {s} | {g} |" for d, n, s, g in diversity(L)]
    out += ["", "The Pi's own population snapshots for ambient are not on the Mac (evo/snapshots holds chip-era ones, 2-4 Dec): "
            "a per-generation answer needs the Pi's living lists over time.", ""]
    # Q1-3
    out += ["## Q1-3: what changes before a reaction, combinations across sessions, states vs transitions", "",
            f"Not answerable yet. These need the audio before each reaction; only {len(moments)} moment(s) have been kept "
            "(capture began on the night of 6-7 Dec). Saves in the ambient world: "
            f"{kinds.get('save', 0)} events, too few to find combinations preferred across sessions. "
            "What would help: about 30 moments over at least 3 sessions, with the pre-reaction window split into its first "
            "15 s and its last 5 s (already how moments are stored: 20 s before, 10 s after). The 10 s after must stay out "
            "of any predictor, since a kick or mute changes the sound.", ""]
    out += ["## Notes (tone only)" if not quote else "## Notes", ""]
    for n in notes:
        when = datetime.fromtimestamp(n["t"]).strftime("%d %b %H:%M")
        body = n.get("text", "") if quote else n.get("tone", "")
        out.append(f"- {when} {n.get('kind')} on {n.get('role')} {n.get('id')}: {body}")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--quote", action="store_true", help="include notes' text (keep such a file local)")
    a = ap.parse_args()
    r = report(a.quote)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(r)
    print(r)


if __name__ == "__main__":
    main()
