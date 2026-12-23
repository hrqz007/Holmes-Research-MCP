import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from holmes_research_mcp.adapters import GLOBAL_CLIENTS, GlobalAdapter
from holmes_research_mcp.core import Service
from holmes_research_mcp.policy import ROOT_PROFILES, Refuse
from holmes_research_mcp.server import build


@pytest.mark.parametrize("client", GLOBAL_CLIENTS)
@pytest.mark.parametrize("raw", [b"", b'{"mcpServers":{"old":{"command":"private"}}}'])
def test_user_install(tmp_path, monkeypatch, client, raw):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    a = GlobalAdapter(client, tmp_path / "data")
    a.path.parent.mkdir(parents=True)
    a.path.write_bytes(raw)
    preview = a.preview("install")
    assert "private" not in str(preview)
    a.apply("install", preview["revision"])
    assert a.matches()
    assert a.preview("install")["change"] == "无变化"
    assert (b"private" in raw) == (b"private" in a.current())
    a.apply("rollback", a.preview("rollback")["revision"])
    assert a.current() == raw
    a.path.write_bytes(b'{"mcpServers":{"holmes_research":{"command":"other"}}}')
    with pytest.raises(Refuse, match="NAME_CONFLICT"):
        a.preview("install")


def test_scope():
    for c in ("codex", "kimi", "bunny", "kimiwork"):
        with pytest.raises(Refuse):
            GlobalAdapter(c)


@pytest.mark.parametrize("profile", ROOT_PROFILES)
def test_remote_authority(tmp_path, profile):
    executed = []

    class Fake:
        def __init__(self, *args):
            pass

        def call(self, action, **p):
            assert action == "start"
            executed.append(p["run_as"])
            return {"status": "SUCCEEDED", "exit_code": 0}

    s = Service(profile, tmp_path, Fake)
    app = build(s)
    params = dict(server="labone", command="id -u", request_id="probe", run_as="root")

    def invoke(**kw):
        return asyncio.run(app.call_tool("execute_command", {**params, **kw})).structuredContent

    assert invoke()["error_code"] == "EXPERIMENT_ACCESS_DISABLED"
    s.db.configure_access([profile], ["labone"], True)
    assert invoke(server="labtwo")["error_code"] == "EXPERIMENT_ACCESS_DISABLED"
    assert invoke(approved=True)["error_code"] == "INVALID_ARGUMENTS"
    assert invoke(run_as="other")["error_code"] == "INVALID_ARGUMENTS"
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda _: invoke(), range(8)))
    assert len(executed) == 1 and executed[0] == "root"
    assert invoke()["replayed"]
    assert invoke(run_as="ubuntu")["error_code"] == "REQUEST_CONFLICT"
    params.pop("run_as")
    assert invoke(request_id="regular")["status"] == "SUCCEEDED"
    assert executed[-1] == "ubuntu"
    s.db.configure_access([profile], ["labone"], False)
    assert invoke(request_id="denied")["error_code"] == "EXPERIMENT_ACCESS_DISABLED"
    assert len(executed) == 2
    assert not s.db.pending()
    assert (
        Service("minimax", tmp_path, Fake).call("execute_command", **params, run_as="root")[
            "error_code"
        ]
        == "INVALID_ARGUMENTS"
    )


def test_project_precedence(tmp_path, monkeypatch):
    from holmes_research_mcp.adapters import Adapter, effective_adapter, has_global

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    current = GlobalAdapter("minimax", tmp_path / "data")
    current.apply("install", current.preview("install")["revision"])
    assert has_global("bunny") and has_global("minimax")
    assert not has_global("antigravity") and not has_global("codex")
    workspace = tmp_path / "empty"
    for profile in ("bunny", "minimax"):
        assert effective_adapter(profile, workspace).profile == "minimaxglobal"
    assert not workspace.exists()
    old = Adapter("bunny", workspace, tmp_path / "data")
    old.apply("install", old.preview("install")["revision"])
    assert effective_adapter("bunny", workspace).profile == "bunny"
    old.apply("uninstall", old.preview("uninstall")["revision"])
    assert effective_adapter("bunny", workspace).profile == "minimaxglobal"


def test_access_persists_but_never_crosses_installations(tmp_path, monkeypatch):
    from holmes_research_mcp import storage

    db = storage.Store(tmp_path)
    db.configure_access(["kimiworklab"], ["labone"], True)
    reopened = storage.Store(tmp_path)
    assert reopened.access("kimiworklab", "labone")
    assert not reopened.access("kimiworklab", "labtwo")
    assert not reopened.access("kimiwork", "labone")
    with pytest.raises(Refuse):
        reopened.configure_access(["minimaxglobal", "codex"], ["labone"], True)
    assert not reopened.access("minimaxglobal", "labone")
    monkeypatch.setattr(storage, "BASE", tmp_path / "another")
    assert not reopened.access("kimiworklab", "labone")


def test_grant_does_not_auto_approve_transfers(tmp_path):
    s = Service("antigravityglobal", tmp_path)
    s.db.configure_access([s.profile], ["labone"], True)
    out = s.call(
        "download_file",
        server="labone",
        request_id="isolated",
        remote_path="hrm-test/readme.txt",
        local_path="readme.txt",
    )
    assert out["error_code"] == "APPROVAL_REQUIRED"
    assert len(s.db.pending()) == 1


def test_lab_listing_has_own_fixed_launcher():
    from holmes_research_mcp.core import TOOLS
    from holmes_research_mcp.work import spec

    assert spec(True)["args"][2].endswith("/scripts/kimi_lab_stdio.py")
    assert spec(False)["args"][2].endswith("/scripts/kimi_work_stdio.py")
    assert set(spec(True)["enabledTools"]) == set(TOOLS)
    assert set(spec(False)["enabledTools"]) == {"list_servers", "server_status"}


def test_filtered_receipts(tmp_path):
    import runpy

    from holmes_research_mcp.policy import BASE
    from holmes_research_mcp.storage import Store, audit

    load = runpy.run_path(str(BASE / "scripts" / "client_evidence.py"))["identity_receipts"]
    db = Store(tmp_path)
    with db.transaction() as con:
        for rid, profile in [
            ("HRM-BCG-01", "minimaxglobal"),
            ("private", "minimaxglobal"),
            ("HRM-BCG-02", "manager"),
        ]:
            audit(
                con,
                profile,
                "labone",
                "execute_command",
                rid,
                {"status": "SUCCEEDED", "task_id": "labone-" + "f" * 32, "exit_code": 0},
                paths="hidden",
            )
    rows = load(db.path, 0, 3)
    assert len(rows) == 1 and rows[0]["rid"] == "HRM-BCG-01" and rows[0]["exit_code"] == 0
    assert "hidden" not in str(rows)
