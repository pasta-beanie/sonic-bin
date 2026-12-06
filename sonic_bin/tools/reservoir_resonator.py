"""Reservoir resonator: an offline audio effect that rings a sound through an echo state network.

The input is fed, sample by sample, into a small random recurrent network of tanh neurons (an echo
state network, the "reservoir"). Each neuron leaks: its state moves only part of the way (the leak
rate) towards its new value each sample, so the network behaves like a bank of coupled, slightly
nonlinear resonators. A random fixed readout (two weighted sums of the neuron states, one per
channel) is the wet sound. Nothing is trained: the colour comes from the random wiring alone.

The one main control is the spectral radius (rho): how strongly the network feeds back on itself.
    below 1    the ringing dies away: a resonant body that colours the input
    near 1     long, sustained ringing at the edge of stability
    above 1    the network keeps going on its own: self-oscillation and chaotic drift over the input

Every render is finished by safe_render (the same 25 Hz high-pass, loudness target and true-peak
limiter as every other sonic-bin render), so versions at different rho are loudness-matched and
peak-safe. Standalone: it doesn't touch the nursery, the breeder or the engine.

    python -m sonic_bin.tools.reservoir_resonator <input.wav> [--rho 0.5 1.0 1.3] [--leak 0.08]
        [--neurons 150] [--density 0.1] [--drive 1.0] [--mix 0.7] [--seed 1] [--out renders/reservoir]

Writes <out>/<input name>_rho<r>.wav for each rho. A non-WAV input (mp3 etc.) is decoded with
ffmpeg if it is installed. Uses numba when it's there (a few seconds per minute of audio); without
it the plain numpy loop works but is much slower.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

try:
    from numba import njit
    HAVE_NUMBA = True
except ImportError:                                     # the plain loop below still works, slowly
    HAVE_NUMBA = False

    def njit(*a, **k):
        return (lambda f: f) if not a or not callable(a[0]) else a[0]

DEFAULT_RHOS = (0.5, 1.0, 1.3)
DEFAULT_OUT = Path("renders/reservoir")


# ---------------------------------------------------------------- the network

def build_reservoir(n: int = 150, density: float = 0.1, rho: float = 1.0, n_in: int = 2,
                    n_out: int = 2, seed: int = 1) -> dict:
    """A random sparse reservoir scaled to spectral radius rho, its input weights, a small bias and a
    random fixed readout. Stored as CSR (indptr, indices, values) for the per-sample loop. The same
    seed gives the same wiring at every rho: only the feedback strength changes between versions."""
    rng = np.random.default_rng(seed)
    mask = rng.random((n, n)) < density
    W = np.where(mask, rng.standard_normal((n, n)), 0.0)
    radius = float(np.max(np.abs(np.linalg.eigvals(W))))
    W *= rho / max(radius, 1e-12)
    w_in = rng.uniform(-1.0, 1.0, (n, n_in))
    bias = rng.uniform(-0.2, 0.2, n)                    # breaks the tanh's symmetry: even harmonics too
    w_out = rng.standard_normal((n_out, n)) / np.sqrt(n)
    rows, cols = np.nonzero(W)
    indptr = np.concatenate([[0], np.cumsum(np.bincount(rows, minlength=n))]).astype(np.int64)
    return {"indptr": indptr, "indices": cols.astype(np.int64), "values": W[rows, cols].astype(np.float64),
            "w_in": w_in, "bias": bias, "w_out": w_out, "n": n, "rho": rho}


@njit(cache=True, fastmath=True)
def _run(u, indptr, indices, values, w_in, bias, w_out, leak):
    """x <- (1 - leak) x + leak tanh(W x + W_in u + b), y = W_out x, one sample at a time."""
    n_samples, n_in = u.shape
    n = bias.shape[0]
    n_out = w_out.shape[0]
    x = np.zeros(n)
    pre = np.zeros(n)
    y = np.zeros((n_samples, n_out))
    for t in range(n_samples):
        for i in range(n):
            acc = bias[i]
            for k in range(indptr[i], indptr[i + 1]):
                acc += values[k] * x[indices[k]]
            for j in range(n_in):
                acc += w_in[i, j] * u[t, j]
            pre[i] = acc
        for i in range(n):
            x[i] = (1.0 - leak) * x[i] + leak * np.tanh(pre[i])
        for o in range(n_out):
            acc = 0.0
            for i in range(n):
                acc += w_out[o, i] * x[i]
            y[t, o] = acc
    return y


def resonate(x: np.ndarray, sr: int, rho: float = 1.0, leak: float = 0.08, neurons: int = 150,
             density: float = 0.1, drive: float = 1.0, mix: float = 0.7, seed: int = 1) -> np.ndarray:
    """The effect, unfinished (no loudness or peak handling yet): stereo in, stereo out.
    drive: input level into the network (higher pushes the tanh into saturation).
    mix: 0 = dry only, 1 = wet only; the wet is first matched to the dry's RMS so mix means what it says."""
    x = np.asarray(x, np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    r = build_reservoir(neurons, density, rho, n_in=x.shape[1], n_out=x.shape[1], seed=seed)
    level = np.sqrt(np.mean(x ** 2)) + 1e-12
    u = np.ascontiguousarray(x / level * 0.25 * drive)  # about -12 dB RMS into the network, times drive
    wet = _run(u, r["indptr"], r["indices"], r["values"], r["w_in"], r["bias"], r["w_out"], float(leak))
    sos = signal.butter(2, 20.0, "highpass", fs=sr, output="sos")
    wet = signal.sosfilt(sos, wet - wet.mean(axis=0), axis=0)   # the bias leaves a DC offset
    wet *= level / (np.sqrt(np.mean(wet ** 2)) + 1e-12)
    return (1.0 - mix) * x + mix * wet


# ---------------------------------------------------------------- files

def read_audio(path: Path) -> tuple[np.ndarray, int]:
    """A WAV as float64 stereo; anything else through ffmpeg (48 kHz)."""
    path = Path(path)
    if path.suffix.lower() != ".wav":
        if not shutil.which("ffmpeg"):
            raise SystemExit(f"{path.name}: not a WAV, and ffmpeg isn't installed to decode it")
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d) / "in.wav"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), "-ar", "48000",
                            "-c:a", "pcm_f32le", str(tmp)], check=True)
            return read_audio(tmp)
    sr, x = wavfile.read(str(path))
    if x.dtype.kind == "i":
        x = x.astype(np.float64) / float(np.iinfo(x.dtype).max + 1)
    elif x.dtype.kind == "u":
        x = (x.astype(np.float64) - 128.0) / 128.0
    x = np.asarray(x, np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    return x[:, :2], int(sr)


def _slug(name: str) -> str:
    keep = "".join(c.lower() if c.isalnum() else "_" for c in name)
    return "_".join(p for p in keep.split("_") if p)[:48] or "input"


def render_versions(src: Path, rhos=DEFAULT_RHOS, out: Path = DEFAULT_OUT, name: str | None = None,
                    **kw) -> list[dict]:
    """One finished, checked WAV per rho. Returns each file's path and safety numbers."""
    from .safe_render import write
    x, sr = read_audio(src)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    stem = name or _slug(Path(src).stem)
    results = []
    for rho in rhos:
        t0 = time.time()
        y = resonate(x, sr, rho=rho, **kw)
        path = out / f"{stem}_rho{rho:g}.wav"
        c = write(path, y, sr)
        results.append({"rho": rho, "path": str(path), "seconds": round(time.time() - t0, 1), **c})
        print(f"rho {rho:g}: {path}  {c['lufs']} LUFS, true peak {c['true_peak_db']} dBTP, "
              f"limiter max {c['limiter']['gr_max_db']} dB  ({results[-1]['seconds']} s)")
    return results


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Ring a sound through a random echo state network.")
    p.add_argument("input", type=Path, help="the sound to process (.wav; other formats need ffmpeg)")
    p.add_argument("--rho", type=float, nargs="+", default=list(DEFAULT_RHOS),
                   help="spectral radius, the main control; one file per value (default 0.5 1.0 1.3)")
    p.add_argument("--leak", type=float, default=0.08,
                   help="leak rate 0-1: lower is darker and slower (the resonances sit lower)")
    p.add_argument("--neurons", type=int, default=150)
    p.add_argument("--density", type=float, default=0.1, help="share of possible connections that exist")
    p.add_argument("--drive", type=float, default=1.0, help="input level into the network")
    p.add_argument("--mix", type=float, default=0.7, help="0 dry .. 1 wet")
    p.add_argument("--seed", type=int, default=1, help="the network's wiring")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--name", help="output file name stem (default: from the input's name)")
    a = p.parse_args(argv)
    if not HAVE_NUMBA:
        print("numba isn't installed: using the plain loop (slow)", file=sys.stderr)
    render_versions(a.input, a.rho, a.out, a.name, leak=a.leak, neurons=a.neurons, density=a.density,
                    drive=a.drive, mix=a.mix, seed=a.seed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
