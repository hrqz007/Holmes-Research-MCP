import base64
import json

import pytest

from holmes_research_mcp import inventory as inv


def fixture():
    blob = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + b"\x01" * 32
    return {
        "version": 1,
        "root": "/home/ubuntu/research-lab",
        "servers": {
            "one": {
                "address": "example.invalid",
                "port": 22,
                "host_key": "ssh-ed25519 " + base64.b64encode(blob).decode(),
                "hostname": "example-node",
                "label": "Lab",
            }
        },
    }


@pytest.mark.parametrize(
    "update",
    [
        {"port": True},
        {"port": 0},
        {"port": 65536},
        {"host_key": "invalid"},
        {"address": "x -oProxyCommand=data"},
        {"address": "name%h"},
        {"hostname": "host user"},
        {"token": "example"},
        {"private_key": "ignore"},
        {"label": "a\nb"},
    ],
)
def test_reject_untrusted_fields(update):
    obj = fixture()
    obj["servers"]["one"].update(update)
    with pytest.raises(ValueError):
        inv.parse(json.dumps(obj).encode())


def test_isolation_and_pin_integrity(tmp_path, monkeypatch):
    where = tmp_path / "app data"
    monkeypatch.setattr(inv, "STORE", where)
    monkeypatch.setattr(inv, "SITE", where / "servers.json")
    source = tmp_path / "input.json"
    obj = fixture()
    source.write_bytes(inv.canonical(obj))
    assert inv.install(source) == inv.install(source) == obj
    flags = inv.ssh_args(obj, "one")
    assert "HostKeyAlias=hrm-one" in flags and "IdentityFile=none" in flags
    new = fixture()
    new["servers"]["one"]["port"] = 2200
    assert inv.fingerprint(new) != inv.fingerprint(obj)
    source.write_bytes(inv.canonical(new))
    with pytest.raises(ValueError, match="SITE_CONFLICT"):
        inv.install(source)
    assert inv.read(inv.SITE) == obj
    inv.hosts_path(obj).write_text("changed")
    with pytest.raises(ValueError):
        inv.ssh_args(obj, "one")


def test_closed_by_default():
    with pytest.raises(ValueError, match="SITE_REQUIRED"):
        inv.ssh_args(None, "one")
    with pytest.raises(ValueError):
        inv.parse(b'{"version":1,"version":1}')
    obj = fixture()
    obj["servers"]["second"] = obj["servers"]["one"]
    with pytest.raises(ValueError):
        inv.parse(inv.canonical(obj))
    for root in ("/", "/home/ubuntu/../work", "/root/secret"):
        with pytest.raises(ValueError):
            inv.parse(inv.canonical(dict(fixture(), root=root)))
