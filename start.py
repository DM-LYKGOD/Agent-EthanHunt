"""One-command installer and launcher for Agent EthanHunt UI."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MARKER = VENV / ".agent-hunt-installed"


def run(command: list[str]) -> None:
    subprocess.run(command, cwd=ROOT, check=True)


def install_key() -> str:
    pyproject = (ROOT / "pyproject.toml").read_bytes()
    return hashlib.sha256(pyproject + sys.version.encode()).hexdigest()


def ensure_installed() -> None:
    if not PYTHON.exists():
        run([sys.executable, "-m", "venv", str(VENV)])

    key = install_key()
    if not MARKER.exists() or MARKER.read_text(encoding="utf-8") != key:
        run([str(PYTHON), "-m", "pip", "install", "--upgrade", "pip"])
        run([str(PYTHON), "-m", "pip", "install", "-e", ".[claude,agent-frameworks]"])
        MARKER.write_text(key, encoding="utf-8")


def main() -> None:
    ensure_installed()
    run([str(PYTHON), "-m", "agent_hunt", "ui", *sys.argv[1:]])


if __name__ == "__main__":
    main()
