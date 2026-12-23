import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from holmes_research_mcp import transport
from holmes_research_mcp.core import Service
from holmes_research_mcp.files import transfer
from holmes_research_mcp.policy import Refuse, local, now, remote


class Fake:
    submissions = []

    def __init__(self, srv, connect):
        self.srv = srv

    def call(self, action, **p):
        if action == "start":
            self.submissions.append(p)
            return {"status": "RUNNING"}
        raise Refuse("SSH_DISCONNECTED")


@pytest.fixture
def service(tmp_path):
    Fake.submissions.clear()
    return Service("kimi", tmp_path, Fake)


BASE = dict(
    server="labone",
    mode="async",
    request_id="example-01",
    command="echo one",
    workdir="hrm-test",
    timeout_seconds=5,
)


def propose(service, p=BASE):
    r = service.call("execute_command", **p)
    assert r["error_code"] == "APPROVAL_REQUIRED"
    return r["approval_id"]


def test_no_approval_by_tool(service):
    assert (
        service.call("execute_command", **BASE, approved=True)["error_code"] == "INVALID_ARGUMENTS"
    )
    aid = propose(service)
    assert service.db.review(aid)["parameters"] == BASE
    assert service.db.pending()[0]["approval"] == aid
    assert propose(service) == aid
    assert not Fake.submissions
    service.db.decide(aid, False)
    assert service.call("execute_command", **BASE)["error_code"] == "DENIED"
    with pytest.raises(Refuse):
        service.db.decide(aid, True)


def test_expiry(service):
    aid = propose(service)
    service.db.decide(aid, True)
    with service.db.transaction() as c:
        c.execute("UPDATE requests SET expires=0")
    assert service.call("execute_command", **BASE)["error_code"] == "EXPIRED"
    assert not Fake.submissions


def test_binding_and_once(service):
    aid = propose(service)
    service.db.decide(aid, True)
    for change in (
        dict(command="echo two"),
        dict(server="labtwo"),
        dict(timeout_seconds=6),
        dict(workdir="hrm-test/x"),
        dict(mode="sync"),
    ):
        assert (
            service.call("execute_command", **dict(BASE, **change))["error_code"]
            == "REQUEST_CONFLICT"
        )
    another = Service("codex", service.db.home, Fake)
    assert another.call("execute_command", **BASE)["error_code"] == "REQUEST_CONFLICT"
    with ThreadPoolExecutor(8) as pool:
        responses = list(
            pool.map(
                lambda _: Service("kimi", service.db.home, Fake).call("execute_command", **BASE),
                range(16),
            )
        )
    assert len(Fake.submissions) == 1 and len({r["task_id"] for r in responses}) == 1
    assert sum(bool(r.get("replayed")) for r in responses) == 15
    task = responses[0]["task_id"]
    for name in ("query_result", "cancel_task"):
        assert (
            another.call(name, server="labtwo", task_id=task, request_id="cancel")["error_code"]
            == "TASK_NOT_FOUND"
        )
    lost = another.call("query_result", server="labone", task_id=task)
    assert lost["status"] == "UNKNOWN" and lost["error_code"] == "SSH_DISCONNECTED"
    assert len(Fake.submissions) == 1
    assert service.db.jobs()[0]["state"] == "UNKNOWN"
    assert service.db.logs(profile="kimi", task_id=task, since="2000", until=now())
    assert "echo one" not in json.dumps(service.db.logs())


def test_parallel_slot(service):
    another = Service("codex", service.db.home, Fake)
    jobs = [(service, BASE), (another, dict(BASE, request_id="second"))]
    for client, p in jobs:
        client.db.decide(propose(client, p), True)
    with ThreadPoolExecutor(2) as pool:
        out = list(pool.map(lambda pair: pair[0].call("execute_command", **pair[1]), jobs))
    assert len(Fake.submissions) == 1 and any(r["error_code"] == "ASYNC_LIMIT" for r in out)
    service.db.configure("labone", "projects/demo", 2, 6)
    assert service.db.settings("labone")["slots"] == 2
    assert service.call("execute_command", **BASE)["error_code"] == "OUTSIDE_PROJECT"


def test_transaction_crash(service):
    service.db.decide(propose(service), True)
    # Simulate process disappearance immediately after durable reservation.
    before = service.db.reserve("kimi", "execute_command", BASE, "hrm-test", None)
    again = Service("kimi", service.db.home, Fake).call("execute_command", **BASE)
    assert (
        again["task_id"] == before["task_id"]
        and again["status"] == "UNKNOWN"
        and not Fake.submissions
    )


@pytest.mark.parametrize(
    "bad",
    [
        "/etc/passwd",
        "hrm-test/../foo",
        "hrm-test/.ssh/a",
        "hrm-test/token.txt",
        "hrm-test/foo.pem",
        "hrm-test/NUL.txt",
        "hrm-test/X::$DATA",
        "hrm-test/con",
        "hrm-test/.. ",
        "hrm-test/a\\..\\x",
        "hrm-test/.env",
        "hrm-test/config.toml",
        "hrm-test2/abc",
        "hrm-test/id_ed25519",
        "hrm-test/中\n文",
        "//share/x",
        "hrm-test/PROGRA~1",
        "hrm-test/key.key",
        "hrm-test/x\u202eexe",
    ],
)
def test_paths(bad):
    with pytest.raises(Refuse):
        remote(bad, "hrm-test")


def test_junction(tmp_path):
    folder = tmp_path / "test"
    folder.mkdir()
    link = tmp_path / "linked"
    # PowerShell's New-Item is used only to construct a real temporary junction.
    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "New-Item -ItemType Junction -Path $env:HRM_LINK -Target $env:HRM_FOLDER -ErrorAction Stop | Out-Null",
        ],
        env=dict(os.environ, HRM_LINK=str(link), HRM_FOLDER=str(folder)),
        check=True,
    )
    with pytest.raises(Refuse, match="REPARSE_POINT"):
        local(tmp_path, "linked/test.txt", False)


def test_hardlink(tmp_path):
    (tmp_path / "first").write_bytes(b"sample")
    os.link(tmp_path / "first", tmp_path / "copy")
    with pytest.raises(Refuse):
        local(tmp_path, "copy", True)


def test_secret_and_output(service):
    for cmd in (
        "echo password=FAKE_HRM_TEST",
        "cat .env",
        "echo sk-" + "1234567890ABCDE",
        "echo 'a\0'",
        "cat ~/.ssh/id_rsa",
    ):
        assert (
            service.call("execute_command", **dict(BASE, command=cmd))["error_code"]
            == "UNSAFE_COMMAND"
        )
    assert not service.db.pending()
    assert "FAKE_HRM_TEST" not in json.dumps(service.db.logs())
    assert b"FAKE_HRM_TEST" not in service.db.path.read_bytes()


def test_agent(monkeypatch):
    def absent(*args, **kwargs):
        return subprocess.CompletedProcess([], 2)

    monkeypatch.setattr(subprocess, "run", absent)
    with pytest.raises(Refuse, match="SSH_AGENT_UNAVAILABLE"):
        transport.check_agent()


def test_remote_shell_never_sees_paths(monkeypatch):
    monkeypatch.setattr(transport, "site_options", lambda s: [])
    payload = "hrm-test/$(echo injected); 'foo'"

    def run(args, data, timeout, cwd=None):
        assert payload not in " ".join(args)
        assert json.loads(data)["path"] == payload
        return b'{"target":["labone","compute-a","ubuntu"]}'

    monkeypatch.setattr(transport, "check_agent", lambda: None)
    monkeypatch.setattr(transport, "execute", run)
    assert transport.SSH("labone").call("read", path=payload) == {}


def test_broken_sftp(tmp_path):
    class Broken:
        def call(self, *args, **kwargs):
            return {}

        def transfer(self, nonce, upload, folder):
            (folder / "payload").write_bytes(b"partial")
            raise Refuse("SSH_DISCONNECTED")

    with pytest.raises(Refuse):
        transfer(
            Broken(), tmp_path, dict(local_path="result", remote_path="hrm-test/out"), False, None
        )
    assert list(tmp_path.iterdir()) == []


def test_changed_upload(service):
    p = service.db.home / "exchange/labone/file"
    p.write_bytes(b"old")
    data = dict(local_path="file", remote_path="hrm-test/data", request_id="copy1", server="labone")
    aid = service.call("upload_file", **data)["approval_id"]
    service.db.decide(aid, True)
    p.write_bytes(b"new")
    assert service.call("upload_file", **data)["error_code"] == "REQUEST_CONFLICT"
    assert service.call("upload_file", **dict(data, server="labtwo"))["error_code"] == "NOT_FOUND"


def test_no_cross_server_id(service):
    assert (
        service.call("execute_command", **dict(BASE, server="wrong"))["error_code"]
        == "INVALID_ARGUMENTS"
    )
    propose(service)
    assert (
        service.call("execute_command", **dict(BASE, server="labtwo"))["error_code"]
        == "REQUEST_CONFLICT"
    )


def test_no_command_record(service):
    r = propose(service)
    raw = service.db.rows("SELECT details FROM requests WHERE approval=?", r)[0]["details"]
    assert b"echo one" not in raw
    service.db.decide(r, True)
    assert service.db.rows("SELECT details FROM requests")[0]["details"] is None
