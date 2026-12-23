"""Only local configuration selects a scope. Never interpret tool paths as commands."""

import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path

from .inventory import SAMPLE, fingerprint, load, user_directory

SITE = load()
SERVERS = (
    {key: ("hrm-" + key, row["hostname"], row["label"]) for key, row in SITE["servers"].items()}
    if SITE
    else SAMPLE
)
ROOT_PROFILES = ("minimaxglobal", "antigravityglobal", "kimiworklab")
PROFILES = (
    *ROOT_PROFILES,
    "minimax",
    "bunny",
    "kimi",
    "kimiwork",
    "antigravity",
    "codex",
    "other",
    "manager",
    "diagnostic",
)
ROOT = SITE["root"] if SITE else "/home/ubuntu/research-lab"
SAFE = "hrm-test"
HOME = user_directory() / ("HRM-Data-" + (fingerprint(SITE) if SITE else "offline"))
BASE = Path(__file__).resolve().parents[2]
TERMINAL = ("SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT")
SENSITIVE = re.compile(
    r"(?i)(credential|password|passwd|secret|private.?key|api.?key|access.?key|token|auth|cookie|keychain|known_hosts|id_(rsa|dsa|ed25519|ecdsa)|\.env|\.pem|\.pfx|\.p12|\.key|\.kdbx|\.ssh|\.gnupg|\.netrc|\.db$|\.sqlite|\.ppk|config\.(json|ini|toml|ya?ml)|\.crt$|\.jks$|\.der$|\.gpg$|\.asc$|\.ovpn$|passwd|shadow$|\.npmrc|\.pypirc|\.aws|\.azure|\.kube|\.git|netrc|identity|ssh_config|\.tfstate|密钥|口令|凭据)"
)
SECRET = re.compile(
    r"(?i)(-----BEGIN [^\n]*PRIVATE KEY|(?:bearer|basic)\s+[a-z0-9+/._=-]{6,}|(?:sk|ghp|gho|xoxb)[_-][\w-]{10,}|(?:password|passwd|secret|credential|cookie|authorization|token|api[_-]?key|密钥|口令)[\w.-]*['\"]?\s*[:=]|://[^/\s:@]+:[^/\s]+@|(?:AKIA|ASIA)[A-Z0-9]{16})"
)
INVALID = re.compile(r'[\x00-\x1f\x7f<>:"\\|?*\u202a-\u202e\u2066-\u2069]')
DEVICE = re.compile(r"(?i)^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(?:\.|$)")


class Refuse(Exception):
    def __init__(self, code, **detail):
        super().__init__(code)
        self.code, self.detail = code, detail


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def pack(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(x):
    return hashlib.sha256(pack(x).encode()).hexdigest()


def validate(value, pattern=r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}"):
    if not isinstance(value, str) or not re.fullmatch(pattern, value) or SECRET.search(value):
        raise Refuse("INVALID_ID")
    return value


def parts(raw):
    if not isinstance(raw, str) or len(raw) > 900 or INVALID.search(raw):
        raise Refuse("PATH_DENIED")
    names = raw.split("/")
    for n in names:
        if (
            not n
            or n.startswith(".")
            or n != n.strip()
            or n.endswith(".")
            or "~" in n
            or len(n.encode()) > 245
            or DEVICE.search(n)
            or SENSITIVE.search(n)
            or SECRET.search(n)
        ):
            raise Refuse("PATH_DENIED")
    return names


def scope(path):
    p = parts(path)
    if p != [SAFE] and not (len(p) >= 2 and p[0] == "projects"):
        raise Refuse("SCOPE_DENIED")
    return path


def remote(path, root):
    if path.startswith(ROOT + "/"):
        path = path[len(ROOT) + 1 :]
    parts(path)
    if not (path == scope(root) or path.startswith(root + "/")):
        raise Refuse("OUTSIDE_PROJECT")
    return path


def check_tree(path, missing_leaf=False):
    """lstat all components, including parent junctions. No mapped network paths."""
    if not path.is_absolute() or str(path).startswith("\\\\"):
        raise Refuse("PATH_DENIED")
    for item in [*reversed(path.parents), path]:
        try:
            s = item.lstat()
        except FileNotFoundError:
            if item == path and missing_leaf:
                continue
            raise Refuse("NOT_FOUND") from None
        if (
            stat.S_ISLNK(s.st_mode)
            or getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise Refuse("REPARSE_POINT")
        if item != path and not stat.S_ISDIR(s.st_mode):
            raise Refuse("NOT_DIRECTORY")
    if path.resolve(strict=False) != path:
        raise Refuse("PATH_DENIED")
    return path


def local(base, relative, upload):
    p = check_tree(base.joinpath(*parts(relative)), not upload)
    if upload:
        info = p.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise Refuse("NOT_REGULAR")
    elif p.exists():
        raise Refuse("EXISTS")
    return p


def hashfile(p):
    with p.open("rb") as f:
        if os.fstat(f.fileno()).st_nlink != 1:
            raise Refuse("NOT_REGULAR")
        return {
            "sha256": hashlib.file_digest(f, "sha256").hexdigest(),
            "size": os.fstat(f.fileno()).st_size,
        }


def clean_output(t):
    if SECRET.search(t) or "\0" in t:
        return "[疑似敏感或二进制内容，已隐藏]"
    return "".join(
        c for c in t if c in "\n\r\t" or (ord(c) >= 32 and not 0x202A <= ord(c) <= 0x202E)
    )


def validate_command(t):
    if (
        not t.strip()
        or len(t.encode()) > 8192
        or SECRET.search(t)
        or SENSITIVE.search(t)
        or re.search(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", t)
    ):
        raise Refuse("UNSAFE_COMMAND")
