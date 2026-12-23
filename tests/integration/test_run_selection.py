"""Offline adversarial selection tests. No network, real permissions or client database."""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from holmes_research_mcp.core import Service
from holmes_research_mcp.policy import ROOT_PROFILES, Refuse
from holmes_research_mcp.server import build

PRIMARY = "labone"
SECONDARY = "labtwo"
PROJECT = "sample-project"
A = "20260101-120000-operator-demo-a"
B = "20260101-120000-operator-demo-b"
RULES = "get_server_rules"


class Sandbox:
    def __init__(self):
        self.calls = []
        self.runs = [A, B]
        self.failure = None
        self.on_read = None

    def __call__(self, server, connect):
        sb = self

        class Connection:
            def call(self, op, **kw):
                sb.calls.append((server, op, kw))
                if op != "handoff_context":
                    raise AssertionError("unexpected fallback")
                if sb.on_read:
                    sb.on_read()
                if sb.failure:
                    raise Refuse(sb.failure)
                run = kw["run"]
                base = dict(project=kw["project"])
                if not run and len(sb.runs) != 1:
                    offset = kw.get("candidate_offset", 0)
                    entries = [
                        dict(
                            run=r,
                            project=PROJECT,
                            revision=3,
                            time="t",
                            actor="operator",
                            status="review",
                            read_ref="not-for-client",
                            secret="hidden",
                        )
                        for r in sb.runs[offset : offset + 8]
                    ]
                    ctx = dict(
                        base,
                        selection="AMBIGUOUS_RUN" if sb.runs else "NO_HANDOFF",
                        total=len(sb.runs),
                        entries=entries,
                        read_ref="internal",
                    )
                else:
                    run = run or sb.runs[0]
                    if run not in sb.runs:
                        raise Refuse("HANDOFF_NOT_FOUND")
                    ctx = dict(
                        base,
                        selection="SELECTED",
                        server=server,
                        run=run,
                        latest=3,
                        revision=3,
                        status="review",
                        read_ref="f" * 32,
                    )
                return dict(handoff_context=ctx)

        return Connection()


def client(tmp_path, profile="minimaxglobal"):
    sb = Sandbox()
    s = Service(profile, tmp_path, sb)
    s.db.configure_access([profile], [PRIMARY, SECONDARY], True)
    return s, sb


def read(s, run=None, project=PROJECT, server=PRIMARY, **kwargs):
    return s.call(RULES, server=server, project=project, run=run, **kwargs)


@pytest.mark.parametrize("profile", ROOT_PROFILES)
def test_choice_is_not_a_prompt(tmp_path, profile):
    s, sb = client(tmp_path, profile)
    app = build(s)

    def invoke(**args):
        return asyncio.run(app.call_tool(RULES, {"server": PRIMARY, "project": PROJECT, **args}))

    result = invoke()
    assert not result.isError
    data = result.structuredContent
    assert data["stop"] and data["status"] == "AMBIGUOUS_RUN"
    assert data["next_action"] == "ASK_USER"
    assert data["handoff_context"]["total"] == 2
    assert not any(k in str(data) for k in ("read_ref", "hidden", "append", "tat_id", "execution"))
    guess = invoke(run=B)
    assert guess.isError and guess.structuredContent["error_code"] == "RUN_SELECTION_REQUIRED"
    a, b = data["handoff_context"]["entries"]
    assert not {"choice_id", "approval_id"} & guess.structuredContent.keys()
    assert not s.db.pending()
    key = b["selection_id"]
    assert invoke(run=A, selection_id=key).isError
    assert invoke(run=B, approved=True).isError
    assert invoke(run=B, approval_id=key).isError
    assert invoke(run=B, project="other", selection_id=key).isError
    assert invoke(run=B + "-other", selection_id=key).isError
    assert len(sb.calls) == 1
    assert invoke(run=B, selection_id=key).structuredContent["handoff_context"]["run"] == B
    assert len(sb.calls) == 2
    assert not s.db.jobs() and not s.db.pending()
    assert not s.db.rows("SELECT * FROM requests")
    assert invoke(run=A, selection_id=a["selection_id"]).isError
    assert invoke(run=B, selection_id=key).isError
    assert len(sb.calls) == 2


@pytest.mark.parametrize(
    "bad,code",
    [
        ({"project": "bad/path"}, "BAD_PROJECT"),
        ({"project": None, "run": A}, "PROJECT_REQUIRED"),
        ({"project": "missing-project", "run": None}, "NO_HANDOFF"),
        ({"run": "missing"}, "BAD_RUN"),
        ({"run": A + "-unknown"}, "HANDOFF_NOT_FOUND"),
    ],
)
def test_no_fallback_on_failure(tmp_path, bad, code):
    s, sb = client(tmp_path)
    if code == "NO_HANDOFF":
        sb.runs = []
    failed = read(s, **bad)
    assert failed["stop"] and failed["error_code"] == code
    calls = len(sb.calls)
    assert read(s, A)["error_code"] == "LOOKUP_STOPPED"
    assert s.call(RULES, server=PRIMARY)["stop"]
    for name, args in [
        ("get_operation_logs", {}),
        ("list_files", {"path": "hrm-test"}),
        ("read_file", {"path": "hrm-test/a.txt"}),
        ("query_result", {"task_id": PRIMARY + "-" + "a" * 32}),
        ("execute_command", {"mode": "sync", "command": "pwd", "run_as": "root"}),
        ("execute_command", {"mode": "async", "command": "pwd", "purpose": "maintenance"}),
        ("upload_file", {}),
        ("download_file", {}),
        ("cancel_task", {}),
    ]:
        out = s.call(name, server=PRIMARY, request_id="stop-test", **args)
        assert out["stop"] and out["error_code"] == "LOOKUP_STOPPED"
    assert s.call("get_operation_logs")["stop"]
    assert len(sb.calls) == calls and not s.db.jobs()
    assert not s.db.pending()
    sb.runs = [A, B]  # corrected project has the original two runs
    assert read(s, A, selection_id=failed["correction_id"])["handoff_context"]["run"] == A
    assert not s.db.pending()


def test_cross_connection_and_server(tmp_path):
    s, sb = client(tmp_path)
    key = read(s)["handoff_context"]["entries"][0]["selection_id"]
    assert read(s, B, server=SECONDARY)["handoff_context"]["run"] == B
    assert read(s, A, server=SECONDARY, selection_id=key)["stop"]
    other = Service(s.profile, tmp_path, sb)
    other_key = read(other)["handoff_context"]["entries"][0]["selection_id"]
    assert other_key != key
    assert read(other, A, selection_id=key)["stop"]
    assert read(s, A, selection_id=other_key)["stop"]
    assert read(s, A, selection_id=key)["handoff_context"]["run"] == A
    assert read(other, A, selection_id=other_key)["handoff_context"]["run"] == A
    assert not s.db.pending()


def test_missing_or_bad_claim(tmp_path):
    s, sb = client(tmp_path)
    sb.runs = [A]
    assert read(s, "")["handoff_context"]["run"] == A
    sb.failure = "HANDOFF_VERSION"
    assert read(s, A)["error_code"] == "HANDOFF_VERSION"
    sb.failure = None
    assert read(s, A)["stop"]
    assert len(sb.calls) == 2


def test_more_than_eight(tmp_path):
    s, sb = client(tmp_path)
    sb.runs = [A + "-" + str(i) for i in range(11)]
    page1 = read(s, run="")["handoff_context"]
    assert len(page1["entries"]) == 8 and page1["next_offset"] == 8
    assert read(s, sb.runs[9])["stop"]
    assert read(s, candidate_offset=7)["error_code"] == "BAD_PAGE"
    page2 = read(s, candidate_offset=8)["handoff_context"]
    assert len(page2["entries"]) == 3 and page2["next_offset"] is None
    key = page2["entries"][1]["selection_id"]
    assert read(s, sb.runs[9], selection_id=key)["handoff_context"]["run"] == sb.runs[9]
    assert len(sb.calls) == 3


def test_race_ambiguity_before_guess(tmp_path):
    s, sb = client(tmp_path)
    entered = threading.Event()
    release = threading.Event()

    def hang():
        entered.set()
        assert release.wait(5)

    sb.on_read = hang
    with ThreadPoolExecutor(3) as pool:
        first = pool.submit(read, s)
        assert entered.wait(5)
        guess = pool.submit(read, s, A)
        cmd = pool.submit(
            s.call, "execute_command", server=PRIMARY, request_id="race", mode="sync", command="pwd"
        )
        release.set()
        assert first.result()["stop"]
        assert guess.result()["stop"]
        assert cmd.result()["stop"]
    assert len(sb.calls) == 1 and not s.db.jobs()


def test_parallel_empty_discovery_does_not_lock_correct_request(tmp_path):
    s, sb = client(tmp_path)
    app = build(s)
    probe = asyncio.run(app.call_tool(RULES, {}))
    assert probe.isError and not probe.structuredContent["lookup_started"]
    assert not sb.calls
    assert read(s, A)["handoff_context"]["run"] == A
    assert read(s)["stop"]
    asyncio.run(app.call_tool(RULES, {}))
    assert read(s, A)["stop"]
    assert len(sb.calls) == 2


def test_choice_does_not_allow_second_run_in_batch(tmp_path):
    s, sb = client(tmp_path)
    key = read(s)["handoff_context"]["entries"][0]["selection_id"]
    assert read(s, A, selection_id=key)["handoff_context"]["run"] == A
    assert s.call(
        "execute_command",
        server=PRIMARY,
        request_id="swap",
        mode="sync",
        command="pwd",
        handoff=dict(project=PROJECT, run=B),
    )["stop"]
    assert read(s, B)["stop"]
    assert len(sb.calls) == 2


def test_concurrent_sibling_cannot_be_selected(tmp_path):
    s, sb = client(tmp_path)
    rows = read(s)["handoff_context"]["entries"]
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda row: read(s, row["run"], selection_id=row["selection_id"]), rows)
        )
    assert sum("handoff_context" in result for result in results) == 1
    assert len(sb.calls) == 2 and not s.db.pending()


def test_stale_context_and_failure_do_not_leak(tmp_path):
    s, sb = client(tmp_path)
    key = read(s)["handoff_context"]["entries"][0]["selection_id"]
    sb.failure = "SSH_FAILED"
    out = read(s, A, selection_id=key)
    assert out["stop"] and out["error_code"] == "SSH_FAILED"
    sb.failure = None
    assert read(s, A, selection_id=key)["stop"]
    assert read(s, A)["stop"]
    assert len(sb.calls) == 2
    assert read(s, A, selection_id=out["correction_id"])["handoff_context"]["run"] == A
    assert not s.db.pending()


def test_new_run_only_after_choice_is_resolved(tmp_path):
    s, sb = client(tmp_path)
    key = read(s)["handoff_context"]["entries"][0]["selection_id"]
    params = dict(
        server=PRIMARY, handoff=dict(project=PROJECT, run=B + "-new", expected_revision=0)
    )
    with pytest.raises(Refuse):
        with s.guard.admit("execute_command", params):
            pytest.fail("unresolved selection")
    assert read(s, A, selection_id=key)["handoff_context"]["run"] == A
    # Test admission only. No task submission or transport.
    with s.guard.admit("execute_command", params):
        pass
    params["handoff"]["expected_revision"] = 2
    with pytest.raises(Refuse):
        with s.guard.admit("execute_command", params):
            pytest.fail("another existing run")
    assert len(sb.calls) == 2 and not s.db.jobs() and not s.db.pending()


def test_selection_never_permits_fallback_while_ambiguous(tmp_path):
    s, sb = client(tmp_path)
    page = read(s)["handoff_context"]
    assert page == read(s)["handoff_context"]
    for tool in (
        "get_operation_logs",
        "read_file",
        "list_files",
        "query_result",
        "upload_file",
        "download_file",
        "cancel_task",
        "execute_command",
    ):
        blocked = s.call(tool, server=PRIMARY, request_id="cannot-fallback")
        assert blocked["stop"] and blocked["error_code"] == "RUN_SELECTION_REQUIRED"
    assert len(sb.calls) == 1 and not s.db.jobs() and not s.db.pending()


@pytest.mark.parametrize(
    "bad",
    [
        {"server": SECONDARY},
        {"run": B},
        {"project": "elsewhere"},
        {"latest": 4},
        {"read_ref": None},
        {"read_only_history": True},
    ],
)
def test_invalid_selected_context_does_not_release_data(tmp_path, bad):
    s, sb = client(tmp_path)
    real = s.transport

    def corrupted(server, connect):
        conn = real(server, connect)
        source = conn.call

        def fetch(op, **kw):
            result = source(op, **kw)
            result["handoff_context"].update(bad, summary="not-for-client")
            return result

        conn.call = fetch
        return conn

    s.transport = corrupted
    data = read(s, A)
    assert data["stop"] and "not-for-client" not in str(data)
    assert read(s, B)["stop"] and len(sb.calls) == 1
    assert not s.db.pending()


@pytest.mark.parametrize("count", [1, 3, 8])
def test_unscoped_checks_use_the_configured_sites(monkeypatch, count):
    from holmes_research_mcp import selection

    # No assumed names, fixed pair, or real inventory.
    sites = {f"node{i}": None for i in range(count)}
    monkeypatch.setattr(selection, "SERVERS", sites)
    guard = selection.SelectionGuard()
    assert set(guard.locks) == set(sites)
    with guard.admit("get_operation_logs", {}):
        pass
    guard.fail_schema(None)
    assert set(guard.barriers) == set(sites)
    with pytest.raises(Refuse, match="LOOKUP_STOPPED"):
        with guard.admit("get_operation_logs", {}):
            pytest.fail("unfiltered request disclosed a stopped target")
