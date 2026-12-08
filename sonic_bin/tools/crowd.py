"""Crowd vs curator (7 Dec): Ben's votes next to the radio visitors' votes, organism by organism.

Read-only. It reads the population's lineage.json as the Mac's last pull from the Pi left it and
changes nothing: no weight, no fitness, no taste model, no file in the population, nothing on the Pi
and nothing on the public radio. The page it can write goes to renders/ (git-ignored).

  .venv/bin/python -m sonic_bin.tools.crowd            the three lists, printed
  .venv/bin/python -m sonic_bin.tools.crowd --page     also writes renders/crowd.html and says where
  http://127.0.0.1:8765/crowd                          the same page while the live set runs

  compare(root)   the lists as data
  text(c)         as plain text
  page(c)         as one small HTML page
  public(root)    the radio's one public line, as two numbers (agreed, of): totals only

Whose vote is whose: a vote's "by" (evo/verdicts.py): "user" is Ben, "visitor" a radio listener.
Claude's votes are left out. A side likes an organism when its votes add up above zero and doesn't
when they add up below (a kick-out counts as the down-votes it gave); at exactly zero it is undecided
and the organism is in none of the three lists. The part is the one it was judged in, read from the
vote itself ("+ on the habitat page (drone)"); votes from the old clip page and saved combinations
name no part.
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
from pathlib import Path

from ..config import ROOT

BEN, VISITOR = "user", "visitor"
PARTS = ("drone", "pad", "texture", "accents")
OUT = ROOT / "renders" / "crowd.html"

LISTS = (("both", "Both like"),
         ("visitors_only", "Visitors like, I don't"),
         ("ben_only", "I like, visitors don't"))


def _root() -> Path:
    from ..evo.view import home
    return home()


def _read(path: Path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _side() -> dict:
    return {"up": 0, "down": 0, "net": 0}


def tally(lineage: dict) -> dict:
    """id -> {"parts": [...], "ben": {up, down, net}, "visitors": {...}, "kicked": bool}, for every
    organism Ben or a visitor has voted on. up / down: how many votes' worth each way."""
    out = {}
    for gid, entry in (lineage or {}).items():
        row = None
        for f in (entry or {}).get("fitness", []) or []:
            if f.get("kind") != "vote":
                continue
            by = f.get("by") or BEN                     # the oldest votes carry no "by": they are Ben's
            if by not in (BEN, VISITOR):
                continue
            try:
                v = int(round(float(f.get("value", 0))))
            except (TypeError, ValueError):
                continue
            if not v:
                continue
            if row is None:
                row = {"id": gid, "parts": [], "ben": _side(), "visitors": _side(), "kicked": False,
                       "status": (entry or {}).get("status", ""), "t": 0.0}
            side = row["ben" if by == BEN else "visitors"]
            side["up" if v > 0 else "down"] += abs(v)
            side["net"] += v
            try:
                row["t"] = max(row["t"], float(f.get("t") or 0))
            except (TypeError, ValueError):
                pass
            why = str(f.get("why", ""))
            m = re.search(r"\((\w+)", why)
            if m and m.group(1) in PARTS and m.group(1) not in row["parts"]:
                row["parts"].append(m.group(1))
            if by == BEN and why.startswith("kicked out"):
                row["kicked"] = True
        if row:
            row["parts"].sort(key=PARTS.index)
            out[gid] = row
    return out


def compare(root=None) -> dict:
    """The three lists, plus who has only been judged by one side so far."""
    root = Path(root) if root else _root()
    rows = tally(_read(root / "lineage.json"))
    c = {"both": [], "visitors_only": [], "ben_only": [], "waiting_for_ben": [], "waiting_for_visitors": 0,
         "ben_voted": 0, "visitors_voted": 0, "root": str(root)}
    try:
        c["as_of"] = (root / "lineage.json").stat().st_mtime
    except OSError:
        c["as_of"] = None
    for r in rows.values():
        b, v = r["ben"], r["visitors"]
        ben_any, vis_any = b["up"] + b["down"] > 0, v["up"] + v["down"] > 0
        c["ben_voted"] += ben_any
        c["visitors_voted"] += vis_any
        if ben_any and not vis_any:
            c["waiting_for_visitors"] += 1
        elif vis_any and not ben_any:
            c["waiting_for_ben"].append(r)
        elif b["net"] > 0 and v["net"] > 0:
            c["both"].append(r)
        elif v["net"] > 0 and b["net"] < 0:
            c["visitors_only"].append(r)
        elif b["net"] > 0 and v["net"] < 0:
            c["ben_only"].append(r)
    for k in ("both", "visitors_only", "ben_only", "waiting_for_ben"):
        c[k].sort(key=lambda r: (-(r["visitors"]["up"] + r["visitors"]["down"] + r["ben"]["up"] + r["ben"]["down"]),
                                 r["id"]))
    return c


LAST = 10                  # the public line looks at the last this many organisms both sides decided on


def public(root, last: int = LAST) -> dict:
    """Crowd vs curator for the public radio: of the last `last` organisms that both Ben and the
    listeners have decided on (each side's votes add up above or below zero), on how many did they
    agree (both like or both don't). Two numbers and nothing else: no ids, no parts, no per-visitor
    count and never a note, so nothing on the page can point at a visitor."""
    rows = [r for r in tally(_read(Path(root) / "lineage.json")).values()
            if r["ben"]["net"] and r["visitors"]["net"]]
    rows.sort(key=lambda r: r["t"], reverse=True)
    rows = rows[:last]
    agreed = sum((r["ben"]["net"] > 0) == (r["visitors"]["net"] > 0) for r in rows)
    return {"agreed": agreed, "of": len(rows)}


def _counts(side: dict) -> str:
    return f"+{side['up']} / -{side['down']}"


def _part(r: dict) -> str:
    return ", ".join(r["parts"]) or "part not recorded"


def _when(t) -> str:
    return time.strftime("%d %b %H:%M", time.localtime(t)) if t else "unknown"


def text(c: dict) -> str:
    L = [f"Crowd vs curator: votes as of the last pull from the Pi ({_when(c.get('as_of'))})",
         f"You have voted on {c['ben_voted']} organisms, visitors on {c['visitors_voted']}.", ""]
    for key, title in LISTS:
        L.append(f"{title} ({len(c[key])})")
        if not c[key]:
            L.append("  none yet")
        for r in c[key]:
            L.append(f"  {_part(r):<18} {r['id']:<10} me {_counts(r['ben']):<10} visitors {_counts(r['visitors'])}"
                     + ("  (kicked out)" if r["kicked"] else ""))
        L.append("")
    if c["waiting_for_ben"]:
        L.append(f"Visitors have voted on these and you haven't yet ({len(c['waiting_for_ben'])})")
        for r in c["waiting_for_ben"]:
            L.append(f"  {_part(r):<18} {r['id']:<10} visitors {_counts(r['visitors'])}")
        L.append("")
    L.append(f"{c['waiting_for_visitors']} organisms have your votes and no visitor's yet.")
    return "\n".join(L)


def page(c: dict) -> str:
    e = html.escape

    def table(rows, ben=True):
        if not rows:
            return '<p class="none">none yet</p>'
        head = "<tr><th>part</th><th>id</th>" + ("<th>me</th>" if ben else "") + "<th>visitors</th></tr>"
        body = "".join(
            f"<tr><td>{e(_part(r))}</td><td class=id>{e(r['id'])}{' <span class=k>kicked out</span>' if r['kicked'] else ''}</td>"
            + (f"<td>{e(_counts(r['ben']))}</td>" if ben else "") + f"<td>{e(_counts(r['visitors']))}</td></tr>"
            for r in rows)
        return f"<table>{head}{body}</table>"

    parts = [f"<section><h2>{e(title)} <span>{len(c[key])}</span></h2>{table(c[key])}</section>" for key, title in LISTS]
    if c["waiting_for_ben"]:
        parts.append(f"<section><h2>Visitors voted, I haven't yet <span>{len(c['waiting_for_ben'])}</span></h2>"
                     f"{table(c['waiting_for_ben'], ben=False)}</section>")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Crowd vs curator</title>
<style>
body{{background:#0b0b0c;color:#d8d8d8;font:14px/1.5 ui-monospace,Menlo,monospace;max-width:720px;margin:40px auto;padding:0 20px}}
h1{{font-size:18px;font-weight:600;margin:0 0 4px}} h2{{font-size:14px;margin:28px 0 8px;font-weight:600}}
h2 span{{color:#777;font-weight:400;margin-left:6px}} p{{color:#999;margin:4px 0}} .none{{color:#666}}
table{{border-collapse:collapse;width:100%}} th,td{{text-align:left;padding:5px 10px 5px 0;border-bottom:1px solid #222}}
th{{color:#777;font-weight:400}} .id{{color:#fff}} .k{{color:#888;font-size:12px;margin-left:6px}}
</style></head><body>
<h1>Crowd vs curator</h1>
<p>My votes next to the radio visitors' votes, as of the last pull from the Pi ({e(_when(c.get('as_of')))}).</p>
<p>I have voted on {c['ben_voted']} organisms, visitors on {c['visitors_voted']}. Counts are votes for / against.</p>
{''.join(parts)}
<p style="margin-top:28px">{c['waiting_for_visitors']} organisms have my votes and no visitor's yet. This page only reads; it changes nothing.</p>
</body></html>
"""


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    c = compare()
    print(text(c))
    if "--page" in argv:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(page(c))
        print(f"\npage: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
