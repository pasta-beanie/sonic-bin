"""Hot reload: watch the playing piece's file; when it changes, load it, give it
a silent practice run from the current bar, and only if that is clean, send it
to the engine to swap in on the next bar line. On any failure the previous
version keeps playing and the error is reported.

Changed shared generators are loaded as separate candidate modules that only the
candidate piece sees. The running piece keeps the old ones until the practice run
passes; a rejected edit never touches what is playing."""
from __future__ import annotations

import contextlib
import importlib.util
import logging
import os
import sys
import traceback
from pathlib import Path

from .audio import Engine
from .piece import PIECES_DIR, PieceInstance

log = logging.getLogger("sonic-bin")

PRACTICE_BARS = 2
GENERATORS_DIR = PIECES_DIR.parent / "generators"
GEN_PKG = "sonic_bin.generators"


def _load_candidate(name: str):
    spec = importlib.util.spec_from_file_location(f"{GEN_PKG}.{name}", GENERATORS_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@contextlib.contextmanager
def _trying(cands: dict):
    """While the candidate piece is built and practised, imports of the changed generators
    get the candidates. Everything already running keeps the modules it holds."""
    pkg = importlib.import_module(GEN_PKG)
    saved = {n: (sys.modules.get(f"{GEN_PKG}.{n}"), getattr(pkg, n, None)) for n in cands}
    try:
        for n, m in cands.items():
            sys.modules[f"{GEN_PKG}.{n}"] = m
            setattr(pkg, n, m)
        yield
    finally:
        for n, (m, a) in saved.items():
            if m is not None:
                sys.modules[f"{GEN_PKG}.{n}"] = m
            else:
                sys.modules.pop(f"{GEN_PKG}.{n}", None)
            if a is not None:
                setattr(pkg, n, a)


def _commit(cands: dict):
    """The practice run passed: the old generator modules take the new definitions, so
    everything holding them (other pieces, organisms) plays the new code from now on."""
    for n, cand in cands.items():
        old = sys.modules.get(f"{GEN_PKG}.{n}")
        if old is not None and old is not cand:
            old.__dict__.update({k: v for k, v in cand.__dict__.items() if not (k.startswith("__") and k.endswith("__"))})


def short_error(exc: BaseException) -> str:
    """One readable line: 'SyntaxError line 12: invalid syntax' / 'NameError line 40: name x ...'."""
    if isinstance(exc, SyntaxError):
        return f"SyntaxError line {exc.lineno}: {exc.msg}"
    tb = traceback.extract_tb(exc.__traceback__)
    piece_frames = [f for f in tb if Path(f.filename).parent == PIECES_DIR]
    where = f" line {piece_frames[-1].lineno}" if piece_frames else ""
    return f"{type(exc).__name__}{where}: {exc}"


def practice(inst: PieceInstance, safety: dict, bar: int = 0, sec_idx: int = 0, sec_start_bar: int = 0):
    """Render a few bars silently, starting at `bar`. Returns an error string or None."""
    e = Engine(sr=inst.sr, max_block=4096, safety=safety, event_log_max=10_000)
    e.sec_idx, e.sec_start_bar = sec_idx, sec_start_bar
    e.commands.push("play", inst, bar)
    bar_len = inst.sr * 60.0 * inst.beats_per_bar / inst.bpm
    total = int(bar_len * PRACTICE_BARS) + 1
    done = 0
    while done < total:
        n = min(4096, total - done)
        e.render(n)
        done += n
        if e.piece_error:
            last = e.piece_error.strip().splitlines()[-1]
            return f"crashes when played: {last}"
        if e.bus.muted:
            return f"safety mute in practice run: {e.bus.mute_reason}"
    return None


class Reloader:
    def __init__(self, sr: int, safety: dict):
        self.sr = sr
        self.safety = safety
        self.path: Path | None = None
        self.mtime = 0.0
        self.error: str | None = None     # last reload failure (shown until a good reload)
        self.notice: str = ""
        self.notice_t = 0.0

    def watch(self, piece_name: str):
        self.path = PIECES_DIR / f"{piece_name}.py"
        self.mtime = self._stat()
        self.gen_mtimes = self._gen_stats()
        self.error = None

    @staticmethod
    def _gen_stats() -> dict:
        out = {}
        for f in GENERATORS_DIR.glob("*.py"):
            try:
                out[f.stem] = os.stat(f).st_mtime_ns
            except OSError:
                pass
        return out

    def _changed_generators(self) -> list[str]:
        now = self._gen_stats()
        changed = [k for k, v in now.items() if self.gen_mtimes.get(k) != v and k != "__init__"]
        self.gen_mtimes = now
        return changed

    def _stat(self) -> float:
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return 0.0

    def poll(self, engine, seed: int):
        """Check for an edit. Returns a new PieceInstance to swap in, or None."""
        if self.path is None:
            return None
        m = self._stat()
        gens = self._changed_generators()
        if (m == self.mtime or m == 0.0) and not gens:
            return None
        self.mtime = m
        name = self.path.stem
        if gens:
            log.info("generator(s) changed: %s", ", ".join(gens))
        cands = {}
        try:
            cands = {g: _load_candidate(g) for g in gens}
            with _trying(cands):
                inst = PieceInstance(self.path, seed, self.sr, self.safety)
                bar = engine.cur_bar
                err = practice(PieceInstance(self.path, seed, self.sr, self.safety), self.safety,
                               bar, engine.sec_idx, engine.sec_start_bar)
        except BaseException as ex:      # SyntaxError, NameError at import, errors in setup()...
            err = short_error(ex)
            log.error("reload of %s failed:\n%s", name, "".join(traceback.format_exception(ex)))
            inst = None
        if err:
            self.error = f"{name}: {err} — still playing the previous version"
            log.error("reload of %s rejected: %s", name, err)
            return None
        _commit(cands)
        import gc
        gc.freeze()
        self.error = None
        self.notice = f"reloaded {name}; swaps in on the next bar"
        import time
        self.notice_t = time.time()
        log.info("reloaded %s (live bar %d)", name, engine.cur_bar)
        return inst
