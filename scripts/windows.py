"""Independent double-click installer using uv. Does not invoke or configure PowerShell."""

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv"
EXE = ENV / "Scripts/python.exe"
MARK = ENV / ".hrm-managed"


def check():
    if not os.path.lexists(ENV):
        return
    if ENV.resolve() != ENV or ENV.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise SystemExit("Refusing a linked environment")
    if not MARK.is_file() or MARK.is_symlink() or Path(MARK.read_text(encoding="utf-8")) != ROOT:
        raise SystemExit("Unknown runtime, choose a clean installation directory")


def run(*argv):
    subprocess.run(
        argv,
        cwd=ROOT,
        check=True,
        shell=False,
        env=dict(
            {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"},
            UV_PROJECT_ENVIRONMENT=str(ENV),
        ),
    )


def main(action):
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    check()
    if action == "install":
        uv = shutil.which(os.environ.get("HRM_UV", "uv.exe"))
        if not uv:
            raise SystemExit("uv.exe not found")
        run(
            uv,
            "sync",
            "--frozen",
            "--managed-python",
            "--python",
            "3.12",
            "--link-mode",
            "copy",
            "--no-dev",
        )
        MARK.write_text(str(ROOT), encoding="utf-8")
        run(EXE, "-I", "-c", "import tkinter,win32crypt,mcp,holmes_research_mcp")
        run(EXE, "-I", "-m", "holmes_research_mcp", "init")
        run(EXE, "-I", "-m", "holmes_research_mcp", "client", "install", "all", "--apply")
    elif action == "uninstall" and ENV.exists():
        run(EXE, "-I", "-m", "holmes_research_mcp", "check-detached")
        run(EXE, "-I", "-m", "holmes_research_mcp", "client", "uninstall", "all", "--apply")
        check()
        if sys.executable.lower().startswith(str(ENV).lower()) or ENV.resolve().parent != ROOT:
            raise SystemExit("Runtime is in use or path changed")
        for item in ENV.rglob("*"):
            if item.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise SystemExit("Unexpected link in runtime")
        shutil.rmtree(ENV)
    print("HRM", action, "OK", ROOT)


if __name__ == "__main__":
    if sys.argv[1:] not in (["install"], ["uninstall"]):
        raise SystemExit("install or uninstall only")
    main(sys.argv[1])
