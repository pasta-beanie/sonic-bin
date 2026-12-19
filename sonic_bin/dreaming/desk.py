"""The dream desk (7 Dec): the Pi's private page holds dreams, and Ben's vote decides each one.

The Mac makes dreams and sends them (send_dreams below, `python -m sonic_bin.dreaming send-dreams`);
the Pi's page (evo/pi_pages.py, http://raspberrypi.local:8770/) plays them and takes a vote and an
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

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

GRACE_MIN = 1.0
ID = re.compile(r"d\d{8}_\d{2}")                # d<MMDDHHMM>_<nn>: one dream sent from the Mac
_lock = threading.Lock()
_stuck: dict = {}                               # (page, id) -> why a + vote's founder keeps failing (shown on the page)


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
                    "comment": (v or {}).get("comment", ""), "t": (v or {}).get("t"),
                    "why": _stuck.get((page, did))})
    recent = sorted(({"id": k, **x} for k, x in decided.items()), key=lambda x: x.get("t", 0), reverse=True)[:30]
    return {"open": out, "decided": recent, "grace_min": GRACE_MIN}


def vote(page: Path, did: str, v: int, comment: str = "") -> dict:
    """Save a vote in its grace. Raises KeyError for no such open dream, PermissionError once decided
    or once the vote before it has stood its grace (settle() makes that one final). A + whose founder
    failed (_stuck) is still open, so it may change again."""
    if not ID.fullmatch(did) or v not in (-1, 0, 1):
        raise ValueError("a dream id and a vote of 1, -1 or 0")
    with _lock:
        if did in _read(page / "decided.json", {}):
            raise PermissionError("already decided")
        old = _read(page / "votes" / f"{did}.json", None)
        stuck = (page, did) in _stuck
        if old and old.get("v") and not stuck and time.time() - old.get("t", 0) / 1000.0 >= GRACE_MIN * 60:
            raise PermissionError("grace is over")
        if not (page / f"{did}.json").exists():
            raise KeyError(did)
        row = {"v": int(v), "comment": " ".join(str(comment or "").split())[:500], "t": int(time.time() * 1000)}
        _write(page / "votes" / f"{did}.json", row)
        _stuck.pop((page, did), None)                  # the vote changed: its old reason no longer holds
    return row


# --- its page (served among the Pi pages, evo/pi_pages.py) --------------------------------------
PAGE_HTML = Path(__file__).resolve().parents[2] / "deploy" / "dream_page.html"
MP3 = re.compile(r"/dreams/(d\d{8}_\d{2})\.mp3")


def same_site(h) -> bool:
    """A POST from the desk's own page only: its Origin (or, with no Origin, its Referer) names the
    host:port the request was sent to (its Host header). A browser sends Origin on every cross-site
    POST, so a page on another site cannot vote here; a request with neither is refused too."""
    host = (h.headers.get("Host") or "").lower()
    src = h.headers.get("Origin")
    if src is None:
        src = h.headers.get("Referer")
    if not host or not src:
        return False
    try:
        return urlsplit(src).netloc.lower() == host
    except ValueError:
        return False


def answer(h, method: str, path: str, page: Path) -> bool:
    """The dream desk's web addresses, answered on h (a web/pages.PageHandler); False if not its own:
      GET  /                   the page         GET  /dreams.json      listing()
      GET  /dreams/<id>.mp3    one dream        POST /vote             {"id", "v": 1 | -1 | 0, "comment"}
    A POST /vote not from this page's own host:port gets 403 and one line in the log."""
    from ..web.pages import LIMITS, Bad
    if method == "GET":
        if path in ("/", "/index.html"):
            h.reply(200, PAGE_HTML.read_bytes(), "text/html; charset=utf-8")
        elif path == "/dreams.json":
            h.reply_json(listing(page))
        elif m := MP3.fullmatch(path):
            f = page / f"{m.group(1)}.mp3"
            h.audio(f, "audio/mpeg") if f.exists() else h.reply(404)
        else:
            return False
        return True
    if method == "POST" and path == "/vote":
        if not same_site(h):
            shown = (h.headers.get("Origin") or h.headers.get("Referer") or "no origin")[:80]
            print(f"dream desk: vote refused, not from this page (origin {shown!r})", flush=True)
            h.refuse(Bad(403, "not from this page"))
            return True
        try:
            d = h.read_json(LIMITS["dream desk vote"])
            h.reply_json(vote(page, str(d["id"]), int(d["v"]), str(d.get("comment", ""))))
        except Bad as b:
            h.refuse(b)
        except PermissionError:
            h.refuse(Bad(409, "already decided: it stands"))
        except KeyError:
            h.refuse(Bad(404, "no such dream"))
        except (ValueError, TypeError, OverflowError):
            h.refuse(Bad(400, "a dream id and a vote of 1, -1 or 0"))
        return True
    return False


def settle(page: Path, root: Path, grace_s: float = 60.0 * GRACE_MIN, now: float | None = None, find=None) -> list:
    """Make final every vote that has stood its grace: + a founder in root/founders, - dropped,
    0 (taken back) forgotten. Returns [(id, v, founder id or None)]."""
    from ..evo import genome as G
    from .founder import founder_for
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
                    g = founder_for(d, f"dream_{did[1:]}", v.get("comment", ""), root, find)
                except Exception as e:                # a dream that can't be made a founder: say so, keep the vote
                    _stuck[(page, did)] = f"could not become a founder ({type(e).__name__}: {e}), trying again"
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
            _stuck.pop((page, did), None)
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
    from ..config import section
    return section("dreams")["page"]


def send_dreams(folders: list, stamp: str | None = None) -> str:
    """Package dream folders and copy them to the Pi's dream page ([dreams] page): the MP3 first, then
    its dream, each under a temporary name moved into place, so the page never lists half of one."""
    import tempfile
    from ..tools import pi_link
    pi = pi_link.link()
    dest = f"{pi.repo.rstrip('/')}/{page_path()}"
    with tempfile.TemporaryDirectory() as tmp:
        js = package(folders, Path(tmp), stamp)
        sent = []
        for j in js:
            try:
                for p in (j.with_suffix(".mp3"), j):
                    pi.put(dest, p.name, p.read_bytes())
            except (pi_link.Failed, OSError) as e:
                return f"stopped after {len(sent)} of {len(js)}: {e}"
            sent.append(j.stem)
    return f"sent {len(sent)} dream(s) to {pi.host}:{dest}: {', '.join(sent)}"
