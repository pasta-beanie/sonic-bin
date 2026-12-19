"""Votes as weather, the dry run (evo/nutrients.py): what the nutrient field would do with the votes
the population already holds, in plain words. It reads the Mac's copy of the population and writes
one report; nothing in the population, on the Pi or on the radio is touched.

    python -m sonic_bin.tools.nutrients_dry [--days-ahead 4] [--busy 40]

The week: every real vote so far, day by day, then --days-ahead days with no votes at all (what
fades), and the same days again with a busy radio (--busy made-up visitor votes a day, 70 % likes,
on organisms drawn at random from the living, seed 1) to show what the visitors' weight and cap do.
Writes renders/nutrients/dry-run.md and dry-run.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "renders" / "nutrients"
DAY = 86400.0


def roots_of(history: dict) -> dict:
    """organism -> its founder lines (stored `roots`, else walked)."""
    memo: dict = {}

    def walk(g):
        if g in memo:
            return memo[g]
        memo[g] = {g}                               # (a loop in a damaged record ends here)
        L = history.get(g, {})
        if "roots" in L:
            memo[g] = set(L["roots"])
        else:
            ps = [p for p in L.get("parents", []) if p in history]
            memo[g] = set().union(*(walk(p) for p in ps)) if ps else {g}
        return memo[g]
    sys.setrecursionlimit(20000)
    return {g: walk(g) for g in history}


def line_name(rs) -> str:
    """A living organism's family in a few words. The first founders (abyss, nebula ... : everything
    that is not a dream) have long been crossed into one family; a dream founder's line is its own."""
    dreams = sorted(r for r in rs if r.startswith("dream"))
    old = any(not r.startswith("dream") for r in rs)
    if old:
        return "the first founders' family" + (" x " + " x ".join(dreams) if dreams else "")
    return " x ".join(dreams)


def by_line(F: dict, living, roots: dict) -> dict:
    """family -> the mean food of its living members."""
    out: dict = {}
    for g in living:
        out.setdefault(line_name(roots.get(g, {g})), []).append(F.get(g, {}).get("total", 0.0))
    return {k: sum(v) / len(v) for k, v in out.items()}


def day(t: float) -> str:
    return time.strftime("%a %-d %b", time.localtime(t))


def report(days_ahead: int = 4, busy: int = 40, root: Path | None = None, now: float | None = None,
           over: dict | None = None) -> dict:
    """over: rule numbers to try in place of config.toml's (e.g. {"weights": {"claude": 0.0}})."""
    from sonic_bin.config import load, population_root
    from sonic_bin.evo import nutrients as N
    from sonic_bin.evo.population import Population, history as read_history
    cfg = load()
    root = Path(root) if root else population_root(cfg)
    block = dict(cfg.get("nutrients") or {})
    for k, v in (over or {}).items():
        block[k] = {**block.get(k, {}), **v} if isinstance(v, dict) else v
    rules = N.Rules.from_config(block)
    H = read_history(root)
    pop = Population(root)
    living = list(pop.state["living"])
    now = float(now or time.time())
    V = N.votes(H)
    fam = N.family(H)
    roots = roots_of(H)
    members = {}
    for g in living:
        members.setdefault(line_name(roots.get(g, {g})), []).append(g)
    F_now = N.field_at(H, now, rules, fam=fam)

    # --- the real days so far, then silence
    t0 = min((v[0] for v in V), default=now)
    start = time.mktime(time.localtime(t0)[:3] + (23, 59, 59, 0, 0, -1))
    marks = []
    t = start
    while t < now:
        marks.append(t)
        t += DAY
    marks.append(now)
    marks += [now + DAY * (i + 1) for i in range(days_ahead)]
    timeline = []
    for m in marks:
        F = N.field_at(H, m, rules, fam=fam)
        n = [v for v in V if m - DAY < v[0] <= m]
        timeline.append({"t": m, "day": day(m), "ahead": m > now, "votes": {s: sum(1 for v in n if v[2] == s) for s in N.SOURCES},
                         "lines": by_line(F, living, roots),
                         "dormant": N.dormancy(F, living, (), rules)[0]})

    # --- the same days ahead with a busy radio (made-up visitors)
    rng = np.random.default_rng(1)
    made = []
    for i in range(days_ahead):
        for _ in range(busy):
            made.append((now + DAY * (i + float(rng.random())), living[int(rng.integers(len(living)))], "visitor",
                         1.0 if rng.random() < 0.7 else -1.0))
    end = now + DAY * days_ahead
    F_quiet = N.field_at(H, end, rules, fam=fam)
    F_busy = N.field_at(H, end, rules, extra_votes=made, fam=fam)
    uncapped = N.Rules(**{**rules.__dict__, "visitor_cap": 1e9})
    F_nocap = N.field_at(H, end, uncapped, extra_votes=made, fam=fam)
    asleep_quiet = N.dormancy(F_quiet, living, (), rules)[0]
    woken = N.dormancy(F_busy, (), asleep_quiet, rules)[1]

    # --- what would change today: each living organism's chance to breed or reach the radio
    def sel(g):
        try:
            return float(pop.selection(g))
        except Exception:
            return float(pop.fitness(g))
    base = {g: max(1e-6, sel(g)) for g in living}
    fed = {g: base[g] * N.chance(F_now.get(g, {}).get("total", 0.0), rules) for g in living}
    sb, sf = sum(base.values()), sum(fed.values())
    rows = []
    for g in living:
        f = F_now.get(g, {"ration": 0, "user": 0, "visitor": 0, "claude": 0, "total": 0})
        mine = [v for v in V if v[1] == g]
        rows.append({"id": g, "line": line_name(roots.get(g, {g})), "gen": H.get(g, {}).get("generation"),
                     "food": {k: round(float(f[k]), 2) for k in ("ration", "user", "visitor", "claude", "total")},
                     "chance": N.chance(f["total"], rules),
                     "share_before": round(100 * base[g] / sb, 1), "share_after": round(100 * fed[g] / sf, 1),
                     "votes": {s: [sum(1 for v in mine if v[2] == s and v[3] > 0), sum(1 for v in mine if v[2] == s and v[3] < 0)]
                               for s in N.SOURCES},
                     "food_from_family": round(float(f["user"] + f["visitor"] + f["claude"]
                                                     - sum(rules.weights.get(v[2], 0) * v[3] * 0.5 ** ((now - v[0]) / (rules.half_life_d * DAY))
                                                           for v in mine)), 2)})
    rows.sort(key=lambda r: -r["food"]["total"])
    lines_now = by_line(F_now, living, roots)
    lines_end = by_line(F_quiet, living, roots)
    lines_busy = by_line(F_busy, living, roots)
    info = {"when": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)), "population": str(root), "rules": {**rules.__dict__},
            "organisms": len(H), "living": len(living), "votes": {s: sum(1 for v in V if v[2] == s) for s in N.SOURCES},
            "vote_days": [day(V[0][0]), day(V[-1][0])] if V else [], "timeline": timeline, "rows": rows,
            "lines": {r: {"members": members[r], "now": round(lines_now.get(r, 0), 2), "quiet": round(lines_end.get(r, 0), 2),
                          "busy": round(lines_busy.get(r, 0), 2)} for r in members},
            "dormant_now": N.dormancy(F_now, living, (), rules)[0], "dormant_after_quiet": asleep_quiet,
            "woken_by_busy": woken, "dormant_after_busy": N.dormancy(F_busy, living, (), rules)[0],
            "busy": {"votes_a_day": busy, "days": days_ahead,
                     "at_cap": sorted(g for g in living if abs(F_nocap[g]["visitor"]) > rules.visitor_cap),
                     "most_visitor_food_uncapped": round(max((F_nocap[g]["visitor"] for g in living), default=0.0), 2)}}
    return info


def words(info: dict) -> str:
    """The report in plain words (markdown)."""
    r = info["rules"]
    L = info["lines"]
    out = [f"# Votes as weather: dry run, {info['when']}", "",
           "Nothing here has happened. This is what the nutrient field would do with the votes the population already holds. "
           "Breeding, the Pi and the radio are untouched.", "",
           f"The population: {info['organisms']} organisms ever born, {info['living']} living, in {len(L)} families. "
           f"Real votes: {info['votes']['user']} from Ben, {info['votes']['visitor']} from visitors, {info['votes']['claude']} from the live judge"
           + (f", between {info['vote_days'][0]} and {info['vote_days'][1]}." if info["vote_days"] else "."), "",
           "## The proposed numbers (Ben decides)", "",
           f"- One vote of Ben's deposits {r['weights']['user']:g}, a visitor's {r['weights']['visitor']:g}, the live judge's {r['weights']['claude']:g}.",
           f"- All visitors together on one organism count no further than {r['visitor_cap']:g}.",
           f"- Everything halves every {r['half_life_d']:g} days. Every organism is born with {r['ration']:g}.",
           f"- A vote also feeds the family: {r['kin']:g} of it for each step away in the family tree, as far as {r['reach']} steps. A dislike reaches relatives at {r['dislike_spread']:g} of that.",
           f"- Dormant under {r['dormant_below']:g}, awake again over {r['wake_above']:g}.", "",
           "## The week, line by line", "",
           "The mean food of each family's living members (a newborn's ration is 1). Real days first, then days with no votes at all.", ""]
    names = sorted(L, key=lambda k: -L[k]["now"])
    head = "| Day | votes (Ben / visitors / judge) | " + " | ".join(names) + " |"
    out += [head, "|" + "---|" * (len(names) + 2)]
    for row in info["timeline"]:
        v = row["votes"]
        out.append(f"| {row['day']}{' (no votes)' if row['ahead'] else ''} | {v['user']} / {v['visitor']} / {v['claude']} | "
                   + " | ".join(f"{row['lines'].get(n, 0):.1f}" for n in names) + " |")
    out += ["", "## Who would grow and who would fade", ""]
    for n in names:
        d = L[n]
        rows = [x for x in info["rows"] if x["line"] == n]
        own = sum(1 for x in rows if x["votes"]["user"][0] + x["votes"]["user"][1] > 0)
        ben = sum(x["food"]["user"] for x in rows) / len(rows)
        judge = sum(x["food"]["claude"] for x in rows) / len(rows)
        vis = sum(x["food"]["visitor"] for x in rows) / len(rows)
        ch = sum(x["chance"] for x in rows) / len(rows)
        trend = "would grow" if ch > 1.05 else "would fade" if ch < 0.9 else "would hold"
        why = (f"through the family tree its members hold {ben:+.2f} from Ben's votes, {judge:+.2f} from the live judge's and {vis:+.2f} from visitors'"
               if abs(ben) + abs(judge) + abs(vis) > 0.02 else "nobody has voted on it or near it, so it lives on its birth ration, which is running down")
        out.append(f"- **{n}** ({len(d['members'])} living): {d['now']:.2f} each now, {d['quiet']:.2f} after {info['busy']['days']} quiet days. "
                   f"It {trend} (chance x{ch:.2f}): {why}. Ben voted on {own} of its {len(d['members'])} living members directly.")
    out += ["", "## Who would go dormant", "",
            f"- Today: {', '.join(info['dormant_now']) or 'nobody'}.",
            f"- After {info['busy']['days']} days with no votes: {', '.join(info['dormant_after_quiet']) or 'nobody'}.",
            f"- With a busy radio over those days ({info['busy']['votes_a_day']} made-up visitor votes a day): "
            f"{', '.join(info['dormant_after_busy']) or 'nobody'} dormant; woken by visitors: {', '.join(info['woken_by_busy']) or 'nobody'}.",
            f"- The cap: without it the best-fed organism would hold {info['busy']['most_visitor_food_uncapped']:g} from visitors; "
            f"with it {r['visitor_cap']:g}. {len(info['busy']['at_cap'])} of {info['living']} living organisms reach the cap.", "",
            "## What would change today: the chance to breed or reach the radio", "",
            "| Organism | line | food (own ration + Ben + visitors + judge) | chance | share before | share after |", "|---|---|---|---|---|---|"]
    for x in info["rows"]:
        f = x["food"]
        out.append(f"| {x['id']} | {x['line']} | {f['total']:.2f} ({f['ration']:.2f} {f['user']:+.2f} {f['visitor']:+.2f} {f['claude']:+.2f}) | "
                   f"x{x['chance']:.2f} | {x['share_before']:.1f}% | {x['share_after']:.1f}% |")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days-ahead", type=int, default=4)
    ap.add_argument("--busy", type=int, default=40)
    ap.add_argument("--judge", type=float, default=None, help="try this weight for the live judge's votes")
    ap.add_argument("--half-life", type=float, default=None, help="try this half-life, days")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    over = {}
    if a.judge is not None:
        over["weights"] = {"claude": a.judge}
    if a.half_life is not None:
        over["half_life_d"] = a.half_life
    info = report(a.days_ahead, a.busy, over=over)
    OUT.mkdir(parents=True, exist_ok=True)
    name = "dry-run" + (f"-{a.tag}" if a.tag else "")
    (OUT / f"{name}.json").write_text(json.dumps(info, indent=1, default=list))
    text = words(info)
    (OUT / f"{name}.md").write_text(text)
    print(text)
    print(f"wrote {OUT / name}.md")


if __name__ == "__main__":
    main()
