"""Preview or bootstrap a Windows workstation. Never install a key or grant lab privileges."""

import argparse
import json
import os
import runpy
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def bootstrap():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--site", type=Path, help="Path to the trusted, private inventory outside the repository"
    )
    parser.add_argument(
        "--clients", nargs="+", choices=["minimax", "antigravity", "kimi"], default=[]
    )
    parser.add_argument(
        "--connect", action="store_true", help="Read-only checks on every listed machine"
    )
    parser.add_argument(
        "--apply", action="store_true", help="Install after reviewing the default preview"
    )
    parser.add_argument("--with-tests", action="store_true")
    parser.add_argument(
        "--upgrade",
        action="store_true",
        help="Refresh a managed runtime in place from the current checkout. Keep site and clients.",
    )
    args = parser.parse_args()
    if os.name != "nt":
        raise SystemExit("Windows only")
    if args.upgrade and (args.site is not None or args.clients):
        parser.error("--upgrade reuses the installed site and clients. Omit --site and --clients.")
    if args.clients and not args.connect:
        raise SystemExit("Client registration requires --connect")
    inventory = runpy.run_path(str(ROOT / "src/holmes_research_mcp/inventory.py"))
    version = runpy.run_path(str(ROOT / "src/holmes_research_mcp/__init__.py"))["__version__"]
    src = args.site.absolute() if args.site else inventory["SITE"]
    if src.resolve().is_relative_to(ROOT):
        raise SystemExit("Keep the site file outside this checkout")
    try:
        inventory["check_path"](ROOT)
        desired = inventory["read"](src)
        previous = inventory["load"]()
        if args.upgrade:
            # Verify existing trust bytes without modifying or regenerating them.
            for name in desired["servers"]:
                inventory["ssh_args"](desired, name)
        if previous and previous != desired:
            raise SystemExit("SITE_CONFLICT: active site unchanged")
    except (OSError, ValueError):
        raise SystemExit("Invalid or missing private site file. No changes made.") from None
    env = runpy.run_path(str(ROOT / "scripts/windows.py"))
    env["check"]()
    if args.upgrade and not env["MARK"].is_file():
        raise SystemExit(
            "No managed runtime in this directory. Use the original installation path."
        )
    clients = list(dict.fromkeys(args.clients))
    print(
        json.dumps(
            dict(
                plan="apply" if args.apply else "preview",
                operation="upgrade" if args.upgrade else "install",
                version=version,
                site_id=inventory["fingerprint"](desired),
                server_count=len(desired["servers"]),
                probe_all=args.connect,
                global_clients=clients,
                kimi_personal_listing="kimi" in clients,
                grant_privileges=False,
                modify_ssh=False,
            )
        ),
        flush=True,
    )
    if not args.apply:
        return
    uv = shutil.which(os.environ.get("HRM_UV", "uv.exe"))
    if not uv:
        raise SystemExit("uv.exe not found")
    run = env["run"]
    run(
        uv,
        "sync",
        "--managed-python",
        "--python",
        "3.12",
        "--link-mode",
        "copy",
        "--frozen",
        *([] if args.with_tests else ["--no-dev"]),
    )
    env["MARK"].write_text(str(ROOT), encoding="utf-8")
    if inventory["read"](src) != desired:
        raise SystemExit("SITE_CHANGED")
    if args.upgrade:
        for name in desired["servers"]:
            inventory["ssh_args"](desired, name)
    elif inventory["install"](src) != desired:
        raise SystemExit("SITE_CHANGED")
    params = (["--connect"] if args.connect else []) + clients
    run(env["EXE"], "-I", "-m", "holmes_research_mcp.onboard", *params)
    print("HRM_UPGRADE_OK" if args.upgrade else "HRM_SETUP_OK", flush=True)


if __name__ == "__main__":
    try:
        bootstrap()
    except (OSError, ValueError, subprocess.CalledProcessError):
        raise SystemExit(
            "HRM_SETUP_STOPPED: see previous step. No rollback of independent steps."
        ) from None
