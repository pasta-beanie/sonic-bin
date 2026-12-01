#!/usr/bin/env python3
"""sonic-bin — the single launch command:  python run.py   (python3 run.py on macOS)

On first run this creates a private environment (.venv) next to this file and
installs the dependencies into it; after that it always runs inside it.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
VPY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def in_venv() -> bool:
    return Path(sys.prefix).resolve() == VENV.resolve()


def bootstrap():
    if sys.version_info < (3, 11):
        sys.exit(f"sonic-bin needs Python 3.11 or newer (this is {sys.version.split()[0]}).")
    if not VPY.exists():
        print("first run: setting up sonic-bin's environment (one minute)...")
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
        subprocess.check_call([str(VPY), "-m", "pip", "install", "-q", "--upgrade", "pip"])
        subprocess.check_call([str(VPY), "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")])
    args = [str(VPY), str(Path(__file__).resolve()), *sys.argv[1:]]
    if os.name == "nt":
        sys.exit(subprocess.call(args))
    os.execv(str(VPY), args)


if __name__ == "__main__":
    if not in_venv():
        bootstrap()
    sys.path.insert(0, str(ROOT))
    from sonic_bin.app import run
    sys.exit(run(sys.argv[1:]))
