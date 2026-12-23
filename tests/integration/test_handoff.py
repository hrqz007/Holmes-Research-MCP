"""本机隔离验证。使用假的传输层，不操作真实任务。"""

import asyncio

import pytest

from holmes_research_mcp.core import Service
from holmes_research_mcp.handoff import coordinates, validate
from holmes_research_mcp.policy import ROOT_PROFILES, validate_command
from holmes_research_mcp.server import build

RUN = "20260101-191300-holmes-relay"
INFO = dict(
    project="hrm-handoff-check",
    run=RUN,
    goal="验证交接",
    expected_revision=0,
    summary="核对状态",
    next_step="查结果",
)
CMD = dict(server="labone", request_id="test-001", mode="async", command="/usr/bin/id -u")


@pytest.mark.parametrize("profile", ROOT_PROFILES)
def test_opt_in(tmp_path, profile):
    starts = []

    class Fake:
        def __init__(self, *_):
            pass

        def call(self, operation, **args):
            assert operation == "start"
            starts.append(args)
            return {"status": "SUCCEEDED", "exit_code": 0}

    service = Service(profile, tmp_path, Fake)
    app = build(service)

    def invoke(**kw):
        return asyncio.run(
            app.call_tool("execute_command", dict(CMD, handoff=INFO) | kw)
        ).structuredContent

    guide = service.call("get_server_rules", server="labone")["handoff"]
    assert "--server labone list" in guide["list"]
    validate_command(
        guide["append"]
        + """ <<'JSON'
{"actor":"kimi","event_id":"demo01","expected_revision":0,"status":"review","summary":"只读","next_step":"复查","goal":"验证"}
JSON"""
    )
    assert invoke()["error_code"] == "EXPERIMENT_ACCESS_DISABLED"
    service.db.configure_access([profile], ["labone"], True)
    for bad in (
        {"actor": "operator"},
        {"actor": "reviewer"},
        {"project": "../test"},
        {"goal": "API_KEY=example"},
        {"expected_revision": -1},
    ):
        assert invoke(handoff=INFO | bad)["error_code"]
    assert invoke(purpose="maintenance")["error_code"] == "INVALID_ARGUMENTS"
    assert not starts
    assert invoke()["exit_code"] == 0
    assert invoke()["replayed"]
    assert invoke(handoff=INFO | {"goal": "其他"})["error_code"] == "REQUEST_CONFLICT"
    assert len(starts) == 1
    data = starts[0]["handoff"]["data"]
    assert data["event_id"] == CMD["request_id"] and data["status"] == "planned"
    assert (
        data["actor"]
        == {"kimiworklab": "kimi", "minimaxglobal": "minimax", "antigravityglobal": "antigravity"}[
            profile
        ]
    )
    assert (
        service.call("execute_command", **CMD, timeout_seconds=20)["error_code"]
        == "HANDOFF_REQUIRED"
    )
    assert invoke(mode="sync", request_id="brief")["exit_code"] == 0
    assert (
        service.call(
            "execute_command",
            **CMD
            | {
                "request_id": "legacy",
                "workdir": "hrm-test",
                "timeout_seconds": 20,
                "purpose": "maintenance",
            },
        )["status"]
        == "SUCCEEDED"
    )
    assert "handoff" not in starts[-1]
    assert (
        Service("minimax", tmp_path, Fake).call("execute_command", **CMD, handoff=INFO)[
            "error_code"
        ]
        == "INVALID_ARGUMENTS"
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"task_id": "labtwo-" + "f" * 32},
        {"event_id": "../../x"},
        {"marker": "value"},
        {"summary": "authorization: fake"},
        {"artifacts": ["../../x"]},
        {"artifacts": [".ssh/example"]},
        {"artifacts": ["runs/x/labtwo/summary.md"]},
        {"summary": "x\n# title"},
        {"expected_revision": True},
        {"goal": " "},
        {"assignee": "stranger"},
        {"command": "echo hi"},
    ],
)
def test_validate(bad):
    base = dict(
        actor="operator",
        event_id="e1",
        goal="验证",
        summary="已检查",
        next_step="复核",
        expected_revision=0,
        status="review",
    )
    validate(base, "labone")
    with pytest.raises(ValueError):
        validate(base | bad, "labone")


def test_coordinates():
    coordinates("lab-01", RUN)
    for name, run in [
        ("..", RUN),
        ("x", "20260231-230000-operator-id"),
        ("a", "other"),
        ("x", RUN + "/other"),
    ]:
        with pytest.raises(ValueError):
            coordinates(name, run)


def test_fail_closed(tmp_path):
    class Fake:
        def __init__(self, *_):
            pass

        def call(self, op, **kw):
            return dict(
                status="FAILED",
                command_started=False,
                handoff_error="REVISION_CONFLICT",
                exit_code=None,
            )

    s = Service("minimaxglobal", tmp_path, Fake)
    s.db.configure_access([s.profile], ["labone"], True)
    x = s.call("execute_command", **CMD, handoff=INFO, timeout_seconds=20)
    assert (
        x["status"] == "FAILED"
        and x["error_code"] == "REVISION_CONFLICT"
        and not x["command_started"]
    )
    assert s.db.job("labone", x["task_id"])["state"] == "FAILED"
    retry = s.call("execute_command", **CMD, handoff=INFO, timeout_seconds=20)
    assert retry["replayed"] and retry["error_code"] == "REVISION_CONFLICT"


def test_common_contract():
    from holmes_research_mcp.handoff import AUTHORS, FIELDS, HOSTS, STATES
    from holmes_research_mcp.policy import SERVERS
    from holmes_research_mcp.transport import local_contract

    assert HOSTS == {k: v[1] for k, v in SERVERS.items()}
    for server in SERVERS:
        info = local_contract(server)
        assert info["format"] == 1
        assert set(info["actors"]) == AUTHORS
        assert set(info["fields"]) == FIELDS
        assert set(info["statuses"]) == STATES
        for name in ("list", "info", "append", "show", "jobs"):
            assert f"--server {server} {name}" in info[name]
            validate_command(info[name])
        assert all(len(value) == 64 for value in info["sha256"].values())


@pytest.mark.parametrize("profile", ROOT_PROFILES)
def test_cold_start_contract(tmp_path, profile):
    """启动和桌面入口同一 stdio 进程，仅读离线规范，使用隔离的 Windows 状态目录。"""
    import sys

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from holmes_research_mcp.policy import BASE, SERVERS
    from holmes_research_mcp.transport import local_contract

    args = ["-I", "-m", "holmes_research_mcp", "--profile", profile]
    if profile == "kimiworklab":
        args = ["-I", "-S", str(BASE / "scripts/kimi_lab_stdio.py")]
    spec = StdioServerParameters(
        command=sys.executable, args=args, env={"LOCALAPPDATA": str(tmp_path), "PYTHONUTF8": "1"}
    )

    async def probe():
        async with stdio_client(spec) as streams, ClientSession(*streams) as session:
            await session.initialize()
            tools = {t.name: t for t in (await session.list_tools()).tools}
            assert len(tools) == 11
            assert "handoff" in tools["execute_command"].inputSchema["properties"]
            fields = tools["get_server_rules"].inputSchema["properties"]
            assert {"project", "run", "candidate_offset", "selection_id"} <= fields.keys()
            status = await session.call_tool("list_servers", {})
            assert status.structuredContent["research_policy"] == "run-choice-chat-v2"
            for server in SERVERS:
                result = await session.call_tool("get_server_rules", {"server": server})
                assert not result.isError
                assert result.structuredContent["handoff"] == local_contract(server)
                assert result.structuredContent["experiment_access"] is False

    asyncio.run(probe())
