import pytest

from holmes_research_mcp import transport as t


@pytest.mark.parametrize("name,alias", [("labone", "lab-primary"), ("labtwo", "lab-secondary")])
def test_no_failover(monkeypatch, name, alias):
    calls = []

    def broken(args, *a):
        calls.append(args)
        raise t.Refuse("SSH_DISCONNECTED")

    monkeypatch.setattr(t, "site_options", lambda srv: [])
    monkeypatch.setattr(t, "execute", broken)
    monkeypatch.setattr(t, "check_agent", lambda: None)
    with pytest.raises(t.Refuse):
        t.SSH(name).call("status")
    assert len(calls) == 1 and calls[0][-2] == alias
    assert all(
        v in calls[0] for v in ("BatchMode=yes", "StrictHostKeyChecking=yes", "ForwardAgent=no")
    )


def test_deny():
    for name in ("x", "labone -oPort=1", "ubuntu@other"):
        with pytest.raises(t.Refuse):
            t.SSH(name)
    assert t.classify(b"Host key verification failed") == "SSH_HOST_KEY"
    assert t.classify(b"Permission denied (publickey)") == "SSH_AUTH"
