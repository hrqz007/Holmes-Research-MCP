"""Prepare a local Kimi Work personal plugin using its bundled builder. No install or login."""

import argparse
import json
import shutil
import subprocess
import sys
from uuid import uuid4

from holmes_research_mcp.policy import HOME, check_tree, digest
from holmes_research_mcp.storage import seal
from holmes_research_mcp.work import (
    BUNDLE,
    SHARE,
    SOURCES,
    TOOLS,
    paths,
    registered,
    spec,
)

DESCRIPTION = "仅列出已登记的科研服务器及只读查询状态。不能执行命令、传输文件或读写任务。"


def vendor(script, *args):
    subprocess.run(
        [sys.executable, "-E", "-s", str(TOOLS / script), *map(str, args)], cwd=TOOLS, check=True
    )


def prepare(lab):
    NAME, PLUGIN, MANIFEST, _ = paths(lab)
    if PLUGIN.exists():
        raise SystemExit("插件目录已存在，拒绝重建。请用 --preview 核对。")
    for parent in reversed(PLUGIN.parents):
        if parent.exists():
            check_tree(parent)
    vendor(
        "create_plugin.py",
        NAME,
        "--path",
        SOURCES,
        "--market",
        "personal",
        "--type",
        "mcp",
        "--locale",
        "zh-CN",
        "--display-name",
        "HRM 科研实验（可用 root）" if lab else "HRM 科研服务器只读",
        "--description",
        "在指定服务器执行实验命令。默认 ubuntu，可显式选择 root。启用后可直接修改整机，命令无需 HRM 逐条审批。"
        if lab
        else DESCRIPTION,
        "--short",
        "执行实验、传输文件、查询任务，可显式指定 root"
        if lab
        else "查看已登记的科研服务器的实际状态",
        "--author",
        "Holmes Research MCP",
        "--keywords",
        "HRM,实验,root" if lab else "HRM,服务器,只读",
        "--try-prompts",
        "仅用 HRM 的 list_servers 和 server_status 查询已授权主机的主机名和检测时间。",
    )
    template = json.loads(check_tree(MANIFEST).read_text(encoding="utf-8"))
    template["license"] = "LicenseRef-MITNC-1.0"
    template["mcpServers"] = {NAME: spec(lab)}
    template["interface"].update(hostKind="local", platforms=["windows"])
    MANIFEST.write_text(json.dumps(template, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    english = {
        "displayName": "HRM server status",
        "shortDescription": "Check configured servers",
        "longDescription": "Read-only list and status queries for configured servers.",
        "developerName": "Holmes Research MCP",
        "tryPrompts": ["Use HRM list_servers and server_status to check the selected server."],
        "mcpOverrides": {
            NAME: {"displayName": "HRM server status", "description": "Read-only server checks."}
        },
    }
    if lab:
        english.update(
            displayName="HRM Research Lab (root capable)",
            shortDescription="Run research jobs with ubuntu or root privileges.",
            longDescription="Commands can modify the entire server without individual HRM approval.",
            mcpOverrides={
                NAME: {
                    "displayName": "HRM Research Lab",
                    "description": "Research jobs, explicit root access.",
                }
            },
        )
    (PLUGIN / "locales/en-US.json").write_text(
        json.dumps(english, indent=2) + "\n", encoding="utf-8"
    )


def preview(lab):
    NAME, PLUGIN, MANIFEST, LISTING = paths(lab)
    manifest = json.loads(check_tree(MANIFEST).read_text(encoding="utf-8"))
    if (
        manifest["name"] != NAME
        or manifest["mcpServers"] != {NAME: spec(lab)}
        or manifest["interface"]["hostKind"] != "local"
        or set(manifest)
        - {
            "$schema",
            "name",
            "version",
            "description",
            "keywords",
            "author",
            "license",
            "skillInstructions",
            "interface",
            "mcpServers",
        }
        or manifest.get("skillInstructions")
    ):
        raise SystemExit("非预期插件内容，停止。")
    files = {}
    for path in sorted(PLUGIN.rglob("*")):
        check_tree(path)
        if path.is_file():
            rel = path.relative_to(PLUGIN).as_posix()
            if rel == ".mcp.json":
                if json.loads(path.read_text(encoding="utf-8")) != {"mcpServers": {}}:
                    raise SystemExit("额外 MCP 条目，停止。")
            elif rel not in ("kimi.plugin.json", "locales/en-US.json", "locales/zh-CN.json"):
                raise SystemExit("非预期插件文件，停止。")
            files[rel] = digest(path.read_text(encoding="utf-8"))
    for parent in reversed(LISTING.parents):
        if parent.exists():
            check_tree(parent)
    if LISTING.exists() or LISTING.is_symlink():
        raise SystemExit("个人插件已有同名登记，不覆盖。")
    vendor("validate_plugin.py", PLUGIN)
    info = dict(
        action="新增个人插件条目，未安装",
        path=str(LISTING),
        before=None,
        version=manifest["version"],
        source=str(PLUGIN),
        files=files,
        config=spec(lab),
    )
    revision = digest(info)
    print(json.dumps(dict(**info, revision=revision), ensure_ascii=False, indent=2), flush=True)
    return info, revision


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--prepare", action="store_true")
    actions.add_argument("--preview", action="store_true")
    actions.add_argument("--register", metavar="PREVIEW_REVISION")
    parser.add_argument("--lab", action="store_true", help="单独的实验插件，可使用 root")
    args = parser.parse_args()
    lab = args.lab
    NAME, PLUGIN, _, LISTING = paths(lab)
    if LISTING.exists() and registered(lab):
        print(
            f"已在 Kimi Work 个人插件中登记相同来源的 {NAME}，未重复写入。请在 Work 核实是否安装。"
        )
        return
    if args.prepare and not PLUGIN.exists():
        prepare(lab)
    info, revision = preview(lab)
    if not args.register:
        return
    if args.register != revision:
        raise SystemExit("预览已变更，停止。")
    node = shutil.which("node.exe")
    if not node:
        raise SystemExit("未找到 Node.js。")
    backup = HOME / "backups" / "kimiwork"
    backup.mkdir(exist_ok=True, parents=True)
    check_tree(backup)
    with (backup / (revision + "-" + uuid4().hex + ".bak")).open("xb") as f:
        f.write(seal(info))
    if LISTING.exists():
        raise SystemExit("发现同名条目，停止。")
    vendor(
        "register_personal.py",
        PLUGIN,
        "--share-dir",
        SHARE,
        "--market",
        "personal",
        "--daimon-bin",
        BUNDLE / "bin/kimi-daimon.cmd",
        "--node",
        node,
    )
    if not registered(lab):
        raise SystemExit("请在 Work 内检查登记结果。")


if __name__ == "__main__":
    main()
