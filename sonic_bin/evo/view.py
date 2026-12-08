"""The population, read (6 Dec): everything that plays or shows organisms reads it through here.
The breeder (population.py) is its only writer and uses the same rules.

  home()                where the population lives: config.toml [nursery] root (evo/styles/ambient)
  genome_path(root, id) an organism's file: living, bookmarked, archived or a founder, in that order
  find_genome(id)       an organism by id anywhere under evo/ (the home population first)
  PopulationView(root)  one population as the player sees it: its state and family tree (re-read
                        only when they change), its genomes, how fit each organism is (population.score,
                        the breeder's own rule), who is likelier to play next, and whether two
                        organisms play a part the same way (same_part)
"""
from __future__ import annotations

import json
import logging
import os
import time
import tomllib
from pathlib import Path

import numpy as np

from ..config import ROOT
from . import genome as G
from .population import EVO, FOLDERS, genome_path, read_json, score  # noqa: F401

log = logging.getLogger("sonic-bin")

NEAR = 0.05                 # a part this close to another (mean gene difference) sounds the same: no change


def home() -> Path:
    """The population every world plays from and the Pi breeds (config.toml [nursery] root)."""
    from ..config import population_root
    return population_root()


def find_genome(gid: str, roots=None) -> dict:
    """An organism by id (unvalidated): in the home population, evo/, then the other populations
    (evo/styles/*). Raises FileNotFoundError."""
    if roots is None:
        h = home()
        roots = [h, EVO] + [r for r in sorted((EVO / "styles").glob("*")) if r.resolve() != h.resolve()]
    for root in roots:
        p = genome_path(root, gid)
        if p is not None:
            with open(p, "rb") as f:
                return tomllib.load(f)
    raise FileNotFoundError(f"no organism {gid!r} under evo/")


def likelier(living, lin: dict, st: dict) -> np.ndarray:
    """Each organism's chance to be chosen: fitter and liked ones likelier (the breeder's fitness),
    the taste model's guess counting as far as it has earned (its weight), and, when votes are
    weather (evo/nutrients.py, written by the breeder), the well fed x up to 2, the hungry x down to
    0.5. Sums to 1."""
    pred = (st.get("taste") or {}).get("pred", {})
    tw = (st.get("taste") or {}).get("weight", 0.0)
    fed = (st.get("nutrients") or {}).get("chance") or {}
    w = np.array([((score(lin.get(g), st, g) * (1 + tw * (pred.get(g, 0.5) - 0.5))) ** 2 + 1e-6) * fed.get(g, 1.0)
                  for g in living])
    return w / w.sum()


def part_key(g: dict, role: str) -> str:
    """What a node of this role would play, as text: two organisms with the same key sound the same
    in that role (the drone's also carries the tuning)."""
    part = {role: g.get(role, {})}
    if role == "drone":
        part["tuning"] = g.get("tuning", {})
    return json.dumps(part, sort_keys=True, default=str)


def same_part(a: dict | None, b: dict | None, role: str) -> bool:
    """Do these two organisms play this part the same way: the same genes, or nearly (NEAR; the
    drone's key counts too)?"""
    if a is None or b is None:
        return False
    if part_key(a, role) == part_key(b, role):
        return True
    d = G.part_distance(a, b, role)
    if role == "drone":
        d = max(d, G.part_distance(a, b, "tuning"))
    return d < NEAR


class PopulationView:
    """One population, read: cheap enough to ask every poll (files are re-read when they change,
    at most once a second; a genome is read once, as its genes never change under an id)."""

    def __init__(self, root):
        self.root = Path(root)
        self._files: dict = {}
        self._genomes: dict = {}

    def _cached(self, name: str, default):
        now = time.time()
        hit = self._files.get(name)
        if hit and now - hit[0] < 1.0:
            return hit[2]
        try:
            m = os.stat(self.root / name).st_mtime_ns
        except OSError:
            return default
        if hit and hit[1] == m:
            self._files[name] = (now, m, hit[2])
            return hit[2]
        val = read_json(self.root / name, default)
        self._files[name] = (now, m, val)
        return val

    def state(self) -> dict:
        return self._cached("state.json", {})

    def lineage(self) -> dict:
        return self._cached("lineage.json", {})

    def living(self, exclude=()) -> list:
        """The living and healthy, in the breeder's order; never one Ben kicked out on the habitat
        page (evo/notes.py), even before the breeder (maybe the Pi's) has retired it."""
        from .notes import kicked
        st = self.state()
        out = kicked(self.root)
        return [g for g in st.get("living", []) if g not in st.get("unhealthy", []) and g not in exclude
                and g not in out]

    def has(self, gid: str) -> bool:
        return genome_path(self.root, gid) is not None

    def genome(self, gid: str) -> dict | None:
        """The organism's genome, validated; None if it isn't here or doesn't validate."""
        if gid not in self._genomes:
            p = genome_path(self.root, gid)
            g = None
            if p is not None:
                try:
                    g = G.validate(G.load(p))[0]
                except G.GenomeError as ex:
                    log.error("genome %s failed validation: %s", gid, ex)
            if g is None:
                return None                         # not cached: a newborn may arrive with the next pull
            self._genomes[gid] = g
        return self._genomes[gid]

    def fitness(self, gid: str) -> float:
        return score(self.lineage().get(gid), self.state(), gid)

    def likelier(self, gids) -> np.ndarray:
        return likelier(list(gids), self.lineage(), self.state())
