"""The dream desk (7 Dec): the Pi's private page holds dreams, and Ben's vote decides each one.

The Mac makes dreams and sends them (send_dreams below, `python -m sonic_bin.dreaming send-dreams`);
the Pi's page (evo/clip_server.py, http://raspberrypi.local:8770/) plays them and takes a vote and an
optional comment on each:

  +  it becomes a founder: written into the nursery's founders folder, which the breeder reads each
     time it adds fresh blood. A synth dream rides on the fittest living organism as its bed (its
     [synth] gene, evo/synth_gene.py); a donor dream is built from its donors (founder.build). The
     comment goes into the founder's `about`.
  -  it is dropped: off the page for good (its audio deleted, the decision kept).

A vote can be changed or taken back for GRACE_MIN minutes; then settle() makes it final.

On the Pi, under [dreams] page (config.toml):
  <id>.mp3            what the page plays
  <id>.json           the dream (its spec, words, temperature, mechanism, donors): never served
  votes/<id>.json     a vote in its grace: {"v": 1 | -1 | 0, "comment", "t"}
  decided.json        {id: {"v", "comment", "t", "founder" | None, "what"}}: final, newest kept
"""
from __future__ import annotations

import copy
import json
import re
import threading
import time
from pathlib import Path

GRACE_MIN = 1.0
ID = re.compile(r"d\d{8}_\d{2}")                # d<MMDDHHMM>_<nn>: one dream sent from the Mac
_lock = threading.Lock()


def _read(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.part")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False))
    tmp.replace(p)                                # whole: a reader never sees half


def what(d: dict) -> str:
    """A few words on what a dream is, shown once it has a vote."""
    if (d.get("spec") or {}).get("kind") == "synth":
        return f"synth dream: {d.get('mechanism', '?').replace('_', ' ')}"
    return f"donor dream ({d.get('dreamer', 'bank')} dreamer)"


def listing(page: Path) -> dict:
    """What the page shows: the dreams still open (oldest first, with any vote in its grace) and the
    last 30 decided. Nothing about an open dream says what it is."""
    decided = _read(page / "decided.json", {})
    out = []
    for f in sorted(page.glob("d*.json"), key=lambda p: p.name):
        did = f.stem
        if not ID.fullmatch(did) or did in decided or not (page / f"{did}.mp3").exists():
            continue
        d = _read(f, {})
        v = _read(page / "votes" / f"{did}.json", None)
        out.append({"id": did, "seconds": d.get("seconds"), "vote": v and v.get("v"),
                    "comment": (v or {}).get("comment", ""), "t": (v or {}).get("t")})
    recent = sorted(({"id": k, **x} for k, x in decided.items()), key=lambda x: x.get("t", 0), reverse=True)[:30]
    return {"open": out, "decided": recent, "grace_min": GRACE_MIN}


def vote(page: Path, did: str, v: int, comment: str = "") -> dict:
    """Save a vote in its grace. Raises KeyError for no such open dream, PermissionError once decided."""
    if not ID.fullmatch(did) or v not in (-1, 0, 1):
        raise ValueError("a dream id and a vote of 1, -1 or 0")
    with _lock:
        if did in _read(page / "decided.json", {}):
            raise PermissionError("already decided")
        if not (page / f"{did}.json").exists():
            raise KeyError(did)
        row = {"v": int(v), "comment": " ".join(str(comment or "").split())[:500], "t": int(time.time() * 1000)}
        _write(page / "votes" / f"{did}.json", row)
    return row


def best_host(root: Path) -> dict:
    """The fittest living organism of the nursery's population (read only)."""
    from ..evo import genome as G
    from ..evo.population import Population
    pop = Population(root)
    living = [g for g in pop.state["living"] if (root / "genomes" / f"{g}.toml").exists()]
    if not living:
        raise RuntimeError("no living organism to host a synth dream")
    return G.load(root / "genomes" / f"{max(living, key=pop.fitness)}.toml")


def founder_for(d: dict, did: str, comment: str, root: Path, find=None) -> dict:
    """The founder genome a + makes."""
    from . import founder as F
    fid = f"dream_{did[1:]}"
    note = f" Ben: {comment}" if comment else ""
    if (d.get("spec") or {}).get("kind") == "synth":
        g = F.synth_founder(d, fid, best_host(root) if find is None else find(None))
    else:
        if find is None:
            from ..evo.view import find_genome

            def find(gid):
                return find_genome(gid, roots=[root])
        g = F.build(d, d.get("name", did), find)
        g["id"] = fid
    g["about"] = (g.get("about", "") + note)[:400]
    return g


def settle(page: Path, root: Path, grace_s: float = 60.0 * GRACE_MIN, now: float | None = None, find=None) -> list:
    """Make final every vote that has stood its grace: + a founder in root/founders, - dropped,
    0 (taken back) forgotten. Returns [(id, v, founder id or None)]."""
    from ..evo import genome as G
    now = time.time() if now is None else now
    done = []
    with _lock:
        decided = _read(page / "decided.json", {})
        for vf in sorted((page / "votes").glob("d*.json")):
            did, v = vf.stem, _read(vf, None)
            if not v or did in decided or now - v.get("t", 0) / 1000.0 < grace_s:
                continue
            if v["v"] == 0:
                vf.unlink(missing_ok=True)
                continue
            d = _read(page / f"{did}.json", None)
            if d is None:
                vf.unlink(missing_ok=True)
                continue
            fid = None
            if v["v"] == 1:
                try:
                    g = founder_for(d, did, v.get("comment", ""), root, find)
                except Exception as e:                # a dream that can't be made a founder: say so, keep the vote
                    print(f"dream {did}: no founder ({type(e).__name__}: {e})", flush=True)
                    continue
                fid = g["id"]
                (root / "founders").mkdir(parents=True, exist_ok=True)
                G.save(g, root / "founders" / f"{fid}.toml")
            else:
                (page / f"{did}.mp3").unlink(missing_ok=True)
            decided[did] = {"v": v["v"], "comment": v.get("comment", ""), "t": v.get("t"), "founder": fid,
                            "what": what(d)}
            _write(page / "decided.json", decided)
            vf.unlink(missing_ok=True)
            done.append((did, v["v"], fid))
    return done


# ---------- the Mac side: send dreams to the Pi ----------

def _mp3(wav: Path, out: Path) -> None:
    import subprocess
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-codec:a", "libmp3lame", "-q:a", "2",
                    str(out)], check=True, timeout=120)


def package(folders: list, out: Path, stamp: str | None = None) -> list[Path]:
    """Dream folders as the page wants them, in `out`: each levelled like a blind set (blind.make:
    -18 LUFS by gain, spiky ones quieter), an MP3 and its dream. Returns the ids' json files."""
    import tempfile
    from .blind import make
    stamp = stamp or time.strftime("%m%d%H%M")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        lev = make([str(f) for f in folders], tmp, seed=int(stamp))     # shuffled, levelled, checked
        key = _read(Path(lev) / "key.json", {})["clips"]
        paths = []
        for c in key:
            src = json.loads((Path(c["folder"]) if Path(c["folder"]).is_absolute() else _root() / c["folder"])
                             .joinpath("dream.json").read_text())
            did = f"d{stamp}_{c['clip']}"
            _mp3(Path(lev) / c["file"], out / f"{did}.mp3")
            keep = {k: src.get(k) for k in ("temperature", "mechanism", "text", "spec", "dreamer", "name") if k in src}
            keep["render"] = {"donors": (src.get("render") or {}).get("donors", {})}
            keep.update(seconds=c["seconds"], folder=c["folder"])
            _write(out / f"{did}.json", keep)
            paths.append(out / f"{did}.json")
    return paths


def _root() -> Path:
    return Path(__file__).resolve().parents[2]


def page_path() -> str:
    """Where the Pi's dream page keeps its dreams and decided.json, from its repo ([dreams] page)."""
    from ..config import load
    return load().get("dreams", {}).get("page", "renders/dreams-page")


def send_dreams(folders: list, stamp: str | None = None) -> str:
    """Package dream folders and copy them to the Pi's dream page ([dreams] page): the MP3 first, then
    its dream, each under a temporary name moved into place, so the page never lists half of one."""
    import subprocess
    import tempfile
    from ..tools.pi_sync import Failed, _q, _ssh, _where
    host, repo, _pop, _local = _where()
    dest = f"{repo.rstrip('/')}/{page_path()}"
    with tempfile.TemporaryDirectory() as tmp:
        js = package(folders, Path(tmp), stamp)
        sent = []
        for j in js:
            for p in (j.with_suffix(".mp3"), j):
                part = f"{dest}/.{p.name}.sending"
                try:
                    r = _ssh(host, f"mkdir -p {_q(dest)} && cat > {_q(part)} && mv {_q(part)} {_q(dest + '/' + p.name)}",
                             p.read_bytes())
                except (Failed, subprocess.SubprocessError, OSError) as e:
                    return f"stopped after {len(sent)} of {len(js)}: the Pi wasn't reached ({e})"
                if r.returncode != 0:
                    return f"stopped after {len(sent)} of {len(js)}: the Pi said {r.stderr.decode(errors='replace').strip()}"
            sent.append(j.stem)
    return f"sent {len(sent)} dream(s) to {host}:{dest}: {', '.join(sent)}"
