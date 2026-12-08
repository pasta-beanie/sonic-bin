"""Votes as weather (8 Dec, cybernetics feature 3): a nutrient field over the population. Behind
config.toml [nutrients] mode, "off" by default: off, nothing in the breeder, the nursery or the radio
reads it and no population is touched (tools/nutrients_dry.py still shows what it would do). "on",
the breeder (the population's only writer) runs `weather` every WEATHER_S: see "live" below.

A vote no longer judges one organism; it feeds the ground around it:

  deposit    a vote of value v by someone leaves weight(by) x v on the organism it was given to, and
             a share on its family: `kin` of it for each step away in the family tree (a parent or a
             child is one step, a sibling two), as far as `reach` steps. The Pi breeds about 1,400
             organisms a day, so the organisms Ben voted on are gone within hours and the living are
             15 to 55 steps from them (measured 8 Dec): a field that fed only parents and children
             would never reach anyone alive. A dislike is a negative deposit; it reaches relatives at
             `dislike_spread` of that, so one bad child does not starve a family.
  ration     every organism is born with `ration` nutrients of its own.
  decay      everything halves every `half_life_d` days: old popularity fades, and an organism nobody
             votes on, or near, slowly runs out.
  sources    Ben's votes ("user"), visitors' ("visitor") and the live judge's ("claude") are kept as
             separate amounts on every organism. Visitors' total on one organism counts no further
             than +-`visitor_cap`, however many of them vote.
  total      ration + Ben's + visitors' (capped) + the live judge's, never under 0.
  dormant    a living organism whose total is under `dormant_below` goes dormant: stored, not deleted,
             out of breeding and the radio. A dormant one whose total climbs back over `wake_above`
             (its relatives were liked) wakes.
  chance     how much likelier an organism is to breed or be picked for the radio: x `chance`(total),
             from 0.5 (almost out of food) to 2 (well fed), 1 at a newborn's ration.

The live judge's weight is proposed at 0: in the first dry run (8 Dec) its 460 votes, at a quarter of
a vote each, put +6 to +16 on every member of the big family against -0.4 from Ben's 192; a voter
that never tires drowns one that does.

Every number in Rules is a PROPOSAL (config.toml [nutrients]): the weights, the cap and the decay are
Ben's taste calls (IDEAS 52).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

DAY_S = 86400.0
SOURCES = ("user", "visitor", "claude")


@dataclass(frozen=True)
class Rules:
    weights: dict = field(default_factory=lambda: {"user": 1.0, "visitor": 0.5, "claude": 0.0})
    visitor_cap: float = 2.0
    half_life_d: float = 3.0
    ration: float = 1.0
    kin: float = 0.85
    reach: int = 24
    dislike_spread: float = 0.5
    dormant_below: float = 0.25
    wake_above: float = 0.5

    @classmethod
    def from_config(cls, block: dict | None) -> "Rules":
        b = dict(block or {})
        b.pop("mode", None)
        if "reach" in b:
            b["reach"] = int(b["reach"])
        if "weights" in b:
            b["weights"] = {**cls().weights, **{k: float(v) for k, v in b["weights"].items()}}
        return cls(**b)


def votes(history: dict) -> list:
    """Every vote in a population's history as (t, organism, by, value), oldest first. A voter the
    rules do not know (an old record with no `by`) counts as Ben: the habitat page's votes before
    there were other voters."""
    out = []
    for gid, L in history.items():
        for f in L.get("fitness", ()):
            if f.get("kind") == "vote":
                by = f.get("by") or "user"
                out.append((float(f["t"]), gid, by if by in SOURCES else "user", float(f["value"])))
    return sorted(out)


def family(history: dict) -> dict:
    """organism -> its parents and children (one step away in the family tree)."""
    near: dict = {g: set() for g in history}
    for gid, L in history.items():
        for p in L.get("parents", ()):
            if p in near and p != gid:
                near[gid].add(p)
                near[p].add(gid)
    return near


def kin_of(gid: str, fam: dict, reach: int) -> dict:
    """relative -> steps away (1..reach), by the shortest way through parents and children."""
    seen = {gid: 0}
    edge = [gid]
    for d in range(1, reach + 1):
        nxt = []
        for g in edge:
            for o in fam.get(g, ()):
                if o not in seen:
                    seen[o] = d
                    nxt.append(o)
        edge = nxt
        if not edge:
            break
    seen.pop(gid)
    return seen


def field_at(history: dict, now: float, rules: Rules = Rules(), extra_votes: list | None = None,
             fam: dict | None = None) -> dict:
    """The field at time `now`: organism -> {"ration", "user", "visitor", "claude", "total"}, each
    amount as it stands after decay. Only votes and births up to `now` count. extra_votes: more
    (t, organism, by, value), e.g. a simulated week."""
    fam = fam if fam is not None else family(history)
    half = rules.half_life_d * DAY_S
    F = {}
    for gid, L in history.items():
        born = float(L.get("born") or now)
        if born > now:
            continue
        F[gid] = {"ration": rules.ration * 0.5 ** ((now - born) / half), "user": 0.0, "visitor": 0.0, "claude": 0.0}
    kin: dict = {}
    for t, gid, by, value in votes(history) + list(extra_votes or ()):
        if t > now or gid not in F:
            continue
        amount = rules.weights.get(by, 0.0) * value * 0.5 ** ((now - t) / half)
        if abs(amount) < 1e-4:                      # faded away (or a voter with weight 0)
            continue
        F[gid][by] += amount
        k = 1.0 if amount > 0 else rules.dislike_spread
        if gid not in kin:
            kin[gid] = kin_of(gid, fam, rules.reach)
        for o, d in kin[gid].items():
            if o in F:
                F[o][by] += amount * k * rules.kin ** d
    for row in F.values():
        v = max(-rules.visitor_cap, min(rules.visitor_cap, row["visitor"]))
        row["total"] = max(0.0, row["ration"] + row["user"] + v + row["claude"])
    return F


def chance(total: float, rules: Rules = Rules()) -> float:
    """x how likely to breed or be picked for the radio: 0.5 with no food, 1 at a newborn's ration,
    2 from three rations up."""
    r = max(1e-9, rules.ration)
    x = total / r
    return round(0.5 + 0.5 * x if x <= 1.0 else min(2.0, 1.0 + 0.5 * (x - 1.0)), 3)


def dormancy(F: dict, living, dormant, rules: Rules = Rules()) -> tuple:
    """(who of the living would go dormant, who of the dormant would wake), by the field."""
    sleep = sorted(g for g in living if g in F and F[g]["total"] < rules.dormant_below)
    wake = sorted(g for g in dormant if g in F and F[g]["total"] > rules.wake_above)
    return sleep, wake


# --- live (8 Dec, Ben: "Yes, build it"): only with [nutrients] mode = "on", only where the breeder runs ---
# The breeder calls weather() at its start and every WEATHER_S. It leaves three things in state.json,
# which is all anyone else reads (as with the taste model's guesses):
#   nutrients.chance   living organism -> x0.5..x2. Population.selection (who breeds, who the cull
#                      retires) and view.likelier (the opening four, the next newcomer, the radio's
#                      fours) multiply by it; an organism not in it (born since) counts x1.
#   nutrients.total    the same organisms' food, for the pages and the logs
#   dormant            who sleeps: out of `living` (so out of breeding, the live set and new radio
#                      fours), genome kept in archive/, entry kept in the record in play
# A vote still counts in an organism's own fitness as before (population.score); the field is on top.
WEATHER_S = 600.0           # between two readings of the field (it moves over days, and reading costs the Pi a second or two)
AWAKE = 0.5                 # sleeping never takes the living under this share of the population's places (in the
                            # trial of 8 Dec a week with no births and no votes put 21 of 24 to sleep without it)
MONTHS = 2                  # fossil months read: with a half-life of days, older votes weigh nothing


def record(root, months: int = MONTHS) -> dict:
    """The family tree and votes the field needs: the newest `months` fossil files, then the record
    in play (population.history reads every month ever written)."""
    from .population import read_json
    out = {}
    for p in sorted((Path(root) / "fossils").glob("*.jsonl"))[-months:]:
        try:
            text = p.read_text()
        except OSError:
            continue
        for ln in text.splitlines():
            try:
                d = json.loads(ln)
                out[d.pop("id")] = d
            except (ValueError, KeyError, AttributeError):
                continue
    out.update(read_json(Path(root) / "lineage.json", {}))
    return out


def weather(pop, rules: Rules = Rules(), protect=(), now: float | None = None) -> tuple:
    """Read the field and act on it: wake the dormant whose food came back, put the starved to sleep,
    leave everyone's chance in the state, save. Never asleep: the protected (the one playing, the
    elite) and the last players of a part (Population.PART_KEEP), and never so many that fewer than
    AWAKE of the places stay filled. At most as many sleepers as the
    population has places; the longest asleep then becomes an ordinary archived organism (still on
    disk). Returns (who went to sleep, who woke)."""
    now = time.time() if now is None else now
    H = record(pop.root)
    H.update(pop.lineage)                           # the breeder's own copy is newer than the file
    F = field_at(H, now, rules)
    st = pop.state
    dormant = st.setdefault("dormant", [])
    sleep, wake = dormancy(F, st["living"], dormant, rules)
    woke = [g for g in wake if pop.wake(g)]
    slept = []
    for g in sorted(sleep, key=lambda g: F[g]["total"]):            # the hungriest first
        if len(st["living"]) <= max(1, int(pop.pop_max * AWAKE)):   # a famine never empties the house
            break
        if g in protect or g in pop.last_of_a_part():
            continue
        pop.sleep(g)
        slept.append(g)
    while len(dormant) > pop.pop_max:
        pop.archive(dormant[0])                     # asleep the longest: archived, not deleted
    if woke:
        pop.cull(set(protect) | set(woke))          # a woken one takes a place, as a newborn does
    alive = [g for g in st["living"] if g in F]
    st["nutrients"] = {"t": now, "chance": {g: chance(F[g]["total"], rules) for g in alive},
                       "total": {g: round(F[g]["total"], 3) for g in alive + [d for d in dormant if d in F]}}
    pop.save()
    return slept, woke


def clear(pop, protect=()) -> list:
    """Switched off: nobody's chance is leaned any more and every sleeper wakes (the cull then keeps
    the population to its size by the old rules). Returns who woke. Nothing to do: nothing written."""
    st = pop.state
    if "nutrients" not in st and not st.get("dormant"):
        return []
    st.pop("nutrients", None)
    woke = [g for g in list(st.get("dormant", [])) if pop.wake(g)]
    st.pop("dormant", None)
    if woke:
        pop.cull(set(protect) | set(woke))
    pop.save()
    return woke
