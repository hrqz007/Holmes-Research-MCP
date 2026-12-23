"""Kimi Work personal listing. Its installer and uninstaller are owned by the desktop app."""

import json
import os
from pathlib import Path

from .policy import BASE, check_tree

NAME = "hrm-status"
DESKTOP = Path(os.environ["APPDATA"]) / "kimi-desktop"
BUNDLE = DESKTOP / "daimon-bundle"
SHARE = DESKTOP / "daimon-share"
TOOLS = BUNDLE / "app/daimon/assets/builtin-skills/plugin-builder/scripts"
SOURCES = BASE / ".local" / "work-plugins"
PLUGIN = SOURCES / "personal" / NAME
LISTING = SHARE / "daimon/plugin-market/personal" / (NAME + ".json")
MANIFEST = PLUGIN / "kimi.plugin.json"


def spec(lab=False):
    if lab:
        from .core import TOOLS as names

        return {
            "command": "python",
            "args": ["-I", "-S", (BASE / "scripts/kimi_lab_stdio.py").as_posix()],
            "enabledTools": list(names),
        }
    return {
        "command": "python",
        "args": ["-I", "-S", (BASE / "scripts/kimi_work_stdio.py").as_posix()],
        "enabledTools": ["list_servers", "server_status"],
    }


def registered(lab=False):
    name, plugin, manifest_path, listing_path = paths(lab)
    if not listing_path.exists():
        return False
    listing = json.loads(check_tree(listing_path).read_text(encoding="utf-8"))
    if (
        listing.get("id") != name
        or listing.get("market") != "personal"
        or Path(listing.get("sourcePath", "")) != plugin
    ):
        return False
    manifest = json.loads(check_tree(manifest_path).read_text(encoding="utf-8"))
    return (
        manifest.get("name") == name
        and manifest.get("version") == listing.get("pluginVersion")
        and manifest.get("mcpServers") == {name: spec(lab)}
        and manifest.get("interface", {}).get("hostKind") == "local"
    )


def paths(lab):
    if not lab:
        return NAME, PLUGIN, MANIFEST, LISTING
    name = "hrm-lab"
    directory = SOURCES / "personal" / name
    return name, directory, directory / "kimi.plugin.json", LISTING.with_name(name + ".json")
