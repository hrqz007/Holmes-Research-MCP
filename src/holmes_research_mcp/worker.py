"""Transient stdlib-only Ubuntu worker, loaded from trusted local source over SSH."""

import hashlib
import json
import os
import pwd
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/home/ubuntu/research-lab")


def timestamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def require(ok, code="IDENTITY_MISMATCH"):
    if not ok:
        raise ValueError(code)


def status():
    mem = {
        k: int(v.strip().split()[0])
        for k, v in (line.split(":") for line in Path("/proc/meminfo").read_text().splitlines())
    }
    disk = shutil.disk_usage(ROOT)
    cpu = next(
        (
            s.split(":", 1)[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
        "unknown",
    )
    system = next(
        line[12:].strip('"')
        for line in Path("/etc/os-release").read_text().splitlines()
        if line.startswith("PRETTY_NAME=")
    )
    return dict(
        hostname=socket.gethostname(),
        user=pwd.getpwuid(os.getuid()).pw_name,
        os=system,
        cpu=cpu,
        cores=os.cpu_count(),
        load=os.getloadavg(),
        ssh="CONNECTED",
        memory_mib=dict(
            total=mem["MemTotal"] // 1024,
            used=(mem["MemTotal"] - mem["MemAvailable"]) // 1024,
            available=mem["MemAvailable"] // 1024,
        ),
        disk_bytes=dict(total=disk.total, used=disk.used, free=disk.free),
        detected_at=timestamp(),
    )


DIR = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY


def directory(path, create=False):
    fd = os.open(ROOT, DIR)
    if path == "":
        return fd
    for part in path.split("/"):
        require(part not in ("", ".", ".."), "PATH_DENIED")
        if create:
            try:
                os.mkdir(part, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
        try:
            child = os.open(part, DIR, dir_fd=fd)
        except (NotADirectoryError, OSError) as e:
            if e.errno in (20, 40):
                raise ValueError("LINK_DENIED") from None
            raise
        os.close(fd)
        fd = child
        if create:
            st = os.fstat(fd)
            require(st.st_uid == os.getuid() and st.st_mode & 0o077 == 0, "UNSAFE_STAGING")
    return fd


def regular(fd, name):
    require(name not in ("", ".", "..") and "/" not in name, "PATH_DENIED")
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "LINK_DENIED")
    f = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
    st = os.fstat(f)
    require(
        (st.st_dev, st.st_ino) == (info.st_dev, info.st_ino) and st.st_nlink == 1, "LINK_DENIED"
    )
    return os.fdopen(f, "rb")


def page(f, start, limit, binary_ok=False):
    size = os.fstat(f.fileno()).st_size
    f.seek(max(0, start - 512))
    pos = f.tell()
    chunk = f.read(limit + 1024)
    data = chunk[start - pos : start - pos + limit]
    if not binary_ok:
        require(b"\0" not in chunk, "BINARY_FILE")
        try:
            chunk.decode("utf8")
        except UnicodeDecodeError as e:
            require(e.start < 4 or e.end == len(chunk), "BINARY_FILE")
    return dict(
        text=data.decode("utf8", "replace"),
        size=size,
        next_offset=start + len(data),
        truncated=start + len(data) < size,
        context=chunk.decode("utf8", "replace"),
    )


def list_files(r):
    d = directory(r["path"])
    names = sorted(os.listdir(d))
    start = r["offset"]
    items = []
    for n in names[start : start + r["limit"]]:
        if n.startswith("."):
            continue
        st = os.stat(n, dir_fd=d, follow_symlinks=False)
        if stat.S_ISDIR(st.st_mode):
            kind = "directory"
        elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
            kind = "file"
        else:
            continue
        items.append(dict(name=n, type=kind, size=st.st_size))
    end = min(len(names), start + r["limit"])
    return dict(entries=items, next_offset=end, more=end < len(names))


def scan_text(f, pattern):
    """Check the complete UTF-8 document before disclosing even a page."""
    import codecs

    st = os.fstat(f.fileno())
    require(st.st_size <= 32 * 1024 * 1024, "TEXT_TOO_LARGE")
    decoder = codecs.getincrementaldecoder("utf-8")()
    guard = re.compile(pattern)
    tail = ""
    while True:
        data = f.read(65536)
        try:
            chunk = decoder.decode(data, final=not data)
        except UnicodeDecodeError:
            raise ValueError("BINARY_FILE") from None
        require("\0" not in chunk, "BINARY_FILE")
        require(not guard.search(tail + chunk), "SENSITIVE_CONTENT")
        if not data:
            break
        tail = chunk[-1024:]
    return st.st_mtime_ns


def files(r):
    action = r["op"]
    if action == "list":
        return list_files(r)
    parent, name = r["path"].rsplit("/", 1)
    fd = directory(parent)
    if action == "read":
        with regular(fd, name) as f:
            before = scan_text(f, r["guard"])
            result = page(f, r["offset"], r["limit"], True)
            require(before == os.fstat(f.fileno()).st_mtime_ns, "SOURCE_CHANGED")
            return result
    nonce = r["nonce"]
    require(re.fullmatch("[a-f0-9]{32}", nonce), "BAD_NONCE")
    base = directory(".hrm/transfers", True)
    if action == "file_prepare":
        os.mkdir(nonce, 0o700, dir_fd=base)
    stage = os.open(nonce, DIR, dir_fd=base)
    if action == "file_clean":
        try:
            os.unlink("payload", dir_fd=stage)
        except FileNotFoundError:
            pass
        os.rmdir(nonce, dir_fd=base)
        return {}
    if action == "file_prepare":
        if r["upload"]:
            try:
                os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                return {}
            raise ValueError("EXISTS")
        with (
            regular(fd, name) as src,
            os.fdopen(
                os.open("payload", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=stage), "wb"
            ) as f,
        ):
            before = os.fstat(src.fileno())
            shutil.copyfileobj(src, f, 1024 * 1024)
            f.flush()
            os.fsync(f.fileno())
            after = os.fstat(src.fileno())
            require(
                (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
                "SOURCE_CHANGED",
            )
    with regular(stage, "payload") as src:
        result = dict(
            sha256=hashlib.file_digest(src, "sha256").hexdigest(),
            size=os.fstat(src.fileno()).st_size,
        )
        if action == "file_publish":
            require(result == r["proof"], "INTEGRITY")
            os.fsync(src.fileno())
            os.link("payload", name, src_dir_fd=stage, dst_dir_fd=fd, follow_symlinks=False)
            os.unlink("payload", dir_fd=stage)
            os.fsync(fd)
    return result


# Job files are addressed relative to the already opened, private job directory.
def atomic(name, record):
    tmp = "." + name + "-" + str(os.getpid())
    with open(tmp, "x", encoding="utf8") as f:
        json.dump(record, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, name)
    os.fsync(jobfd)


def read_record(name):
    with regular(jobfd, name) as f:
        return json.load(f)


def proc(pid, sudo=False):
    # comm may contain spaces and parentheses. Field 22 is the kernel start tick.
    root = Path("/proc") / str(pid)
    fields = (root / "stat").read_text().rsplit(")", 1)[1].split()
    # sudo has effective uid 0, but the login user still owns its real uid and
    # can signal it. Only accept that exception for our own unreaped sudo child.
    require(fields[0] not in ("Z", "X"), "PROCESS_GONE")
    if root.stat().st_uid != os.getuid():
        require(sudo and (root / "comm").read_text().strip() == "sudo", "PROCESS_GONE")
        uids = next(
            (
                s.split()[1:]
                for s in (root / "status").read_text().splitlines()
                if s.startswith("Uid:")
            ),
            [],
        )
        require(uids[:2] == [str(os.getuid()), "0"], "PROCESS_GONE")
    return dict(
        pid=pid,
        **({"sudo": True} if sudo else {}),
        owner=os.getuid(),
        ppid=int(fields[1]),
        pgid=int(fields[2]),
        sid=int(fields[3]),
        ticks=int(fields[19]),
        boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
    )


def monitor_id(pid):
    data = proc(pid)
    # SSH exits after submit. Only the monitor is reparented to init.
    del data["ppid"]
    return data


def alive(identity, worker=True):
    try:
        child = identity["child"]
        monitor = identity["monitor"]
        return (
            child["pid"] == child["pgid"] == child["sid"]
            and child["ppid"] == monitor["pid"]
            and proc(child["pid"], child.get("sudo", False)) == child
            and (not worker or monitor_id(monitor["pid"]) == monitor)
        )
    except (OSError, ValueError, KeyError, IndexError):
        return False


def command_argv(r):
    argv = ["/bin/bash", "--noprofile", "--norc", "-c", r["command"]]
    if r.get("run_as", "ubuntu") == "root":
        require(
            r["profile"] in ("minimaxglobal", "antigravityglobal", "kimiworklab"), "INVALID_SCOPE"
        )
        # Non-interactive only. No password, shell concatenation or change to sudoers.
        return ["/usr/bin/sudo", "-n", "-H", "-u", "root", "--", *argv]
    require(r.get("run_as", "ubuntu") == "ubuntu", "INVALID_SCOPE")
    return argv


def supervise(r, work):
    start = timestamp()
    # Only this parent can signal its own still unreaped child group. A query never signals a PID.
    with open("stdout", "xb") as out, open("stderr", "xb") as err, open("events", "x") as events:
        child = subprocess.Popen(
            command_argv(r),
            cwd=f"/proc/self/fd/{work}",
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            close_fds=True,
            shell=False,
        )
        deadline = time.monotonic() + r["timeout_seconds"]
        identity = None
        try:
            identity = dict(
                child=proc(child.pid, r.get("run_as") == "root"),
                monitor=monitor_id(os.getpid()),
                marker=r["marker"],
            )
            atomic("identity", identity)
        except (ValueError, FileNotFoundError):
            pass  # Very short commands can already be zombies. wait() still yields the exit code.
        print(start, "START", child.pid, file=events, flush=True)
        sent = None
        while child.poll() is None:
            reason = None
            if time.monotonic() >= deadline:
                reason = "TIMED_OUT"
            elif os.path.exists("cancel"):
                note = read_record("cancel")
                if note == identity:
                    reason = "CANCELLED"
            if reason and not sent and identity and alive(identity) and child.poll() is None:
                # No concurrent wait/reap in this process, so its PID cannot be recycled here.
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                    sent = reason
                    print(timestamp(), "TERM", reason, file=events, flush=True)
                    atomic("signal", dict(reason=reason, at=timestamp()))
                except (ProcessLookupError, PermissionError):
                    # A failed TERM must not lose the supervisor or certify cancellation.
                    pass
            try:
                child.wait(timeout=0.20)
            except subprocess.TimeoutExpired:
                pass
        code = child.returncode
        state = (
            sent
            if sent and code in (-signal.SIGTERM, 143)
            else ("SUCCEEDED" if code == 0 else "FAILED")
        )
        if sent or live_group(child.pid):
            # Background descendants can outlive Bash. Don't certify completion while any remain.
            for _ in range(10):
                if not live_group(child.pid):
                    break
                time.sleep(0.1)
            else:
                state = "UNKNOWN"
        end = timestamp()
        print(end, state, code, file=events, flush=True)
        atomic(
            "exit",
            dict(
                status=state,
                started_at=start,
                ended_at=end,
                exit_code=code,
                marker=r["marker"],
                term_requested=sent,
            ),
        )
        if "handoff" in r:
            spec = r["handoff"]
            try:
                info = handoff_call(
                    r, "reconcile", project=spec["project"], run=spec["run"], task=r["task_id"]
                )
                note = dict(state="RECORDED", revision=info["revision"])
            except (OSError, TypeError, KeyError, ValueError, subprocess.SubprocessError):
                note = dict(state="NEEDS_REVIEW")
            atomic("handoff_receipt", note)


def live_group(pgid):
    for item in Path("/proc").iterdir():
        if not item.name.isdigit():
            continue
        try:
            row = (item / "stat").read_text().rsplit(")", 1)[1].split()
            if row[0] not in ("Z", "X") and int(row[2]) == pgid:
                return True
        except (OSError, IndexError, ValueError):
            continue
    return False


def launch(r, work):
    # setsid and fully detached descriptors keep this one-shot parent across SSH exit.
    if os.fork() == 0:
        try:
            os.setsid()
            signal.signal(signal.SIGHUP, signal.SIG_IGN)
            dev = os.open(os.devnull, os.O_RDWR)
            for n in range(3):
                os.dup2(dev, n)
            os.close(dev)
            supervise(r, work)
        finally:
            os._exit(0)
    until = time.monotonic() + (r["timeout_seconds"] + 3 if r["mode"] == "sync" else 3)
    while time.monotonic() < until:
        if os.path.exists("exit") and ("handoff" not in r or os.path.exists("handoff_receipt")):
            break
        if not os.path.exists("exit") and r["mode"] == "async" and os.path.exists("identity"):
            break
        time.sleep(0.05)


def handoff_assets(expected):
    """比较服务器上实际脚本和共享说明，不执行未经核对的代码。"""
    for kind, path, name in (
        ("guide", "docs", "research-handoff.md"),
        ("script", "projects/research-handoff/src", "handoff.py"),
    ):
        fd = directory(path)
        try:
            with regular(fd, name) as f:
                info = os.fstat(f.fileno())
                require(info.st_uid == os.getuid() and not info.st_mode & 0o022, "UNSAFE_FILE")
                src = f.read(65537)
        finally:
            os.close(fd)
        require(
            len(src) <= 65536
            and expected
            and hashlib.sha256(src).hexdigest() == expected.get(kind),
            "HANDOFF_VERSION",
        )
    return src


def handoff_call(r, op, **args):
    """运行已校验的同一份交接代码。用户数据只走标准输入，错误时不回显。"""
    src = handoff_assets(r.get("handoff_hash"))
    runner = (
        src.decode("utf-8").split('if __name__ == "__main__":')[0]
        + """
os.umask(0o077)
try:
    print(encode(execute(**json.load(sys.stdin))).decode())
except FileNotFoundError:
    print(json.dumps(dict(error_code='HANDOFF_NOT_FOUND')))
except ValueError as exc:
    code=str(exc)
    print(json.dumps(dict(error_code=code if re.fullmatch('[A-Z_]{1,45}',code) else 'HANDOFF_FAILED')))
"""
    )
    result = subprocess.run(
        ["/usr/bin/python3", "-I", "-B", "-c", runner],
        input=json.dumps(dict(args, server=r["server"], op=op), ensure_ascii=False).encode(),
        capture_output=True,
        timeout=10,
    )
    require(result.returncode == 0, "HANDOFF_FAILED")
    out = json.loads(result.stdout)
    require("error_code" not in out, out.get("error_code", "HANDOFF_FAILED"))
    return out


def register_submission(r):
    """启动前登记交接。已有轮次必须携带同轮最新读取的引用，冲突时不执行命令。"""
    h = r["handoff"]
    require(
        r["profile"] in ("minimaxglobal", "antigravityglobal", "kimiworklab")
        and r["mode"] in ("async", "sync"),
        "INVALID_SCOPE",
    )
    out = handoff_call(
        r,
        "register",
        project=h["project"],
        run=h["run"],
        data=dict(h["data"], task_id=r["task_id"]),
    )
    require(not out["replayed"] and out["event_id"] == r["request_id"], "EVENT_CONFLICT")
    return dict(project=h["project"], run=h["run"], revision=out["revision"])


def observe(r, meta):
    result = dict(status="UNKNOWN", started_at=meta["created"], ended_at=None, exit_code=None)
    result["requested_user"] = meta.get("run_as", "ubuntu")
    if "handoff" in meta:
        result["handoff"] = meta["handoff"]
    if os.path.exists("exit"):
        record = read_record("exit")
        require(record.pop("marker") == r["marker"], "JOB_MISMATCH")
        result.update(record)
        if "handoff" in meta and meta["handoff"].get("automatic"):
            result["handoff_receipt"] = (
                read_record("handoff_receipt")
                if os.path.exists("handoff_receipt")
                else dict(state="PENDING")
            )
    elif os.path.exists("identity"):
        identity = read_record("identity")
        if identity["marker"] == r["marker"] and alive(identity):
            if r["op"] == "cancel":
                if not os.path.exists("cancel"):
                    atomic("cancel", identity)
                for _ in range(40):
                    if os.path.exists("exit"):
                        return observe(dict(r, op="query"), meta)
                    time.sleep(0.05)
                result["cancel_pending"] = True
            if not os.path.exists("signal"):
                result["status"] = "RUNNING"
            else:
                result["term_requested"] = read_record("signal")["reason"]
        elif r["op"] == "cancel":
            raise ValueError("PROCESS_UNVERIFIED")
    elif r["op"] == "cancel":
        raise ValueError("PROCESS_UNVERIFIED")
    for name in ("stdout", "stderr"):
        if os.path.exists(name):
            with regular(jobfd, name) as f:
                result[name] = page(f, r.get("offset", 0), r.get("limit", 8192), True)
    return result


def job(r):
    global jobfd
    task = r["task_id"]
    require(re.fullmatch(r["server"] + "-[a-f0-9]{32}", task), "JOB_MISMATCH")
    new = r["op"] == "start"
    if new:
        work = directory(r["workdir"])
    base = directory(".hrm/jobs", new)
    if new:
        os.mkdir(task, 0o700, dir_fd=base)
    jobfd = os.open(task, DIR, dir_fd=base)
    os.fchdir(jobfd)
    if new:
        meta = {
            k: r[k]
            for k in (
                "marker",
                "server",
                "task_id",
                "request_id",
                "mode",
                "timeout_seconds",
                "workdir",
                "profile",
            )
        }
        meta.update(
            run_as=r.get("run_as", "ubuntu"),
            created=timestamp(),
            command_digest=hashlib.sha256(r["command"].encode()).hexdigest(),
        )
        atomic("meta", meta)
        if "handoff" in r:
            try:
                meta["handoff"] = dict(register_submission(r), automatic=True)
                atomic("meta", meta)
            except (OSError, TypeError, KeyError, ValueError, subprocess.SubprocessError) as exc:
                reason = (
                    str(exc)
                    if isinstance(exc, ValueError) and re.fullmatch("[A-Z_]{1,45}", str(exc))
                    else "HANDOFF_FAILED"
                )
                atomic(
                    "exit",
                    dict(
                        status="FAILED",
                        started_at=None,
                        ended_at=timestamp(),
                        exit_code=None,
                        marker=r["marker"],
                        handoff_error=reason,
                        command_started=False,
                    ),
                )
                return observe(r, meta)
        launch(r, work)
    meta = read_record("meta")
    require(all(meta[k] == r[k] for k in ("marker", "task_id", "server")), "JOB_MISMATCH")
    return observe(r, meta)


def dispatch(r):
    if r["op"] in ("start", "cancel", "query"):
        return job(r)
    if r["op"] in ("list", "read", "file_prepare", "file_publish", "file_clean"):
        return files(r)
    if r["op"] == "handoff_context":
        if r.get("candidate_offset"):
            page = handoff_call(
                r, "list", project=r["project"], offset=r["candidate_offset"], limit=8
            )
            return dict(handoff_context=dict(page, selection="AMBIGUOUS_RUN", project=r["project"]))
        return dict(
            handoff_context=handoff_call(r, "context", project=r["project"], run=r.get("run"))
        )
    if r["op"] == "status":
        out = status()
        try:
            handoff_assets(r.get("handoff_hash"))
            out["handoff_check"] = "MATCH"
        except ValueError as err:
            out["handoff_check"] = "MISMATCH" if str(err) == "HANDOFF_VERSION" else "UNVERIFIED"
        except OSError:
            out["handoff_check"] = "UNVERIFIED"
        return out
    raise ValueError("INVALID_ACTION")


def main():
    os.umask(0o077)
    try:
        r = json.load(sys.stdin)
        host = socket.gethostname()
        user = pwd.getpwuid(os.getuid()).pw_name
        require(host == r["hostname"] and user == "ubuntu" and ROOT.resolve(strict=True) == ROOT)
        out = dispatch(r)
        out["target"] = [r["server"], host, user]
    except ValueError as e:
        out = {"error_code": str(e) if str(e).isupper() and len(str(e)) < 45 else "BAD_REMOTE_DATA"}
    except FileExistsError:
        out = {"error_code": "EXISTS"}
    except FileNotFoundError:
        out = {"error_code": "NOT_FOUND"}
    except PermissionError:
        out = {"error_code": "REMOTE_DENIED"}
    except Exception:
        out = {"error_code": "REMOTE_IO"}
    print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
