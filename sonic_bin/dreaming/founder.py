"""A dream Ben voted + becomes a founder: one ambient genome the nursery can breed from.

A dream is four donor organisms in the ambient world plus settings; a founder is one genome. So the
founder takes each component's genes from the organism that played it in the dream (the tuning, room
and weather from the drone's), then lays on the dream's settings that have a gene to live in:

  gains_db          each component's level (dB on top of its gene)
  mode              tuning.mode
  bright            pad.bright (added)
  bed               texture.field and field_level: the dream's recording becomes the organism's own
  space             reverb_seconds -> space.reverb_s, delay_feedback -> space.feedback

The world's own settings (throb, ceiling, bell, wash) have no gene: the ambient world plays them for
every organism, so they are listed in the founder's `about` as what the dream also had.

Founders are written to evo/founders/ (in git, next to the hand-made ones). That alone changes nothing
on the Pi, which seeded its population once and since reads its own founders folder; `send()` copies
them there (python -m sonic_bin.dreaming send-founders), only when Ben says so. There the breeder's
fresh blood picks the founder with the fewest descendants first, so a new one is bred from soon,
pre-listened and kept only if it holds its own. Breeding never stops for it.
"""
from __future__ import annotations

import copy
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FOUNDERS = ROOT / "evo" / "founders"
ROLES = ("drone", "pad", "texture", "accents")
WORLD_ONLY = ("throb", "ceiling", "bell", "stretch", "swell_s", "depth", "chord_s")


def founder_id(run_name: str, temp: float) -> str:
    stamp = re.sub(r"[^0-9]", "", run_name.split("_")[0])[4:12]        # MMDDHHMM of the run
    return f"dream_{stamp}_t{int(round(temp * 10))}"


def build(dream: dict, run_name: str, find=None) -> dict:
    """The founder genome for one dream (validated). find(id) -> genome; default: evo/'s find_genome."""
    from ..evo import genome as G
    if find is None:
        from ..evo.view import find_genome as find
    donors = dream["render"]["donors"]
    spec = dream["spec"]
    s = spec.get("settings") or {}
    g = copy.deepcopy(find(donors["drone"]))
    for role in ROLES:
        g[role] = copy.deepcopy(find(donors[role]).get(role, {}))
    gains = {**(s.get("gains_db") or {}), **(spec.get("gains_db") or {})}
    for role, db in gains.items():
        if role in ROLES and "level" in g[role]:
            g[role]["level"] = g[role]["level"] * 10 ** (float(db) / 20)
    if s.get("mode"):
        g.setdefault("tuning", {})["mode"] = s["mode"]
    if s.get("bright"):
        g["pad"]["bright"] = g["pad"].get("bright", 0.4) + float(s["bright"])
    if s.get("bed"):
        g["texture"]["field"], g["texture"]["field_level"] = s["bed"]["name"], float(s["bed"].get("level", 0.2))
    room = s.get("space") or {}
    if "reverb_seconds" in room:
        g.setdefault("space", {})["reverb_s"] = float(room["reverb_seconds"])
    if "delay_feedback" in room:
        g.setdefault("space", {})["feedback"] = float(room["delay_feedback"])
    world = [k for k in WORLD_ONLY if k in s]
    heard = [dream.get("readings", {}).get(m, m) for m in dream.get("misheard") or []]   # bank dreams: the readings
    first = ("misheard " + "; ".join(heard))[:140] if heard else dream["text"][:110]
    g.update(id=founder_id(run_name, dream["temperature"]), kind="ambient", family="dream",
             seed=int(spec.get("seed", g.get("seed", 1))),
             about=f"dream-born ({dream['temperature']} {dream['name']}): {first}"
                   + (f" [the dream also had the world's {', '.join(world)}]" if world else ""))
    for k in ("generation", "parents"):
        g.pop(k, None)
    g, _ = G.validate(g)
    return g


def write(g: dict, folder: Path = FOUNDERS) -> Path:
    from ..evo import genome as G
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{g['id']}.toml"
    G.save(g, p)
    return p


def make(run: dict, run_name: str, folder: Path = FOUNDERS, find=None) -> list[Path]:
    """Founders for every dream of a run voted +, written to evo/founders/ (re-running replaces them)."""
    out = []
    for d, v in zip(run["dreams"], run.get("votes") or []):
        if v == "+" and d.get("spec", {}).get("kind") != "synth":   # synth dreams: from_set() (they need a host)
            out.append(write(build(d, run_name, find), folder))
    return out


SYNTH_LEVEL = 0.3              # a synth dream's bed in its host (evo/synth_gene.py): heard, not on top


def best_host() -> str:
    """The id of the fittest living organism in the home population (the Mac's pulled copy of the Pi's)."""
    from ..evo.population import Population
    from ..evo.view import home
    pop = Population(home())
    if not pop.state["living"]:
        raise SystemExit(f"no living organism in {home()} to host a synth dream")
    return max(pop.state["living"], key=pop.fitness)


def synth_founder(dream: dict, fid: str, host: dict, level: float = SYNTH_LEVEL) -> dict:
    """A synth dream as a founder: the host organism's genes, with the dream's recipe as its [synth] bed."""
    from ..evo import genome as G
    g = copy.deepcopy(host)
    for k in ("generation", "parents"):
        g.pop(k, None)
    g.update(id=fid, kind="ambient", family="dream", synth={"level": level, "spec": copy.deepcopy(dream["spec"])},
             about=f"dream-born synth ({dream.get('temperature')} {dream.get('mechanism', '?')}) over "
                   f"{host.get('id', '?')}: {dream.get('text', '')[:110]}")
    return G.validate(g)[0]


def from_set(set_folder: Path, folder: Path = FOUNDERS, host_id: str | None = None, find=None) -> list[Path]:
    """Founders for every clip of a blind listening set that Ben voted + (its votes.json or VOTES.md):
    a synth dream rides on a host organism (host_id, default the fittest living one); a baseline,
    a donor dream, is built from its donors as before. Writes to evo/founders/ only: nothing is sent."""
    import json
    from .vote_page import load_votes
    if find is None:
        from ..evo.view import find_genome as find
    set_folder = Path(set_folder)
    key = json.loads((set_folder / "key.json").read_text())
    votes = load_votes(set_folder)
    stamp = re.sub(r"[^0-9]", "", set_folder.name)[4:8] or "0000"
    out, host = [], None
    for c in key["clips"]:
        if votes.get(c["clip"], {}).get("vote") != "+":
            continue
        d = json.loads((ROOT / c["folder"] / "dream.json").read_text())
        fid = f"dream_{stamp}_set{c['clip']}"
        if d.get("spec", {}).get("kind") == "synth":
            host = host or find(host_id or best_host())
            g = synth_founder(d, fid, host)
        else:
            g = build(d, Path(c["folder"]).name, find)
            g["id"] = fid
        comment = votes[c["clip"]].get("comment", "")
        if comment:                                   # Ben's words go with it (as on the Pi's dream page)
            g["about"] = (g.get("about", "") + f" Ben: {comment}")[:400]
        out.append(write(g, folder))
    return out


def send(paths: list[Path]) -> str:
    """Copy dream founders into the Pi's population founders folder (config.toml [nursery]): each file
    under a temporary name, then moved into place whole, so the breeder never reads half of one.
    Nothing on the Pi is stopped, deleted or overwritten except a dream founder of the same id."""
    from ..tools.pi_sync import Failed, _q, _ssh, _where
    host, _repo, pop, _local = _where()
    dest = f"{pop.rstrip('/')}/founders"
    sent = []
    for p in paths:
        if not p.name.startswith("dream_"):
            raise ValueError(f"only dream founders are sent, not {p.name}")
        tmp = f"{dest}/.{p.name}.sending"
        try:
            r = _ssh(host, f"mkdir -p {_q(dest)} && cat > {_q(tmp)} && mv {_q(tmp)} {_q(dest + '/' + p.name)}",
                     p.read_bytes())
        except (Failed, subprocess.SubprocessError, OSError) as e:
            return f"stopped after {len(sent)} of {len(paths)}: the Pi wasn't reached ({e})"
        if r.returncode != 0:
            return f"stopped after {len(sent)} of {len(paths)}: the Pi said {r.stderr.decode(errors='replace').strip()}"
        sent.append(p.name)
    return f"sent {len(sent)} dream founder(s) to {host}:{dest}: {', '.join(sent)}"
