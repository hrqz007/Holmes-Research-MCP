import json

import pytest

from holmes_research_mcp.adapters import CLIENTS, Adapter, entry
from holmes_research_mcp.policy import Refuse


def change(a, op):
    preview = a.preview(op)
    return a.apply(op, preview["revision"])


@pytest.mark.parametrize("profile", CLIENTS)
def test_install_rollback(tmp_path, profile):
    a = Adapter(profile, tmp_path / "测试 项目", tmp_path / "private")
    a.path.parent.mkdir(parents=True)
    raw = (
        b'# existing\n[features]\nx = true\n[mcp_servers.other]\ncommand="fake-private"\n'
        if a.toml
        else b'{"other":true,"mcpServers":{"other":{"command":"fake-private"}}}'
    )
    a.path.write_bytes(raw)
    info = change(a, "install")
    assert "fake-private" not in str(info)
    assert a.matches() and b"fake-private" in a.current()
    assert change(a, "install")["change"] == "无变化"
    change(a, "uninstall")
    assert a.current() == raw
    change(a, "rollback")
    assert a.matches()
    for f in a.history.glob("*"):
        assert b"fake-private" not in f.read_bytes()
    info = a.preview("uninstall")
    a.path.write_bytes(a.current() + b" ")
    with pytest.raises(Refuse, match="STALE_PREVIEW"):
        a.apply("uninstall", info["revision"])
    with pytest.raises(Refuse, match="BACKUP_MISMATCH"):
        a.preview("rollback")


@pytest.mark.parametrize("profile", CLIENTS)
def test_refuse_foreign(tmp_path, profile):
    a = Adapter(profile, tmp_path / "workspace", tmp_path / "private")
    a.path.parent.mkdir(parents=True)
    raw = (
        b'[mcp_servers.holmes_research]\ncommand="other"'
        if a.toml
        else b'{"mcpServers":{"holmes-research":{"command":"other"}}}'
    )
    a.path.write_bytes(raw)
    with pytest.raises(Refuse, match="NAME_CONFLICT"):
        a.preview("install")
    assert a.current() == raw


def test_malformed_config(tmp_path):
    a = Adapter("kimi", tmp_path / "new", tmp_path / "user")
    a.path.parent.mkdir(parents=True)
    a.path.write_bytes(b'{"a":1,"a":2}')
    with pytest.raises(Refuse):
        a.preview("install")


@pytest.mark.parametrize("profile", ["bunny", "minimax"])
def test_rename_legacy_and_uninstall(tmp_path, profile):
    a = Adapter(profile, tmp_path / "project", tmp_path / "user")
    a.path.parent.mkdir(parents=True)
    raw = b'{"mcpServers":{"demo":{"command":"other"}},"option":123}'
    a.path.write_bytes(raw)
    old = Adapter(profile, a.root, tmp_path / "user")
    old.name, old.legacy = "holmes-research", None
    change(old, "install")
    original = a.current()
    assert a.name == "holmes_research" and not a.matches()
    assert change(a, "install")["change"] == "改名 holmes-research → holmes_research"
    assert set(a.parse(a.current())[a.key]) == {"demo", a.name}
    assert a.matches() and change(a, "install")["change"] == "无变化"
    change(a, "uninstall")
    assert a.current() == raw
    a.path.write_bytes(original)
    change(a, "install")
    change(a, "rollback")
    assert a.current() == original
    change(a, "uninstall")
    assert json.loads(a.current()) == json.loads(raw)


@pytest.mark.parametrize("wrong", ["duplicate", "profile", "env", "case"])
def test_refuse_ambiguous_legacy(tmp_path, wrong):
    a = Adapter("bunny", tmp_path / "project", tmp_path / "user")
    a.path.parent.mkdir(parents=True)
    old = entry("minimax" if wrong == "profile" else "bunny")
    if wrong == "env":
        old["env"] = {"option": "value"}
    names = {"Holmes-Research" if wrong == "case" else a.legacy: old}
    if wrong == "duplicate":
        names[a.name] = entry("bunny")
    raw = json.dumps({a.key: names}).encode()
    a.path.write_bytes(raw)
    for op in ("install", "uninstall"):
        with pytest.raises(Refuse, match="NAME_CONFLICT"):
            a.preview(op)
    assert a.current() == raw
