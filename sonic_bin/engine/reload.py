"""Hot reload: watch the playing piece's file; when it changes, load it, give it
a silent practice run from the current bar, and only if that is clean, send it
to the engine to swap in on the next bar line. On any failure the previous
version keeps playing and the error is reported."""
from __future__ import annotations

import importlib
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

    def _reload_generators(self) -> list[str]:
        """Re-import any generator module whose file changed; returns their names."""
        now = self._gen_stats()
        changed = [k for k, v in now.items() if self.gen_mtimes.get(k) != v and k != "__init__"]
        self.gen_mtimes = now
        for name in changed:
            mod = sys.modules.get(f"sonic_bin.generators.{name}")
            if mod is not None:
                importlib.reload(mod)        # pieces holding the module see the new functions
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
        try:
            gens = self._reload_generators()
        except BaseException as ex:
            self.error = f"generators: {short_error(ex)} — still playing the previous version"
            log.error("generator reload failed:\n%s", "".join(traceback.format_exception(ex)))
            return None
        if (m == self.mtime or m == 0.0) and not gens:
            return None
        self.mtime = m
        name = self.path.stem
        if gens:
            log.info("generator(s) changed: %s", ", ".join(gens))
        try:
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
        import gc
        gc.freeze()
        self.error = None
        self.notice = f"reloaded {name}; swaps in on the next bar"
        import time
        self.notice_t = time.time()
        log.info("reloaded %s (live bar %d)", name, engine.cur_bar)
        return inst
