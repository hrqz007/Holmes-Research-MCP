"""Separate experiment target for Kimi Work's PATH Python. No options or shell interpretation."""

import subprocess
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 1 or not sys.flags.isolated or not sys.flags.no_site:
        raise SystemExit(2)
    root = Path(__file__).resolve().parents[1]
    python = root / ".venv" / "Scripts" / "python.exe"
    return subprocess.run(
        [str(python), "-I", "-m", "holmes_research_mcp", "--profile", "kimiworklab"],
        cwd=root,
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
