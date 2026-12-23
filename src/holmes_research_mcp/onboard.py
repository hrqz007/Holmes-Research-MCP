"""Check installed runtime, then configure only explicitly selected desktop clients."""

import argparse
import asyncio
import json
import subprocess
import sys

from . import __version__
from .adapters import GlobalAdapter
from .core import Service
from .diagnostics import check_profile
from .policy import BASE, ROOT_PROFILES, SERVERS, SITE, Refuse
from .selection import POLICY
from .transport import check_agent


def listing():
    from .work import registered

    if registered(True):
        return
    command = [sys.executable, "-I", str(BASE / "scripts/kimi_work.py"), "--lab"]
    prepared = subprocess.run(command + ["--prepare"], capture_output=True, check=True)
    import re

    matches = re.findall(rb'"revision":\s*"([0-9a-f]{64})"', prepared.stdout)
    if len(matches) != 1:
        raise Refuse("KIMI_PREVIEW_FAILED")
    subprocess.run(
        command + ["--register", matches[0].decode()], check=True, stdout=subprocess.DEVNULL
    )
    if not registered(True):
        raise Refuse("KIMI_LISTING_FAILED")


def setup(connect, clients):
    if not SITE:
        raise Refuse("SITE_REQUIRED")
    service = Service("diagnostic")
    access = sum(service.db.access(p, s) for p in ROOT_PROFILES for s in SERVERS)
    print(
        json.dumps(
            dict(
                runtime="READY",
                version=__version__,
                research_policy=POLICY,
                inventory_count=len(SERVERS),
                existing_grants=access,
            )
        ),
        flush=True,
    )
    if clients and not connect:
        raise Refuse("CHECK_REQUIRED")
    if connect:
        check_agent()
        failed = False
        for i, s in enumerate(SERVERS, 1):
            status = service.call("server_status", server=s)
            match = status.get("handoff_check") == "MATCH"
            success = (
                status.get("ssh") == "CONNECTED"
                and not status.get("error_code")
                and (match or "handoff" not in SITE)
            )
            failed |= not success
            print(
                json.dumps(
                    dict(
                        site_index=i,
                        verified=success,
                        ssh=status.get("ssh"),
                        handoff=status.get("handoff_check"),
                        error=status.get("error_code"),
                    )
                ),
                flush=True,
            )
        if failed:
            raise Refuse("PROBE_FAILED_NO_REGISTRATION")
    plans = []
    for name in clients:
        if name != "kimi":
            target = GlobalAdapter(name)
            plans.append((name, target, target.preview("install")["revision"]))
    for name, target, revision in plans:
        target.apply("install", revision)
        if not target.matches():
            raise Refuse("CLIENT_REGISTRATION_FAILED")
        result = asyncio.run(check_profile(name))
        if result["profile"] != target.profile:
            raise Refuse("PROJECT_OVERRIDES_GLOBAL")
        print(
            json.dumps(
                dict(
                    client=name,
                    local_stdio=result["list_servers"],
                    tools=result["tools"],
                    vendor_session="NOT_TESTED",
                )
            ),
            flush=True,
        )
    if "kimi" in clients:
        listing()
        result = asyncio.run(check_profile("kimiworklab"))
        print(
            json.dumps(
                dict(
                    client="kimi",
                    local_stdio=result["list_servers"],
                    tools=result["tools"],
                    vendor_session="INSTALL_HRM_LAB_IN_KIMI_WORK",
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--connect", action="store_true")
    parser.add_argument("clients", nargs="*")
    args = parser.parse_args()
    if set(args.clients) - {"minimax", "antigravity", "kimi"}:
        parser.error("unknown client")
    try:
        setup(args.connect, args.clients)
    except Refuse as exc:
        raise SystemExit(exc.code) from None
    except (OSError, subprocess.CalledProcessError, ValueError):
        raise SystemExit(
            "CLIENT_SETUP_BLOCKED: verify installation paths, bundled tools and previous entries"
        ) from None
