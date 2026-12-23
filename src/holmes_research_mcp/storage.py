"""A single WAL index for all profiles. No network I/O inside a transaction."""

import json
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager

import win32crypt

from .policy import (
    BASE,
    HOME,
    ROOT_PROFILES,
    SAFE,
    SERVERS,
    Refuse,
    check_tree,
    digest,
    now,
    pack,
    scope,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiment_access(
 installation TEXT, profile TEXT, server TEXT, PRIMARY KEY(installation,profile,server));
CREATE TABLE IF NOT EXISTS settings(server TEXT PRIMARY KEY, project TEXT, slots INTEGER, connect INTEGER);
CREATE TABLE IF NOT EXISTS requests(
 rid TEXT PRIMARY KEY, profile TEXT, server TEXT, op TEXT, fingerprint TEXT,
 approval TEXT UNIQUE, expires REAL, state TEXT, details BLOB, result TEXT, task TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS jobs(
 task TEXT PRIMARY KEY, server TEXT, profile TEXT, rid TEXT UNIQUE, marker TEXT,
 mode TEXT, state TEXT, created TEXT, observed TEXT, started TEXT, ended TEXT, exit_code INTEGER);
CREATE TABLE IF NOT EXISTS audit(
 id INTEGER PRIMARY KEY, at TEXT, profile TEXT, server TEXT, op TEXT, rid TEXT,
 task TEXT, outcome TEXT, error TEXT, ms INTEGER, exit_code INTEGER, fingerprint TEXT,
 size INTEGER, sha256 TEXT, paths TEXT);
CREATE INDEX IF NOT EXISTS history ON audit(server,profile,task,at);
PRAGMA user_version=1;
"""


def seal(details):
    return win32crypt.CryptProtectData(pack(details).encode(), "HRM", None, None, None, 1)


def unseal(data):
    return json.loads(win32crypt.CryptUnprotectData(data, None, None, None, 1)[1])


def audit(c, profile, server, op, rid, out, fp=None, paths=None):
    c.execute(
        """INSERT INTO audit(at,profile,server,op,rid,task,outcome,error,ms,exit_code,
              fingerprint,size,sha256,paths) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            now(),
            profile,
            server,
            op,
            rid,
            out.get("task_id"),
            out["status"],
            out.get("error_code"),
            out.get("duration_ms"),
            out.get("exit_code"),
            fp,
            out.get("size"),
            out.get("sha256"),
            paths,
        ),
    )


class Store:
    def __init__(self, home=HOME):
        self.home = home
        check_tree(home, True).mkdir(exist_ok=True)
        self.path = check_tree(home / "hrm.sqlite3", True)
        with closing(self.open()) as c:
            if c.execute("PRAGMA user_version").fetchone()[0] > 1:
                raise Refuse("NEWER_DATABASE")
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            for srv in SERVERS:
                c.execute("INSERT OR IGNORE INTO settings VALUES(?,?,1,8)", (srv, SAFE))
                for folder in (home / "exchange", home / "exchange" / srv):
                    check_tree(folder, True).mkdir(exist_ok=True)

    def open(self):
        c = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA synchronous=FULL")
        return c

    @contextmanager
    def transaction(self):
        with closing(self.open()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            yield c

    def rows(self, q, *values):
        with closing(self.open()) as c:
            return [dict(r) for r in c.execute(q, values)]

    def settings(self, srv):
        return self.rows("SELECT * FROM settings WHERE server=?", srv)[0]

    def configure(self, srv, project, slots, connect):
        if srv not in SERVERS or not 1 <= slots <= 8 or not 2 <= connect <= 60:
            raise Refuse("CONFIG")
        with self.transaction() as c:
            c.execute(
                "UPDATE settings SET project=?,slots=?,connect=? WHERE server=?",
                (scope(project), slots, connect, srv),
            )
            c.execute(
                "UPDATE requests SET state='REVOKED',details=NULL WHERE state IN ('PENDING','APPROVED') AND server=?",
                (srv,),
            )
            audit(
                c,
                "manager",
                srv,
                "settings",
                None,
                dict(status="UPDATED"),
                digest([project, slots, connect]),
            )

    def expire(self, c):
        c.execute(
            "UPDATE requests SET state='EXPIRED',details=NULL WHERE state IN ('PENDING','APPROVED') AND expires<=?",
            (time.time(),),
        )

    def pending(self):
        with self.transaction() as c:
            self.expire(c)
            return [
                dict(r)
                for r in c.execute(
                    "SELECT approval,rid,profile,server,op,expires,fingerprint FROM requests WHERE state='PENDING' ORDER BY created"
                )
            ]

    def review(self, approval):
        items = self.rows(
            "SELECT details FROM requests WHERE approval=? AND state='PENDING' AND expires>?",
            approval,
            time.time(),
        )
        if not items:
            raise Refuse("NO_PENDING")
        return unseal(items[0]["details"])

    def decide(self, approval, allow):
        with self.transaction() as c:
            r = c.execute(
                "SELECT * FROM requests WHERE approval=? AND state='PENDING' AND expires>?",
                (approval, time.time()),
            ).fetchone()
            if not r:
                raise Refuse("NO_PENDING")
            decision = "APPROVED" if allow else "DENIED"
            c.execute(
                "UPDATE requests SET state=?,details=NULL,expires=? WHERE approval=?",
                (decision, time.time() + 300, approval),
            )
            audit(
                c,
                r["profile"],
                r["server"],
                "approval",
                r["rid"],
                dict(status=decision),
                r["fingerprint"],
            )

    def access(self, profile, srv, c=None):
        if profile not in ROOT_PROFILES or srv not in SERVERS:
            return False
        if c is None:
            with closing(self.open()) as db:
                return self.access(profile, srv, db)
        return bool(
            c.execute(
                "SELECT 1 FROM experiment_access WHERE installation=? AND profile=? AND server=?",
                (str(BASE).casefold(), profile, srv),
            ).fetchone()
        )

    def configure_access(self, profiles, servers, enabled):
        """Local operator action only. Never registered as an MCP tool."""
        with self.transaction() as c:
            for profile in profiles:
                for srv in servers:
                    if profile not in ROOT_PROFILES or srv not in SERVERS:
                        raise Refuse("INVALID_SCOPE")
                    if self.access(profile, srv, c) == enabled:
                        continue
                    key = (str(BASE).casefold(), profile, srv)
                    c.execute(
                        "INSERT INTO experiment_access VALUES (?,?,?)"
                        if enabled
                        else "DELETE FROM experiment_access WHERE installation=? AND profile=? AND server=?",
                        key,
                    )
                    audit(
                        c,
                        profile,
                        srv,
                        "experiment_access",
                        None,
                        dict(status="ENABLED" if enabled else "DISABLED"),
                        digest(key),
                    )

    def reserve(self, profile, op, p, project, proof):
        """Bind the immutable operation, then consume approval and reserve its slot once."""
        rid, srv = p["request_id"], p["server"]
        details = dict(profile=profile, operation=op, parameters=p, project=project, proof=proof)
        fp = digest(details)
        with self.transaction() as c:
            self.expire(c)
            cfg = c.execute("SELECT * FROM settings WHERE server=?", (srv,)).fetchone()
            if cfg["project"] != project:
                raise Refuse("CONFIG_CHANGED")
            r = c.execute("SELECT * FROM requests WHERE rid=?", (rid,)).fetchone()
            direct = op == "execute_command" and profile in ROOT_PROFILES
            if direct and not self.access(profile, srv, c):
                raise Refuse("EXPERIMENT_ACCESS_DISABLED")
            if not r and direct:
                # Separate from one-use approvals. Only a prior local grant allows this branch.
                c.execute(
                    "INSERT INTO requests VALUES(?,?,?,?,?,NULL,0,'DIRECT',NULL,NULL,NULL,?)",
                    (rid, profile, srv, op, fp, now()),
                )
                r = c.execute("SELECT * FROM requests WHERE rid=?", (rid,)).fetchone()
            if not r:
                aid = uuid.uuid4().hex
                c.execute(
                    "INSERT INTO requests VALUES(?,?,?,?,?,?,?,'PENDING',?,NULL,NULL,?)",
                    (rid, profile, srv, op, fp, aid, time.time() + 600, seal(details), now()),
                )
                return dict(status="PENDING", error_code="APPROVAL_REQUIRED", approval_id=aid)
            if fp != r["fingerprint"]:
                raise Refuse("REQUEST_CONFLICT")
            if r["state"] == "PENDING":
                return dict(
                    status="PENDING", error_code="APPROVAL_REQUIRED", approval_id=r["approval"]
                )
            if r["state"] == "USED":
                if r["result"]:
                    receipt = dict(json.loads(r["result"]), replayed=True)
                    if op == "execute_command":
                        job = c.execute(
                            "SELECT * FROM jobs WHERE task=? AND server=?", (r["task"], srv)
                        ).fetchone()
                        if job and job["observed"]:
                            receipt.update(
                                status=job["state"],
                                last_observed_at=job["observed"],
                                started_at=job["started"],
                                ended_at=job["ended"],
                                exit_code=job["exit_code"],
                            )
                            if job["state"] != "UNKNOWN":
                                receipt["error_code"] = receipt.get("handoff_error")
                    return receipt
                return dict(
                    status="UNKNOWN",
                    error_code="ALREADY_RESERVED",
                    task_id=r["task"],
                    replayed=True,
                )
            if r["state"] != ("DIRECT" if direct else "APPROVED"):
                return dict(status="REJECTED", error_code=r["state"])
            task = p.get("task_id")
            marker = None
            if op == "execute_command":
                if p["mode"] == "async":
                    busy = c.execute(
                        """SELECT count(*) FROM jobs WHERE server=? AND mode='async'
                      AND state NOT IN ('SUCCEEDED','FAILED','CANCELLED','TIMED_OUT')""",
                        (srv,),
                    ).fetchone()[0]
                    if busy >= cfg["slots"]:
                        raise Refuse("ASYNC_LIMIT")
                task = srv + "-" + uuid.uuid4().hex
                marker = uuid.uuid4().hex
                c.execute(
                    "INSERT INTO jobs VALUES(?,?,?,?,?,?,'SUBMITTING',?,NULL,NULL,NULL,NULL)",
                    (task, srv, profile, rid, marker, p["mode"], now()),
                )
            c.execute("UPDATE requests SET state='USED',task=? WHERE rid=?", (task, rid))
            audit(
                c,
                profile,
                srv,
                op,
                rid,
                dict(
                    status="RESERVED_" + p["run_as"].upper() if direct else "RESERVED", task_id=task
                ),
                fp,
            )
            return dict(reserved=True, task_id=task, marker=marker)

    def job(self, srv, task):
        rows = self.rows("SELECT * FROM jobs WHERE task=? AND server=?", task, srv)
        if not rows:
            raise Refuse("TASK_NOT_FOUND")
        return rows[0]

    def jobs(self):
        return self.rows(
            "SELECT task,server,profile,rid,state,created,observed,started,ended,exit_code FROM jobs ORDER BY created DESC LIMIT 500"
        )

    def record(self, profile, name, p, out, reserved=False):
        task = out.get("task_id")
        rid = p.get("request_id")
        with self.transaction() as c:
            if (
                task
                and name in ("query_result", "execute_command", "cancel_task")
                and out.get("observed_at")
            ):
                c.execute(
                    """UPDATE jobs SET state=?,observed=?,started=coalesce(?,started),
                 ended=coalesce(?,ended),exit_code=coalesce(?,exit_code) WHERE task=? AND server=?
                 AND state NOT IN ('SUCCEEDED','FAILED','CANCELLED','TIMED_OUT')""",
                    (
                        out["status"],
                        out["observed_at"],
                        out.get("started_at"),
                        out.get("ended_at"),
                        out.get("exit_code"),
                        task,
                        p["server"],
                    ),
                )
            if reserved:
                safe = {
                    k: v
                    for k, v in out.items()
                    if k not in ("stdout", "stderr", "duration_ms", "observed_at")
                }
                c.execute(
                    "UPDATE requests SET result=? WHERE rid=? AND state='USED'", (pack(safe), rid)
                )
            paths = (
                pack([p["local_path"], p["remote_path"]])
                if "local_path" in p and reserved
                else None
            )
            audit(c, profile, p.get("server"), name, rid, out, paths=paths)

    def logs(
        self, server=None, profile=None, task_id=None, since=None, until=None, offset=0, limit=50
    ):
        sql = "SELECT * FROM audit WHERE 1"
        args = []
        for key, v in [
            ("server=", server),
            ("profile=", profile),
            ("task=", task_id),
            ("at>=", since),
            ("at<=", until),
        ]:
            if v:
                sql += " AND " + key + "?"
                args.append(v)
        return self.rows(sql + " ORDER BY id DESC LIMIT ? OFFSET ?", *args, min(limit, 200), offset)
