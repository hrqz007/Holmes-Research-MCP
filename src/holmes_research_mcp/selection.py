"""Per-connection run disambiguation. Matching a candidate does not prove who typed it."""

import re
import threading
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field

from .handoff import PROJECT, RUN
from .policy import SERVERS, Refuse

POLICY = "run-choice-chat-v2"
STOP = (
    "本轮立即停止，向用户或分派者报告。不猜测、不换机、不另查文件、命令、日志、配置、"
    "本机目录或凭据，不申请权限、不再委派。"
)
ASK = (
    "仅按原字段列候选，不推荐、不预选、不推断关联。等用户在聊天中指定一轮。"
    "用户回复后，助手在原连接带所选完整 run 和对应的 selection_id 重查。"
    "内部标识不要展示或让用户抄写，不需要审批或管理器。"
)
GUIDE = (
    "接手科研项目先调用 get_server_rules 自动读交接。项目名原样填 project，"
    "本次用户明确给出的完整轮次原样填 run。未知轮次省略 run，多轮只列候选等聊天选择。"
    "仅查进度或退出码时直接用本次 handoff_context 的状态、版本和 execution.exit_code 作答，缺项报未知，勿另查目录、日志或命令。定位失败立即报告，不搜索本机。"
)


def project_ok(value):
    return isinstance(value, str) and 1 <= len(value) <= 80 and bool(re.fullmatch(PROJECT, value))


def run_ok(value):
    return isinstance(value, str) and 1 <= len(value) <= 120 and bool(re.fullmatch(RUN, value))


def stopped(code, reason=None):
    return dict(
        status="REJECTED",
        error_code=code,
        stop=True,
        retryable=False,
        next_action="ASK_USER",
        reason=reason or code,
        guidance=STOP,
        policy=POLICY,
    )


@dataclass
class Barrier:
    reason: str
    project: str | None
    candidates: dict[str, dict] = field(default_factory=dict)
    next_offset: int | None = None
    total: int = 0
    page_runs: list[str] = field(default_factory=list)
    correction_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def ambiguous(self):
        return self.reason == "AMBIGUOUS_RUN"

    def matches(self, project, run, selection_id):
        if not selection_id:
            return False
        if self.ambiguous:
            row = self.candidates.get(run)
            return self.project == project and row and row["selection_id"] == selection_id
        return self.correction_id == selection_id and run is not None

    def blocked(self, code=None, run=None):
        if self.ambiguous:
            out = stopped(code or "RUN_SELECTION_REQUIRED", self.reason)
            out["guidance"] = ASK + STOP
            # An exact name in a new user message may arrive over a reused connection.
            # Never return data from another project or open a guessed run here.
            if run in self.candidates:
                out["candidate"] = self.candidates[run].copy()
            return out
        out = stopped(code or "LOOKUP_STOPPED", self.reason)
        out.update(
            correction_id=self.correction_id,
            guidance=STOP
            + "仅在用户聊天纠正目标后，用完整项目、轮次及 selection_id=本次 correction_id 重查。无需审批，标识仅供工具内部使用，不向用户展示或索要。",
        )
        return out


class SelectionGuard:
    """One stdio process can serve several chats. Never trust a client-supplied chat ID."""

    def __init__(self):
        self.locks = {srv: threading.Lock() for srv in SERVERS}
        self.barriers = {}
        self.choices = {}

    @contextmanager
    def all_sites(self):
        """Lock the configured sites in a stable order for unscoped requests."""
        with ExitStack() as stack:
            for name in sorted(self.locks):
                stack.enter_context(self.locks[name])
            yield

    def fail_schema(self, server):
        if not isinstance(server, str) or server not in SERVERS:
            with self.all_sites():
                for srv in SERVERS:
                    self.barriers.setdefault(srv, Barrier("INVALID_SERVER", None))
            return stopped("INVALID_ARGUMENTS")
        with self.locks[server]:
            barrier = self.barriers.setdefault(server, Barrier("INVALID_ARGUMENTS", None))
            return barrier.blocked("INVALID_ARGUMENTS")

    @contextmanager
    def admit(self, name, params):
        """Serialize selection and admission per site, never the duration of an experiment."""
        srv = params.get("server")
        if name in ("server_status", "list_servers"):
            yield
            return
        if srv is None:
            # An unfiltered audit request must not disclose a paused target.
            with self.all_sites():
                if self.barriers:
                    raise Refuse("LOOKUP_STOPPED")
            yield
            return
        with self.locks[srv]:
            if name == "get_server_rules":
                yield
                return
            barrier = self.barriers.get(srv)
            if barrier:
                raise Refuse("RUN_SELECTION_REQUIRED" if barrier.ambiguous else "LOOKUP_STOPPED")
            handoff = params.get("handoff")
            if name == "execute_command" and isinstance(handoff, dict):
                project = handoff.get("project")
                chosen = self.choices.get((srv, project)) if project_ok(project) else None
                # A genuinely new run has no previous context to select. The server
                # still checks revision zero under its lock before launching anything.
                if (
                    chosen
                    and chosen != handoff.get("run")
                    and handoff.get("expected_revision") != 0
                ):
                    raise Refuse("RUN_SELECTION_REQUIRED")
        yield

    def lookup(self, ssh, srv, project, run, offset=0, selection_id=None):
        """Called under the site's admission lock. No approvals, jobs or persistent tickets."""
        if run == "":
            run = None
        barrier = self.barriers.get(srv)
        try:
            if not project_ok(project):
                raise Refuse("BAD_PROJECT" if project is not None else "PROJECT_REQUIRED")
            if run is not None and not run_ok(run):
                raise Refuse("BAD_RUN")
            if offset:
                if (
                    run is not None
                    or selection_id
                    or not barrier
                    or not barrier.ambiguous
                    or project != barrier.project
                    or offset != barrier.next_offset
                    or not 0 < offset <= 1000000
                ):
                    raise Refuse("BAD_PAGE")
            elif barrier:
                if not barrier.matches(project, run, selection_id):
                    if (
                        barrier.ambiguous
                        and not run
                        and project == barrier.project
                        and not selection_id
                    ):
                        # Re-list the same page for another chat sharing the transport. No SSH.
                        return self.page(srv, barrier)
                    return barrier.blocked(run=run if project == barrier.project else None)
            elif selection_id:
                raise Refuse("STALE_SELECTION")
            elif run and self.choices.get((srv, project), run) != run:
                # A follow-on batch cannot silently walk through the other candidates.
                raise Refuse("CHANGE_RUN")
            if barrier and not offset:
                # Retire the entire batch before I/O, including on transport failure.
                self.barriers.pop(srv)
            args = dict(project=project, run=run)
            if offset:
                args["candidate_offset"] = offset
            ctx = ssh.call("handoff_context", **args)["handoff_context"]
            if ctx.get("server", srv) != srv:
                raise Refuse("WRONG_SERVER")
            if ctx.get("project") != project:
                raise Refuse("WRONG_PROJECT")
            if ctx["selection"] == "SELECTED":
                if (
                    not run_ok(ctx.get("run"))
                    or ctx.get("server") != srv
                    or (run is not None and ctx["run"] != run)
                    or (barrier and run is None)
                    or (not run and self.choices.get((srv, project), ctx["run"]) != ctx["run"])
                ):
                    raise Refuse("WRONG_RUN")
                if (
                    type(ctx.get("latest")) is not int
                    or ctx["latest"] < 1
                    or ctx.get("revision") != ctx["latest"]
                    or ctx.get("read_only_history")
                    or not isinstance(ctx.get("read_ref"), str)
                    or not re.fullmatch(r"[a-f0-9]{32}", ctx["read_ref"])
                ):
                    raise Refuse("REVIEW_REQUIRED")
                if barrier:
                    self.choices[(srv, project)] = ctx["run"]
                return {
                    "handoff_context": ctx,
                    "policy": POLICY,
                    "progress_guidance": "仅查进度、版本或退出码时到此结束，直接报告本轮 status、revision 和 execution.exit_code。缺项报未知。不要为此另查文件、目录或日志，不执行命令。",
                }
            if ctx["selection"] == "NO_HANDOFF":
                raise Refuse("NO_HANDOFF")
            if ctx["selection"] != "AMBIGUOUS_RUN" or run is not None:
                raise Refuse("BAD_SELECTION")
            return self.add_page(srv, project, ctx, offset)
        except Exception as exc:
            code = exc.code if isinstance(exc, Refuse) else "HANDOFF_UNAVAILABLE"
            guard = self.barriers.setdefault(
                srv, Barrier(code, project if project_ok(project) else None)
            )
            return guard.blocked(code)

    def add_page(self, srv, project, ctx, offset):
        rows, total = ctx["entries"], ctx["total"]
        if (
            type(total) is not int
            or total < 2
            or not rows
            or len(rows) > 8
            or total < offset + len(rows)
        ):
            raise Refuse("BAD_PAGE")
        entries = {}
        for row in rows:
            if (
                not run_ok(row.get("run"))
                or row["run"] in entries
                or row.get("project") != project
                or row.get("server", srv) != srv
                or row.get("error")
                or type(row.get("revision")) is not int
                or row["revision"] < 1
                or not all(isinstance(row.get(k), str) for k in ("status", "time", "actor"))
            ):
                raise Refuse("REVIEW_REQUIRED")
            item = {k: row[k] for k in ("run", "status", "revision", "time", "actor")}
            item["selection_id"] = uuid.uuid4().hex
            entries[row["run"]] = item
        barrier = self.barriers.setdefault(srv, Barrier("AMBIGUOUS_RUN", project))
        if offset and (total != barrier.total or entries.keys() & barrier.candidates.keys()):
            raise Refuse("CANDIDATES_CHANGED")
        barrier.candidates.update(entries)
        barrier.total = total
        barrier.page_runs = list(entries)
        nxt = offset + len(entries)
        barrier.next_offset = nxt if nxt < total else None
        return self.page(srv, barrier)

    @staticmethod
    def page(srv, barrier):
        safe = dict(
            selection="AMBIGUOUS_RUN",
            project=barrier.project,
            server=srv,
            entries=[barrier.candidates[k].copy() for k in barrier.page_runs],
            total=barrier.total,
            next_offset=barrier.next_offset,
        )
        return dict(
            status="AMBIGUOUS_RUN",
            handoff_context=safe,
            policy=POLICY,
            stop=True,
            retryable=False,
            next_action="ASK_USER",
            guidance=ASK + STOP,
        )
