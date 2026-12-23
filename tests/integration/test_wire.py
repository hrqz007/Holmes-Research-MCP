import json
import subprocess
import sys


def test_only_jsonrpc_on_stdout():
    messages = [
        dict(
            id=1,
            method="initialize",
            params=dict(
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo=dict(name="wire", version="1"),
            ),
        ),
        dict(method="notifications/initialized"),
        dict(id=2, method="tools/list"),
        dict(id=3, method="tools/call", params=dict(name="list_servers", arguments={})),
        dict(
            id=4,
            method="tools/call",
            params=dict(
                name="execute_command",
                arguments=dict(server="labone", approved=True, command="password=HRM_FAKE_WIRE"),
            ),
        ),
    ]
    import threading

    results = {}
    with subprocess.Popen(
        [sys.executable, "-I", "-m", "holmes_research_mcp", "--profile", "diagnostic"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as p:
        watchdog = threading.Timer(25, p.kill)
        watchdog.start()
        try:
            for message in messages:
                p.stdin.write((json.dumps(dict(message, jsonrpc="2.0")) + "\n").encode())
                p.stdin.flush()
                if "id" not in message:
                    continue
                raw = p.stdout.readline()
                assert b"HRM_FAKE_WIRE" not in raw
                reply = json.loads(raw)
                assert reply["jsonrpc"] == "2.0" and reply["id"] == message["id"]
                results[reply["id"]] = reply["result"]
            p.stdin.close()
            p.wait(timeout=10)
            assert p.returncode == 0 and not p.stdout.read()
            assert b"HRM_FAKE_WIRE" not in p.stderr.read()
        finally:
            watchdog.cancel()
            if p.poll() is None:
                p.kill()
    assert len(results[2]["tools"]) == 11 and results[4]["isError"] and not results[3]["isError"]
