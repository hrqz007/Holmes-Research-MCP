"""Private, per-user host inventory. Neither MCP tools nor a project can provide SSH parameters."""

import base64
import hashlib
import json
import os
import re
import stat
from pathlib import Path


def user_directory():
    if os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"])
    from win32com.shell import shell, shellcon

    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_LOCAL_APPDATA, 0, 0))


STORE = user_directory() / "HRM-Sites"
SITE = STORE / "servers.json"
SAMPLE = {
    "labone": ("lab-primary", "compute-a", "Demo A (offline)"),
    "labtwo": ("lab-secondary", "compute-b", "Demo B (offline)"),
}


def require(condition):
    if not condition:
        raise ValueError("INVALID_SITE")


def pairs(items):
    require(len(items) == len(dict(items)))
    return dict(items)


def parse(raw):
    require(len(raw) <= 32768)
    try:
        site = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs)
        require(
            isinstance(site, dict)
            and site.keys() <= {"version", "root", "servers", "handoff", "roles"}
        )
        require(type(site["version"]) is int and site["version"] == 1)
        require(re.fullmatch(r"/home/ubuntu/[a-z][a-z0-9_-]{0,55}", site["root"]))
        servers = site["servers"]
        require(isinstance(servers, dict) and 1 <= len(servers) <= 8)
        unique = set()
        for key, entry in servers.items():
            require(re.fullmatch(r"[a-z][a-z0-9]{0,30}", key))
            require(not re.fullmatch(r"(aux|nul|con|prn|com[1-9]|lpt[1-9])", key))
            require(
                isinstance(entry, dict)
                and set(entry) == {"address", "port", "host_key", "hostname", "label"}
            )
            address = entry["address"]
            require(isinstance(address, str) and 0 < len(address) <= 253)
            for part in address.split("."):
                require(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", part))
            require(type(entry["port"]) is int and 1 <= entry["port"] <= 65535)
            require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", entry["hostname"]))
            require(re.fullmatch(r"[\w \-().]{1,48}", entry["label"]))
            k = entry["host_key"]
            require(re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]{68}", k))
            blob = base64.b64decode(k.split()[1], validate=True)
            require(
                len(blob) == 51
                and blob[:19] == b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
                and any(blob[19:])
            )
            for identity in (
                ("key", k),
                ("host", entry["hostname"].casefold()),
                ("endpoint", address.casefold(), entry["port"]),
            ):
                require(identity not in unique)
                unique.add(identity)
        if "handoff" in site:
            pins = site["handoff"]
            require(isinstance(pins, dict) and set(pins) == {"guide", "script"})
            require(all(re.fullmatch("[a-f0-9]{64}", v) for v in pins.values()))
        if "roles" in site:
            require(
                isinstance(site["roles"], list)
                and len(site["roles"]) == 2
                and len(set(site["roles"])) == 2
            )
            require(all(re.fullmatch("[a-z][a-z0-9]{0,23}", v) for v in site["roles"]))
        return site
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise ValueError("INVALID_SITE") from exc


def check_path(path):
    require(path.is_absolute() and not path.drive.startswith("\\"))
    for p in [*reversed(path.parents), path]:
        require(not p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def canonical(site):
    return json.dumps(site, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def fingerprint(site):
    return hashlib.sha256(canonical(site)).hexdigest()[:24]


def pins(site):
    return "".join(
        f"hrm-{key} {entry['host_key']}\n" for key, entry in sorted(site["servers"].items())
    ).encode("ascii")


def hosts_path(site):
    return STORE / ("hosts-" + fingerprint(site))


def read(path):
    check_path(path)
    require(path.is_file() and path.stat().st_size <= 32768)
    return parse(path.read_bytes())


def publish(path, data):
    if os.path.lexists(path):
        check_path(path)
        require(path.is_file() and path.stat().st_size <= 32768 and path.read_bytes() == data)
        return
    with path.open("xb") as stream:
        stream.write(data)


def install(path):
    site = read(path)
    check_path(STORE.parent)
    STORE.mkdir(exist_ok=True)
    check_path(STORE)
    if os.path.lexists(SITE) and read(SITE) != site:
        raise ValueError("SITE_CONFLICT")
    publish(hosts_path(site), pins(site))
    publish(SITE, canonical(site))
    return site


def load():
    if not os.path.lexists(SITE):
        return None
    try:
        return read(SITE)
    except (ValueError, OSError):
        raise SystemExit("Invalid private HRM inventory. No hosts loaded.") from None


def ssh_args(site, key):
    if not site:
        raise ValueError("SITE_REQUIRED")
    path = hosts_path(site)
    check_path(path)
    require(path.is_file() and path.stat().st_size <= 32768 and path.read_bytes() == pins(site))
    config = site["servers"][key]
    require(not any(ch in path.as_posix() for ch in ('"', "%", "$", "\r", "\n")))
    flags = [
        "User=ubuntu",
        "HostName=" + config["address"],
        "Port=" + str(config["port"]),
        "HostKeyAlias=hrm-" + key,
        "GlobalKnownHostsFile=none",
        "HostKeyAlgorithms=ssh-ed25519",
        'UserKnownHostsFile="' + path.as_posix() + '"',
        "IdentityFile=none",
        "IdentitiesOnly=no",
    ]
    return ["-F", "none", *[a for f in flags for a in ("-o", f)]]
