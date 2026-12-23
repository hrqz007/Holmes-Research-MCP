import asyncio
import json
import runpy
import sqlite3
from contextlib import closing

import pytest

from holmes_research_mcp import work
from holmes_research_mcp.adapters import PROJECTS
from holmes_research_mcp.core import TOOLS, Service
from holmes_research_mcp.policy import BASE
from holmes_research_mcp.server import build


def test_work_profile(tmp_path):
    def never_connect(*args):
        pytest.fail("unexpected connection")

    service = Service("kimiwork", tmp_path, never_connect)
    server = build(service)
    allowed = {"list_servers", "server_status"}
    assert {t.name for t in asyncio.run(server.list_tools())} == allowed
    assert not asyncio.run(server.call_tool("list_servers", {})).isError
    assert asyncio.run(server.call_tool("server_status", {"server": "other"})).isError
    for name in set(TOOLS) - allowed:
        assert service.call(name, server="labone")["error_code"] == "INVALID_ARGUMENTS"
        assert asyncio.run(server.call_tool(name, {})).isError
    assert len(asyncio.run(build(Service("minimax", tmp_path)).list_tools())) == len(TOOLS)


def test_audit_window(tmp_path):
    receipts = runpy.run_path(str(BASE / "scripts/client_evidence.py"))["receipts"]
    database = tmp_path / "本地 #1.db"
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("CREATE TABLE audit(id,at,profile,server,op,outcome,error,ms,private_data)")
        conn.executemany(
            "INSERT INTO audit VALUES(?,'now',?,NULL,?,'OK',NULL,0,'hidden')",
            [
                (1, "minimax", "list_servers"),
                (2, "bunny", "server_status"),
                (3, "manager", "server_status"),
                (4, "bunny", "read_file"),
                (5, "kimiwork", "list_servers"),
                (6, "codex", "server_status"),
            ],
        )
        conn.commit()
    rows = receipts(database, 1, 5)
    assert [r["id"] for r in rows] == [2, 5]
    assert "hidden" not in str(rows)
    with pytest.raises(ValueError):
        receipts(database, 3, 2)
    with pytest.raises(sqlite3.OperationalError):
        receipts(tmp_path / "missing.db", 0)
    assert not (tmp_path / "missing.db").exists()


def test_project_defaults():
    assert set(PROJECTS) == {"minimax", "bunny", "antigravity"}


def test_work_checks_registration_source_and_entry(tmp_path, monkeypatch):
    root = tmp_path / "插件"
    root.mkdir()
    listing = tmp_path / "hrm-status.json"
    manifest = root / "kimi.plugin.json"
    monkeypatch.setattr(work, "PLUGIN", root)
    monkeypatch.setattr(work, "MANIFEST", manifest)
    monkeypatch.setattr(work, "LISTING", listing)
    assert not work.registered()
    info = {
        "id": work.NAME,
        "market": "personal",
        "sourcePath": str(root),
        "pluginVersion": "0.1.0",
    }
    template = {
        "name": work.NAME,
        "version": "0.1.0",
        "interface": {"hostKind": "local"},
        "mcpServers": {work.NAME: work.spec()},
    }
    listing.write_text(json.dumps(info))
    manifest.write_text(json.dumps(template))
    assert work.registered()
    listing.write_text(json.dumps({**info, "sourcePath": str(tmp_path)}))
    assert not work.registered()
    listing.write_text(json.dumps(info))
    template["mcpServers"][work.NAME]["enabledTools"].append("execute_command")
    manifest.write_text(json.dumps(template))
    assert not work.registered()
