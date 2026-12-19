"""The population on disk (evo/), written ONLY by the breeder process.

  evo/founders/<id>.toml   hand-written starting genomes (in git)
  evo/genomes/<id>.toml    living genomes (at most POP_MAX)
  evo/archive/<id>.toml    every genome that left the population, rejected or retired: never deleted
  evo/bookmarks/<id>.toml  permanent copies of bookmarked genomes (B)
  evo/lineage.json         the genomes in play: parents, mutations, generation, fitness history, status
  evo/fossils/<month>.jsonl  every other genome that ever lived, one line each, written once (block 5b
                           of docs/plan-pi-nursery.md); history() reads both
  evo/state.json           counter, living, bookmarks, playing, votes, unhealthy
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from ..config import ROOT
from . import genome as G

# the four components every ambient genome plays (sonic_bin/evo/genome.py)
from .genome import COMPONENTS

EVO = ROOT / "evo"
FOUNDERS = EVO / "founders"
LIVING = EVO / "genomes"
ARCHIVE = EVO / "archive"
BOOKMARKS = EVO / "bookmarks"
LINEAGE = EVO / "lineage.json"
STATE = EVO / "state.json"


def _write_json(path: Path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1))
    tmp.replace(path)


FOLDERS = ("genomes", "bookmarks", "archive", "founders")     # where an organism's file may be, in this order
# What a copy of a population holds (the Mac's copy of the Pi's, tools/pi_sync.pull): never snapshots/,
# archive/ only when asked (COPY_ALL). visitor-notes.jsonl: the radio's listeners (evo/notes.VISITOR_FILE).
COPY = ["genomes/", "bookmarks/", "founders/", "fossils/", "state.json", "lineage.json", "taste.md", "visitor-notes.jsonl"]
COPY_ALL = COPY + ["archive/"]


def genome_path(root, gid: str) -> Path | None:
    """An organism's file in this population: living, bookmarked, archived or a founder."""
    for d in FOLDERS:
        p = Path(root) / d / f"{gid}.toml"
        if p.exists():
            return p
    return None


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def _load_state(path: Path, default):
    """A missing file starts fresh. A damaged one is copied aside and the start stops: the next save
    would otherwise write the default over the only record of the population."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        aside = path.with_name(f"{path.name}.damaged-{int(time.time())}")
        shutil.copy2(path, aside)
        raise RuntimeError(f"{path} is damaged and was not overwritten; a copy is at {aside}") from None


def history(root: Path = EVO, months: int | None = None) -> dict:
    """Every organism that ever lived: the fossils (oldest month first, a later line wins), then
    the record in play, which wins over both. For readers; the breeder keeps only what's in play.
    `months` reads only the newest that many fossil files (nutrients.record)."""
    out = {}
    files = sorted((Path(root) / "fossils").glob("*.jsonl"))
    for p in (files if months is None else files[-months:]):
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


def score(L: dict | None, state: dict, gid: str) -> float:
    """Selection fitness of one lineage entry: the pre-listen score, the live reports, your votes, and how much
    of its stays you kept it muted (a whole stay muted weighs as one dislike)."""
    if not L:
        return 0.0
    pre = [f["value"] for f in L["fitness"] if f["kind"] == "prelisten"]
    live = [f["value"] for f in L["fitness"] if f["kind"] == "live"]
    base = pre[-1] if pre else 0.0
    if live:
        base = 0.6 * base + 0.4 * (sum(live) / len(live))
    v = state.get("votes", {}).get(gid, 0)
    taste = 0.15 * v if v > 0 else 0.25 * v          # a dislike weighs more than a like
    muted = sum(f["value"] for f in L["fitness"] if f["kind"] == "muted")
    taste -= 0.25 * min(1.0, muted)                  # muted for a whole stay: as much as one dislike
    if gid in state.get("unhealthy", []):
        return 0.0
    return max(0.0, min(1.5, base + taste))


def disk_mb(root: Path = EVO) -> float:
    total = 0
    for dp, _, files in os.walk(root):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total / 1e6


def _torn_tail(path: Path) -> bool:
    """True when the file has bytes and its last one is not a newline (an append was cut short)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                return False
            f.seek(-1, os.SEEK_END)
            return f.read(1) != b"\n"
    except FileNotFoundError:
        return False


class Population:
    def __init__(self, root: Path = EVO, pop_max: int = 16):
        self.root = Path(root)
        self._parts: dict = {}       # gid -> the four-node parts it can play
        self._genes: dict = {}       # gid -> its genome (part crowding)
        self.living_dir = self.root / "genomes"
        self.archive_dir = self.root / "archive"
        self.bookmark_dir = self.root / "bookmarks"
        self.lineage_path = self.root / "lineage.json"
        self.state_path = self.root / "state.json"
        self.pop_max = int(pop_max)
        for d in (self.living_dir, self.archive_dir, self.bookmark_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.lineage = _load_state(self.lineage_path, {})
        self.state = _load_state(self.state_path, {"counter": 0, "living": [], "bookmarks": [], "playing": None,
                                                   "votes": {}, "unhealthy": [], "births": 0, "rejected": 0})

    # --- persistence --------------------------------------------------------------
    def save(self):
        _write_json(self.lineage_path, self.lineage)
        _write_json(self.state_path, self.state)

    def save_state(self):
        """Only state.json: when nothing in the record changed (a new id was taken)."""
        _write_json(self.state_path, self.state)

    # --- the fossil record (block 5b): what's not in play leaves lineage.json, written once ------
    RECENT = 200                # the newest births stay in play (reviews, clips, the tree look there)

    def in_play(self) -> set:
        st = self.state
        keep = set(st["living"]) | set(st.get("bookmarks", [])) | set(st.get("votes", {})) | {st.get("playing")}
        keep |= set(st.get("dormant", []))           # asleep (evo/nutrients.py): they may wake
        for gid, L in self.lineage.items():
            if not L.get("parents") or L.get("bookmarked") or any(f["kind"] in ("vote", "live", "muted") for f in L["fitness"]):
                keep.add(gid)
        newest = sorted(self.lineage, key=lambda g: self.lineage[g].get("born", 0), reverse=True)
        return keep | set(newest[:self.RECENT])

    def fossilise(self) -> int:
        """Move what's out of play to fossils/<year-month>.jsonl and save. The fossils are written
        (and synced) first, so a crash in between leaves an entry in both files, never in neither."""
        for gid in self.lineage:                         # the first split: founder lines from the full record
            self.founder_roots(gid)
        keep = self.in_play()
        leave = [g for g in self.lineage if g not in keep]
        if not leave:
            return 0
        path = self.root / "fossils" / f"{time.strftime('%Y-%m')}.jsonl"
        path.parent.mkdir(exist_ok=True)
        torn = _torn_tail(path)
        with open(path, "a") as f:
            if torn:
                f.write("\n")                    # a cut-off record stays its own line; the new one isn't glued to it
            for g in leave:
                f.write(json.dumps({"id": g, **self.lineage[g]}) + "\n")
            f.flush()
            os.fsync(f.fileno())
        for g in leave:
            del self.lineage[g]
        self.save()
        return len(leave)

    def revive(self, gid: str) -> dict | None:
        """Bring a fossil's entry back into the record in play (a late vote, report or bookmark)."""
        found, head = None, f'{{"id": "{gid}"'
        for p in sorted((self.root / "fossils").glob("*.jsonl"), reverse=True):
            try:
                text = p.read_text()
            except OSError:
                continue
            for ln in text.splitlines():
                if ln.startswith(head):
                    try:
                        found = json.loads(ln)                # the last line for it wins
                    except ValueError:
                        pass
            if found:
                break
        if found is None:
            return None
        found.pop("id", None)
        self.lineage[gid] = found
        return found

    def genome(self, gid: str) -> dict:
        p = genome_path(self.root, gid)
        if p is None:
            raise KeyError(gid)
        return G.load(p)

    def remember(self, gid: str, memory: dict):
        """Store what an organism's controller learned while playing live in its genome, where
        its offspring inherit it (living and bookmarked copies; founders and the archive stay as they were)."""
        for d in (self.living_dir, self.bookmark_dir):
            p = d / f"{gid}.toml"
            if p.exists():
                g = G.load(p)
                g.setdefault("cyber", {})["memory"] = {k: list(v) for k, v in memory.items()}
                G.save(G.validate(g)[0], p)

    def next_id(self) -> str:
        """g00001, ... (a style's own population: its letter, e.g. c00001 for chip). An id already on
        disk or in the lineage is skipped, so a lost counter can never hand out a live organism's id."""
        prefix = self.state.get("prefix", "g")
        while True:
            self.state["counter"] += 1
            gid = f"{prefix}{self.state['counter']:05d}"
            if gid not in self.lineage and genome_path(self.root, gid) is None:
                return gid

    # --- membership ---------------------------------------------------------------------
    def record(self, g: dict, parents, mutations, fitness: dict, status: str):
        roots = set().union(*(self.founder_roots(p) for p in parents)) if parents else {g["id"]}
        self.lineage[g["id"]] = {
            "parents": list(parents), "roots": sorted(roots), "mutations": list(mutations),
            "generation": int(g.get("generation", 0)),
            "born": time.time(), "status": status, "describe": G.describe(g),
            "fitness": [{"t": time.time(), "kind": "prelisten", "value": fitness.get("total", 0.0),
                         "components": fitness.get("components", {}), "descriptors": fitness.get("descriptors", {}),
                         "notes": fitness.get("notes", []), "version": fitness.get("version"),
                         "world": fitness.get("world")}],
        }

    def add_living(self, g: dict):
        G.save(g, self.living_dir / f"{g['id']}.toml")
        if g["id"] not in self.state["living"]:
            self.state["living"].append(g["id"])
        self.lineage[g["id"]]["status"] = "living"

    def archive(self, gid: str, status: str = "archived"):
        src = self.living_dir / f"{gid}.toml"
        if src.exists():
            shutil.move(str(src), str(self.archive_dir / f"{gid}.toml"))
        was_living = gid in self.state["living"]
        if was_living:
            self.state["living"].remove(gid)
        if status != "dormant" and gid in self.state.get("dormant", ()):
            self.state["dormant"].remove(gid)        # a sleeper retired for good
        if gid in self.lineage:
            self.lineage[gid]["status"] = status
            if was_living:
                self.lineage[gid]["left"] = time.time()   # when it left the pool (the Nursery page's tree)

    # --- votes as weather (evo/nutrients.py; only with [nutrients] mode = "on") -----------------
    def sleep(self, gid: str):
        """Dormant: out of the living, its genome kept in archive/, able to wake."""
        self.archive(gid, status="dormant")
        d = self.state.setdefault("dormant", [])
        if gid not in d:
            d.append(gid)

    def wake(self, gid: str) -> bool:
        """A dormant organism back among the living (False: its file or its entry is gone)."""
        d = self.state.setdefault("dormant", [])
        if gid in d:
            d.remove(gid)
        src = self.archive_dir / f"{gid}.toml"
        if not src.exists() or gid not in self.lineage or gid in self.state["living"]:
            return False
        shutil.move(str(src), str(self.living_dir / f"{gid}.toml"))
        self.state["living"].append(gid)
        self.lineage[gid]["status"] = "living"
        self.lineage[gid].pop("left", None)
        return True

    def chance(self, gid: str) -> float:
        """x how likely by the nutrient field (0.5 to 2); 1 while the field is off or it was born since."""
        return float(((self.state.get("nutrients") or {}).get("chance") or {}).get(gid, 1.0))

    def store_rejected(self, g: dict):
        G.save(g, self.archive_dir / f"{g['id']}.toml")
        self.lineage[g["id"]]["status"] = "rejected"
        self.state["rejected"] = self.state.get("rejected", 0) + 1

    # --- scores -------------------------------------------------------------------------------
    def fitness(self, gid: str) -> float:
        """Selection fitness: the pre-listen score, the live reports, and your votes."""
        return score(self.lineage.get(gid), self.state, gid)

    # --- diversity (fitness sharing, journal experiment 2) -------------------------------------
    SHARE_SIGMA = 0.35          # how alike two organisms must sound to share a niche (0 = identical)
    sharing = True

    def latest_prelisten(self, gid: str) -> dict:
        """The most recent pre-listen: the one evidence every selection reads (fitness,
        descriptors, taste), so a rescore under new rules replaces the old evidence everywhere."""
        L = self.lineage.get(gid) or {}
        pre = [f for f in L.get("fitness", []) if f["kind"] == "prelisten"]
        return pre[-1] if pre else {}

    def descriptor(self, gid: str):
        """Where an organism sits in ambient sound space, from its latest s4 pre-listen (each axis
        ~0-1): brightness, width, loudness range, noisiness, spectral change, loudness."""
        d = self.latest_prelisten(gid).get("descriptors")
        if not d:
            return None
        import math
        cen = d.get("brightness_hz") or d.get("centroid") or 100
        lra = d.get("lra_lu")
        return [math.log2(max(cen, 50) / 50) / 7, min(1.0, (d.get("width") or 0) * 1.6),
                min(1.0, (lra if lra is not None else 0) / 15), min(1.0, (d.get("noisiness", d.get("flatness")) or 0) * 3),
                min(1.0, (d.get("spectral_change") or 0) / 0.15), ((d.get("lufs") or -60) + 42) / 30]

    PART_SIGMA = 0.12           # two versions of a part this close (mean gene difference) count as near-copies

    def part_genes(self, gid: str):
        """An organism's genome, kept once read (its parts' genes never change after birth)."""
        if gid not in self._genes:
            try:
                self._genes[gid] = self.genome(gid)
            except KeyError:
                return None
        return self._genes[gid]

    def part_crowd(self, gid: str, among) -> float:
        """How many of the others already play its parts, part by part (6 Dec night: the four-node
        mode plays each part on its own, and 16 living held only ~5 different textures). A copy
        of all four parts counts 1, a copy of one part 1/4, a near-copy less."""
        a = self.part_genes(gid)
        if a is None:
            return 0.0
        crowd = 0.0
        for other in among:
            b = self.part_genes(other) if other != gid else None
            if b is None:
                continue
            for part in COMPONENTS:
                crowd += max(0.0, 1 - G.part_distance(a, b, part) / self.PART_SIGMA) / len(COMPONENTS)
        return crowd

    def shared_fitness(self, gid: str, among=None) -> float:
        """Fitness divided by how crowded its niche is, so distinct-sounding organisms survive:
        crowded by how the whole sounds (its pre-listen) and by copies of its parts (its genes)."""
        f = self.fitness(gid)
        if not self.sharing:
            return f
        among = among if among is not None else self.state["living"]
        crowd = 1.0 + self.part_crowd(gid, among)
        a = self.descriptor(gid)
        for other in (among if a is not None else ()):
            if other == gid:
                continue
            b = self.descriptor(other)
            if b is None:
                continue
            dist = sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5
            crowd += max(0.0, 1 - dist / self.SHARE_SIGMA)
        return f / crowd

    def selection(self, gid: str) -> float:
        """What breeding and culling use: shared fitness, leaned toward your predicted taste and,
        when votes are weather (evo/nutrients.py), by how well fed it is."""
        from .taste import factor
        return self.shared_fitness(gid) * factor(self, gid) * self.chance(gid)

    def founder_roots(self, gid: str) -> set:
        """The founder lines an organism descends from. Stored in its entry (`roots`) since block
        5b; an older entry's are found by walking its ancestors once, then stored."""
        L = self.lineage.get(gid)
        if L is not None and "roots" in L:
            return set(L["roots"])
        seen, stack, roots = set(), [gid], set()
        while stack:
            g = stack.pop()
            if g in seen:
                continue
            seen.add(g)
            A = self.lineage.get(g, {})
            if "roots" in A:
                roots |= set(A["roots"])
                continue
            ps = A.get("parents", [])
            if not ps:
                roots.add(g)
            stack += ps
        if L is not None:
            L["roots"] = sorted(roots)
        return roots

    def healthy_living(self) -> list[str]:
        return [g for g in self.state["living"] if g not in self.state["unhealthy"]]

    def add_fitness(self, gid: str, kind: str, value: float, **extra) -> bool:
        """Adds one fitness entry. False when the organism is in neither lineage nor fossils (nothing kept)."""
        L = self.lineage.get(gid) or self.revive(gid)
        if L is None:
            return False
        L["fitness"].append({"t": time.time(), "kind": kind, "value": value, **extra})
        return True

    def bookmark(self, gid: str):
        try:
            g = self.genome(gid)
        except KeyError:
            return
        G.save(g, self.bookmark_dir / f"{gid}.toml")
        if gid not in self.state["bookmarks"]:
            self.state["bookmarks"].append(gid)
        if gid in self.lineage or self.revive(gid):
            self.lineage[gid]["bookmarked"] = True

    # --- niches (light quality-diversity; s4, 5 Dec: ambient axes) --------------------------------
    NICHE_BRIGHT_HZ = 400.0     # median brightness under this = dark, over = bright
    NICHE_MOVING_LU = 5.0       # short-term loudness range under this = still, over = moving (it swells)
    NICHES = ("dark still", "dark moving", "bright still", "bright moving")

    def niche(self, gid: str, genome: dict | None = None) -> str | None:
        """Which of four ambient niches an organism lives in, from its latest pre-listen: dark or
        bright (where its brightness sits), still or moving (how far its loudness swells)."""
        d = self.latest_prelisten(gid).get("descriptors")
        if not d:
            return None
        cen = d.get("brightness_hz") or d.get("centroid") or 0
        lra = d.get("lra_lu") or 0
        return f"{'dark' if cen < self.NICHE_BRIGHT_HZ else 'bright'} {'moving' if lra >= self.NICHE_MOVING_LU else 'still'}"

    def niche_counts(self) -> dict:
        out = {}
        for g in self.state["living"]:
            n = self.niche(g)
            out[n] = out.get(n, 0) + 1
        return out

    FAMILY_CAP = 0.5            # no founder line may hold more than this share of the living

    def family_counts(self) -> dict:
        """Founder line -> how many living organisms descend from it (a crossover child counts
        in both of its lines)."""
        out = {}
        for g in self.state["living"]:
            for r in self.founder_roots(g):
                out[r] = out.get(r, 0) + 1
        return out

    PART_KEEP = 3               # the living keep at least this many players of each part (4 December)

    def parts(self, gid: str) -> set:
        """The four-node parts this organism can play: all four for an ambient genome."""
        if gid not in self._parts:
            try:
                g = self.genome(gid)
            except KeyError:
                return set()                                # no genome on disk (yet): not cached
            self._parts[gid] = set(COMPONENTS) if g.get("kind") == G.KIND else set()
        return self._parts[gid]

    def last_of_a_part(self) -> set:
        """The living whose leaving would leave a part with fewer than PART_KEEP players."""
        players = {}
        for g in self.state["living"]:
            for part in self.parts(g):
                players.setdefault(part, []).append(g)
        return {g for gs in players.values() if len(gs) <= self.PART_KEEP for g in gs}

    def cull(self, protect: set):
        """Keep the population bounded. First the family cap: while one founder line holds more
        than FAMILY_CAP of the living, retire that line's weakest. Otherwise retire the weakest
        of the MOST CROWDED niche. Never the protected, never an organism alone in its niche
        (so an offspring only displaces organisms that sound like it or share its family), and
        never one of the last PART_KEEP players of a part, so the four-node mode always has
        newcomers for every part (unless no one else is left to retire)."""
        while len(self.state["living"]) > self.pop_max:
            cands = [g for g in self.state["living"] if g not in protect]
            if not cands:
                return
            keep = self.last_of_a_part()
            cands = [g for g in cands if g not in keep] or cands
            counts = self.niche_counts()
            fam = self.family_counts()
            big = max(fam, key=fam.get) if fam else None
            pool = []
            if big is not None and fam[big] > self.pop_max * self.FAMILY_CAP:
                pool = [g for g in cands if big in self.founder_roots(g) and counts[self.niche(g)] > 1]
            if not pool:
                crowd = max(counts[self.niche(g)] for g in cands)
                pool = [g for g in cands if counts[self.niche(g)] == crowd]
            self.archive(min(pool, key=self.selection))
