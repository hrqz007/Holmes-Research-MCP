"""Explicit user or project adapters. Previews never expose unrelated servers or their secrets."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import uuid
import winreg
from pathlib import Path

import tomlkit
import win32file

from .policy import BASE, HOME, Refuse, check_tree, digest
from .storage import seal, unseal

CLIENTS = {
    "minimax": ("MiniMax Code", ".mcp.json"),
    "bunny": ("Bunny", ".mcp.json"),
    "kimi": ("Kimi Code", ".kimi-code/mcp.json"),
    "antigravity": ("Antigravity", ".agents/mcp_config.json"),
    "codex": ("Codex", ".codex/config.toml"),
}
# Keep Codex and Kimi Code out of automatic install, diagnostic and rollback paths.
PROJECTS = {key: spec for key, spec in CLIENTS.items() if key not in ("kimi", "codex")}
DEFAULT = BASE / "workspace"
GLOBAL_CLIENTS = {
    "minimax": (".minimax/mcp.json", "holmes_research", "minimaxglobal"),
    "antigravity": (".gemini/config/mcp_config.json", "holmes-research", "antigravityglobal"),
}


def installed():
    names = {}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for base in (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        ):
            try:
                key = winreg.OpenKey(hive, base)
            except OSError:
                continue
            with key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sub:
                            name = winreg.QueryValueEx(sub, "DisplayName")[0]
                            version = winreg.QueryValueEx(sub, "DisplayVersion")[0]
                            for product in (
                                "Kimi Code",
                                "MiniMax Code",
                                "Kimi",
                                "Antigravity IDE",
                                "Antigravity",
                                "Codex",
                            ):
                                if name == product or name.startswith(product + " "):
                                    names[product] = version
                                    break
                    except OSError:
                        continue
    try:
        proc = subprocess.run(
            [
                str(
                    Path(os.environ["SYSTEMROOT"])
                    / "System32/WindowsPowerShell/v1.0/powershell.exe"
                ),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-AppxPackage -Name OpenAI.Codex).Version.ToString()",
            ],
            creationflags=subprocess.CREATE_NO_WINDOW,
            capture_output=True,
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            names["Codex"] = proc.stdout.decode().strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    if "MiniMax Code" in names:
        names["Bunny"] = "随 MiniMax " + names["MiniMax Code"]
    return names


def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise Refuse("DUPLICATE_KEY")
        out[k] = v
    return out


def entry(profile):
    return {
        "command": str(Path(sys.executable).with_name("python.exe")).replace("\\", "/"),
        "args": ["-I", "-m", "holmes_research_mcp", "--profile", profile],
    }


def atom(file, blob):
    check_tree(file, True)
    fd, tmp = tempfile.mkstemp(dir=file.parent, prefix=".hrm-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        if file.exists():
            # Retain a pre-existing Windows ACL (the config can contain other services' secrets).
            # pywin32 takes the replacement first, opposite to the native API.
            win32file.ReplaceFile(tmp, str(file), None, 0)
        else:
            os.rename(tmp, file)
    finally:
        Path(tmp).unlink(missing_ok=True)


def encode(b):
    return base64.b64encode(b).decode() if b is not None else None


class Adapter:
    def __init__(self, profile, workspace=DEFAULT, home=HOME):
        if profile not in CLIENTS:
            raise Refuse("UNSUPPORTED_CLIENT")
        self.profile = profile
        self.root = Path(workspace).absolute()
        if self.root == Path.home() or self.root == Path(self.root.anchor):
            raise Refuse("PROJECT_REQUIRED")
        if self.root == DEFAULT and profile == "bunny":
            self.root = self.root / "Bunny"
        self.path = self.root / CLIENTS[profile][1]
        self.toml = profile == "codex"
        # MiniMax's JS tool runner treats a hyphen in dot notation as subtraction.
        self.legacy = "holmes-research" if profile in ("minimax", "bunny") else None
        self.name = "holmes_research" if self.toml or self.legacy else "holmes-research"
        self.key = "mcp_servers" if self.toml else "mcpServers"
        self.history = home / "backups" / digest(str(self.path).casefold())

    def current(self):
        # Reject junctions in existing ancestors even before creating new child directories.
        for path in [*reversed(self.path.parents), self.path]:
            if path.is_symlink() or path.exists():
                check_tree(path)
        if not self.path.exists():
            return None
        if self.path.stat().st_nlink != 1 or self.path.stat().st_size > 8 * 1024 * 1024:
            raise Refuse("UNSAFE_CONFIG")
        return self.path.read_bytes()

    def parse(self, raw):
        try:
            s = raw.decode("utf-8-sig") if raw is not None else ""
            doc = (
                tomlkit.parse(s)
                if self.toml
                else json.loads(s if raw is not None else "{}", object_pairs_hook=unique)
            )
            if not isinstance(doc, dict) or not isinstance(doc.get(self.key, {}), dict):
                raise Refuse("CONFIG_FORMAT")
            return doc
        except Exception:
            raise Refuse("CONFIG_FORMAT") from None

    def previous(self, raw):
        if not self.history.exists():
            return None
        check_tree(self.history)
        latest = self.history / "latest"
        if not latest.exists():
            return None
        item = unseal(check_tree(latest).read_bytes())
        if item["after"] != digest(encode(raw)) or item["profile"] != self.profile:
            return None
        return item

    def definition(self):
        return entry(self.profile)

    def owned_name(self, servers):
        names = [k for k in servers if k.replace("_", "-").casefold() == "holmes-research"]
        if not names:
            return None
        name = names[0]
        if (
            len(names) != 1
            or name not in (self.name, self.legacy)
            or servers[name] != self.definition()
        ):
            raise Refuse("NAME_CONFLICT")
        return name

    def matches(self):
        servers = self.parse(self.current()).get(self.key, {})
        return self.owned_name(servers) == self.name

    def plan(self, action):
        raw = self.current()
        doc = self.parse(raw)
        servers = doc.get(self.key, {})
        current = self.owned_name(servers)
        item = self.previous(raw)
        if action == "rollback":
            if not item:
                raise Refuse("BACKUP_MISMATCH")
            after = None if item["before"] is None else base64.b64decode(item["before"])
        elif action in ("install", "uninstall"):
            if current == (self.name if action == "install" else None):
                after = raw
            elif action == "uninstall" and item and item["action"] == "install":
                base = item.get("uninstall_base", item["before"])
                after = None if base is None else base64.b64decode(base)
            else:
                if current is not None:
                    del doc[self.key][current]
                if action == "install":
                    if self.key not in doc:
                        doc[self.key] = {}
                    doc[self.key][self.name] = self.definition()
                after = (
                    tomlkit.dumps(doc)
                    if self.toml
                    else json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
                ).encode()
        else:
            raise Refuse("INVALID_ACTION")
        target = self.owned_name(self.parse(after).get(self.key, {}))
        if raw == after:
            effect = "无变化"
        elif current and target:
            effect = f"改名 {current} → {target}"
        else:
            effect = "新增" if target else "移除"
        info = dict(
            action=action,
            path=str(self.path),
            change=effect,
            server=target or current or self.name,
            config=self.definition(),
            revision=digest([encode(raw), encode(after), action, str(self.path)]),
        )
        return info, raw, after

    def preview(self, action):
        return self.plan(action)[0]

    def apply(self, action, revision):
        info, raw, after = self.plan(action)
        if revision != info["revision"]:
            raise Refuse("STALE_PREVIEW")
        if raw == after:
            return info
        self.history.mkdir(exist_ok=True, parents=True)
        check_tree(self.history)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        if self.current() != raw:
            raise Refuse("STALE_PREVIEW")
        backup = dict(
            before=encode(raw), after=digest(encode(after)), profile=self.profile, action=action
        )
        # Undo a rename to the old spelling. Uninstall must instead remove both spellings.
        if action == "install" and self.legacy and self.legacy in self.parse(raw).get(self.key, {}):
            _, observed, baseline = self.plan("uninstall")
            if observed != raw:
                raise Refuse("STALE_PREVIEW")
            backup["uninstall_base"] = encode(baseline)
        saved = seal(backup)
        atom(self.history / (uuid.uuid4().hex + ".bak"), saved)
        if after is None:
            self.path.unlink()
        else:
            atom(self.path, after)
        atom(self.history / "latest", saved)
        return info


class GlobalAdapter(Adapter):
    """Only these two exact per-user paths may be changed, never generic home directories."""

    def __init__(self, client, home=HOME):
        if client not in GLOBAL_CLIENTS:
            raise Refuse("UNSUPPORTED_CLIENT")
        path, self.name, self.profile = GLOBAL_CLIENTS[client]
        self.root = Path.home()
        self.path = self.root / path
        self.toml = False
        self.key = "mcpServers"
        self.legacy = None
        self.history = home / "backups" / digest(str(self.path).casefold())

    def parse(self, raw):
        # Antigravity on this machine created a zero-byte placeholder, restored on rollback.
        return super().parse(None if raw == b"" else raw)

    def definition(self):
        d = entry(self.profile)
        if self.profile == "minimaxglobal":
            d.update(
                type="stdio",
                enabled=True,
                configured=True,
                builtin=False,
                description="Holmes Research MCP",
            )
        return d


def user_adapter(profile):
    key = "minimax" if profile == "bunny" else profile
    return GlobalAdapter(key) if key in GLOBAL_CLIENTS else None


def has_global(profile):
    a = user_adapter(profile)
    if not a:
        return False
    try:
        return a.matches()
    except (Refuse, OSError):
        # A conflicting or foreign installation never counts as our user config.
        return False


def effective_adapter(profile, workspace=DEFAULT):
    project = Adapter(profile, workspace)
    if project.matches() or not has_global(profile):
        return project
    return user_adapter(profile)
