"""Windows OpenSSH only. User data is carried on stdin, never in remote shell syntax."""

import base64
import json
import os
import re
import subprocess
import zlib
from pathlib import Path

import win32api

from .handoff import contract
from .inventory import ssh_args
from .policy import BASE, ROOT, SERVERS, SITE, Refuse, pack

BIN = Path(win32api.GetSystemDirectory()) / "OpenSSH"
FLAGS = [
    "BatchMode=yes",
    "StrictHostKeyChecking=yes",
    "UpdateHostKeys=no",
    "ForwardAgent=no",
    "ClearAllForwardings=yes",
    "PermitLocalCommand=no",
    "PasswordAuthentication=no",
    "KbdInteractiveAuthentication=no",
    "ForwardX11=no",
    "ConnectionAttempts=1",
    "ControlMaster=no",
    "ControlPath=none",
    "ServerAliveInterval=12",
    "ServerAliveCountMax=2",
    "LogLevel=ERROR",
]


def classify(stderr):
    t = stderr.lower()
    if b"host key" in t or b"identification has changed" in t:
        return "SSH_HOST_KEY"
    if b"permission denied" in t or b"agent" in t:
        return "SSH_AUTH"
    if b"no such file" in t:
        return "SFTP_PATH"
    return "SSH_DISCONNECTED"


def openssh_env():
    # SDK stdio strips PROGRAMDATA, required by Windows OpenSSH even for ssh-add -l.
    from win32com.shell import shell, shellcon

    env = {
        k: os.environ[k]
        for k in (
            "SYSTEMROOT",
            "USERPROFILE",
            "TEMP",
            "TMP",
            "LOCALAPPDATA",
            "APPDATA",
            "HOMEDRIVE",
            "HOMEPATH",
            "USERNAME",
        )
        if k in os.environ
    }
    env["PROGRAMDATA"] = shell.SHGetFolderPath(0, shellcon.CSIDL_COMMON_APPDATA, 0, 0)
    env["WINDIR"] = env["SYSTEMROOT"] = str(BIN.parent.parent)
    env["PATH"] = str(BIN) + ";" + str(BIN.parent)
    return env


def execute(args, data, timeout, cwd=None):
    try:
        p = subprocess.run(
            args,
            input=data,
            capture_output=True,
            timeout=timeout,
            cwd=cwd,
            env=openssh_env(),
            creationflags=subprocess.CREATE_NO_WINDOW,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        raise Refuse("SSH_TIMEOUT") from None
    except OSError:
        raise Refuse("SSH_UNAVAILABLE") from None
    if p.returncode:
        raise Refuse(
            classify(p.stderr)
            if p.returncode == 255 or b"sftp" in os.fsencode(args[0]).lower()
            else "REMOTE_PROTOCOL"
        )
    return p.stdout


def check_agent():
    try:
        code = subprocess.run(
            [str(BIN / "ssh-add.exe"), "-l"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=5,
            env=openssh_env(),
            creationflags=subprocess.CREATE_NO_WINDOW,
            shell=False,
        ).returncode
    except (OSError, subprocess.TimeoutExpired):
        code = 2
    if code:
        raise Refuse("SSH_AGENT_UNAVAILABLE")


def options(connect):
    if not 2 <= connect <= 60:
        raise Refuse("CONFIG")
    return [v for flag in FLAGS + [f"ConnectTimeout={connect}"] for v in ("-o", flag)]


def assets():
    src = Path(__file__).with_name("handoff.py").read_text(encoding="utf-8")
    names = {s: row[1] for s, row in SERVERS.items()}
    src = re.sub(r"(?m)^HOSTS = .*$", "HOSTS = " + repr(names), src, count=1)
    guide = (BASE / "docs/research-handoff.md").read_text(encoding="utf-8")
    if SITE:
        labels = list(SERVERS)
        guide = guide.replace("labone", labels[0]).replace("labtwo", labels[-1])
    roles = SITE.get("roles", ["reviewer", "operator"]) if SITE else ["reviewer", "operator"]
    src = src.replace('"reviewer"', repr(roles[0])).replace('"operator"', repr(roles[1]))
    return tuple(x.replace("/home/ubuntu/research-lab", ROOT).encode() for x in (src, guide))


def local_contract(server):
    data = contract(server, *assets())
    for key, value in data.items():
        if isinstance(value, str):
            data[key] = value.replace("/home/ubuntu/research-lab", ROOT)
    if SITE and "handoff" in SITE:
        data["sha256"] = SITE["handoff"]
    if SITE and "roles" in SITE:
        data["actors"] = sorted(
            (set(data["actors"]) - {"reviewer", "operator"}) | set(SITE["roles"])
        )
    return data


def site_options(server):
    try:
        return ssh_args(SITE, server)
    except (OSError, ValueError, KeyError):
        raise Refuse("SITE_NOT_READY") from None


def entry():
    # Compress trusted source so the Windows command line stays short. Isolate remote Python.
    source = (
        Path(__file__)
        .with_name("worker.py")
        .read_bytes()
        .replace(b"/home/ubuntu/research-lab", ROOT.encode())
    )
    blob = base64.b64encode(zlib.compress(source, 9)).decode()
    return f"""/usr/bin/python3 -I -B -c "import zlib,base64;exec(zlib.decompress(base64.b64decode('{blob}')))" """


class SSH:
    def __init__(self, server, connect=8):
        if server not in SERVERS:
            raise Refuse("INVALID_SERVER")
        self.server = server
        self.alias, self.host, _ = SERVERS[server]
        self.connect = connect

    def transfer(self, nonce, upload, folder):
        # Native batch SFTP sees only a generated ASCII name, no client-provided path.
        if not re.fullmatch("[a-f0-9]{32}", nonce):
            raise Refuse("BAD_NONCE")
        path = ROOT + "/.hrm/transfers/" + nonce + "/payload"
        command = "put payload " + path if upload else "get " + path + " payload"
        execute(
            [
                str(BIN / "sftp.exe"),
                "-q",
                "-b",
                "-",
                *site_options(self.server),
                *options(self.connect),
                self.alias,
            ],
            (command + "\n").encode("ascii"),
            3600,
            cwd=folder,
        )

    def call(self, action, **kwargs):
        check_agent()
        payload = dict(kwargs, op=action, server=self.server, hostname=self.host)
        if action in ("status", "handoff_context") or (action == "start" and "handoff" in kwargs):
            try:
                payload["handoff_hash"] = local_contract(self.server)["sha256"]
            except OSError:
                if action != "status":
                    raise Refuse("HANDOFF_VERSION") from None
        wait = kwargs.get("timeout_seconds", 0) if kwargs.get("mode") == "sync" else 0
        raw = execute(
            [
                str(BIN / "ssh.exe"),
                "-T",
                *site_options(self.server),
                *options(self.connect),
                self.alias,
                entry(),
            ],
            pack(payload).encode(),
            self.connect + 45 + wait + (1800 if action.startswith("file_") else 0),
        )
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError()
        except ValueError:
            raise Refuse("REMOTE_PROTOCOL") from None
        if "error_code" in data:
            raise Refuse(data["error_code"])
        if data.pop("target", None) != [self.server, self.host, "ubuntu"]:
            raise Refuse("IDENTITY_MISMATCH")
        return data
