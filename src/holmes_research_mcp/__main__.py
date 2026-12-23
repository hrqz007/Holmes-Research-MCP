import argparse
import json
import sys
from pathlib import Path

from .policy import PROFILES, ROOT_PROFILES, SERVERS, Refuse


def main():
    parser = argparse.ArgumentParser(prog="hrm")
    parser.add_argument("--profile", choices=PROFILES, default="other")
    cli = parser.add_subparsers(dest="action")
    cli.add_parser("gui")
    cli.add_parser("init")
    cli.add_parser("check-detached")
    cli.add_parser("doctor").add_argument("--live", action="store_true")
    cli.add_parser("detect")
    config = cli.add_parser("client")
    config.add_argument("operation", choices=["install", "uninstall", "rollback"])
    config.add_argument(
        "client", choices=["all", "minimax", "bunny", "kimi", "antigravity", "codex"]
    )
    config.add_argument("--workspace", type=Path)
    config.add_argument(
        "--global-config", action="store_true", help="用户级 MiniMax 或 Antigravity"
    )
    config.add_argument("--apply", action="store_true", help="先输出预览，随后执行")
    access = cli.add_parser("experiment-access")
    access.add_argument("operation", choices=["status", "enable", "disable"])
    access.add_argument("--client", choices=ROOT_PROFILES)
    access.add_argument("--server", choices=SERVERS)
    access.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.action is None:
        from .core import Service
        from .server import build

        build(Service(args.profile)).run(transport="stdio")
        return
    if args.action == "gui":
        from .manager import launch

        launch()
        return
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8")
    from .adapters import DEFAULT, PROJECTS, Adapter, GlobalAdapter, has_global, installed
    from .storage import Store

    store = Store()
    if args.action == "check-detached":
        from .work import registered

        if any(store.access(p, s) for p in ROOT_PROFILES for s in SERVERS):
            raise SystemExit(
                "Revoke persistent grants with experiment-access disable --apply first."
            )
        if any(has_global(p) for p in ("minimax", "antigravity")):
            raise SystemExit(
                "Uninstall this runtime's user configs first. See docs/global-acceptance.md."
            )
        if registered() or registered(True):
            raise SystemExit(
                "Uninstall and remove this runtime's personal listings in Kimi Work first."
            )
        return
    if args.action == "experiment-access":
        profiles = [args.client] if args.client else ROOT_PROFILES
        servers = [args.server] if args.server else SERVERS
        for p in profiles:
            for srv in servers:
                print(
                    json.dumps(
                        dict(
                            profile=p,
                            server=srv,
                            enabled=store.access(p, srv),
                            action=args.operation,
                            scope="execute_command: ubuntu or explicit root via sudo -n",
                        )
                    ),
                    flush=True,
                )
        if args.apply and args.operation != "status":
            store.configure_access(profiles, servers, args.operation == "enable")
        return
    if args.action == "client":
        if args.workspace and args.client == "all" and args.workspace.absolute() != DEFAULT:
            parser.error(
                "Use one profile at a time for custom projects. MiniMax and Bunny share .mcp.json."
            )
        if args.global_config and (args.workspace or args.client not in ("minimax", "antigravity")):
            parser.error("Global config requires minimax or antigravity, without --workspace.")
        plans = []
        for p in PROJECTS if args.client == "all" else [args.client]:
            if args.operation == "install" and args.client == "all" and has_global(p):
                print(json.dumps({"client": p, "change": "skip: already configured globally"}))
                continue
            a = GlobalAdapter(p) if args.global_config else Adapter(p, args.workspace or DEFAULT)
            info = a.preview(args.operation)
            print(json.dumps(info, ensure_ascii=False), flush=True)
            plans.append((a, info["revision"]))
        if args.apply:
            for a, rev in plans:
                a.apply(args.operation, rev)
        return
    if args.action == "doctor":
        from .diagnostics import doctor

        result = doctor(args.live)
    elif args.action == "detect":
        result = installed()
    else:
        result = dict(data=str(store.home), status="READY")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("status") in ("FAIL", "BLOCKED"):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except Refuse as e:
        raise SystemExit(e.code) from None
