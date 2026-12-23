"""On-demand native management console. All network and discovery calls leave the UI thread."""

import asyncio
import json
import os
import queue
import threading
import tkinter as tk
import uuid
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .adapters import DEFAULT, PROJECTS, Adapter, effective_adapter, has_global, installed
from .core import Service
from .policy import BASE, HOME, ROOT, SERVERS, Refuse
from .work import paths, registered, spec

NAVY = "#102b40"
INK = "#132f42"
TEAL = "#00665e"
SUB = "#35536a"
BG = "#f4f7fa"
WHITE = "#ffffff"
ALERT = "#982d18"
FONT = "Microsoft YaHei UI"
PAGES = ["服务器管理", "AI 客户端", "科研任务", "权限审批", "操作审计", "设置与诊断"]
TEXT = [
    "手动探测已配置的服务器。离开本页或关闭管理器不会停止实验。",
    "仅管理所选项目。连接诊断验证本地 stdio，桌面端实调须另行核实。",
    "按服务器和任务编号恢复查询。连接中断时保留原编号。",
    "一次只批准一项操作。批准后须在原客户端用完全相同的参数重试。",
    "UTC 时间，最新在前。条件留空表示不限，最多显示 200 条。",
    "目录设置仅限制文件工具和命令起始位置。长期实验授权按客户端和服务器单独管理。",
]


def dump(x):
    return json.dumps(x, ensure_ascii=False, indent=2)


def label(parent, text, size=10, color=INK, bold=False, **kwargs):
    w = tk.Label(
        parent,
        text=text,
        bg=parent["bg"],
        fg=color,
        font=(FONT, size, "bold" if bold else "normal"),
        anchor="w",
        **kwargs,
    )
    w.pack(anchor="w", pady=3)
    return w


def bar(parent):
    line = tk.Frame(parent, bg=parent["bg"])
    line.pack(fill="x", pady=7)
    return line


def btn(parent, text, cmd, color=TEAL):
    w = tk.Button(
        parent,
        text=text,
        command=cmd,
        relief="flat",
        borderwidth=0,
        padx=14,
        pady=7,
        bg=color,
        fg=WHITE,
        activebackground=NAVY,
        activeforeground=WHITE,
        cursor="hand2",
        font=(FONT, 10, "bold"),
    )
    w.pack(side="left", padx=(0, 7))
    return w


def panel(parent, height=8):
    w = tk.Text(
        parent,
        wrap="word",
        font=(FONT, 10),
        fg=INK,
        bg=WHITE,
        padx=12,
        pady=10,
        relief="flat",
        state="disabled",
        height=height,
        spacing2=3,
    )
    w.pack(fill="both", expand=True, pady=5)
    return w


def show(w, text):
    w.config(state="normal")
    w.delete("1.0", "end")
    w.insert("end", text if isinstance(text, str) else dump(text))
    w.config(state="disabled")


def table(parent, columns, height=6):
    frame = tk.Frame(parent, bg=WHITE)
    frame.pack(fill="both", expand=True, pady=7)
    t = ttk.Treeview(
        frame,
        columns=[str(i) for i in range(len(columns))],
        show="headings",
        height=height,
        selectmode="browse",
    )
    v = ttk.Scrollbar(frame, orient="vertical", command=t.yview)
    h = ttk.Scrollbar(frame, orient="horizontal", command=t.xview)
    t.configure(yscrollcommand=v.set, xscrollcommand=h.set)
    for i, (title, width) in enumerate(columns):
        t.heading(str(i), text=title, anchor="w")
        t.column(str(i), width=width, minwidth=width, anchor="w")
    v.pack(side="right", fill="y")
    h.pack(side="bottom", fill="x")
    t.pack(fill="both", expand=True)
    t.tag_configure("bad", foreground=ALERT)
    t.tag_configure("good", foreground=TEAL)
    return t


def selected(t):
    if not t.selection():
        raise Refuse("请先选择一行")
    return t.selection()[0]


class Console:
    def __init__(self, root, service=None):
        self.root = root
        self.service = service or Service("manager")
        self.db = self.service.db
        self.events = queue.Queue()
        self.status = {}
        self.versions = {}
        self.diag = {}
        self.project = DEFAULT
        self.root.title("Holmes Research MCP  |  科研服务器管理")
        root.geometry(
            f"{min(1200, root.winfo_screenwidth() - 60)}x{min(760, root.winfo_screenheight() - 90)}"
        )
        root.minsize(900, 570)
        root.config(bg=BG)
        root.report_callback_exception = lambda tp, e, tb: self.error(e)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(
            "Treeview",
            font=(FONT, 10),
            rowheight=36,
            background=WHITE,
            foreground=INK,
            fieldbackground=WHITE,
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            font=(FONT, 10, "bold"),
            padding=8,
            foreground=INK,
            background="#dfeaf1",
        )
        style.map("Treeview", background=[("selected", TEAL)], foreground=[("selected", WHITE)])
        nav = tk.Frame(root, bg=NAVY, width=195)
        nav.pack(fill="y", side="left")
        nav.pack_propagate(False)
        brand = tk.Frame(nav, bg=NAVY)
        brand.pack(padx=20, pady=(24, 32), anchor="w")
        label(brand, "Holmes", 21, WHITE, True)
        label(brand, "Research MCP   1.0", 10, "#adddd7")
        self.menu = []
        for n, title in enumerate(PAGES):
            b = tk.Button(
                nav,
                text="     " + title,
                bg=NAVY,
                fg=WHITE,
                anchor="w",
                relief="flat",
                bd=0,
                font=(FONT, 11, "bold"),
                cursor="hand2",
                activeforeground=WHITE,
                activebackground=TEAL,
                pady=13,
                command=lambda i=n: self.page(i),
            )
            b.pack(fill="x")
            self.menu.append(b)
        tk.Label(nav, text="本机授权   ·   操作审计", fg="#cbe8ef", bg=NAVY, font=(FONT, 10)).pack(
            side="bottom", pady=22
        )
        self.main = tk.Frame(root, bg=BG)
        self.main.pack(fill="both", expand=True, padx=26, pady=20)
        self.page(0)
        root.after(100, self.poll)

    def error(self, e):
        messagebox.showerror(
            "操作未完成",
            e.code if isinstance(e, Refuse) else type(e).__name__ + "，请检查配置和操作审计。",
            parent=self.root,
        )

    def poll(self):
        while not self.events.empty():
            parent, cb, result = self.events.get()
            if parent.winfo_exists():
                try:
                    if isinstance(result, Exception):
                        self.error(result)
                    else:
                        cb(result)
                except Exception as e:
                    self.error(e)
        self.root.after(120, self.poll)

    def run(self, fn, cb):
        page = self.body

        def work():
            try:
                r = fn()
            except Exception as e:
                r = e
            self.events.put((page, cb, r))

        threading.Thread(target=work, daemon=True).start()

    def page(self, n):
        for w in self.main.winfo_children():
            w.destroy()
        for i, b in enumerate(self.menu):
            b.config(bg=TEAL if n == i else NAVY)
        self.body = tk.Frame(self.main, bg=BG)
        self.body.pack(fill="both", expand=True)
        label(self.body, PAGES[n], 19, INK, True)
        label(self.body, TEXT[n], 10, SUB, wraplength=820, justify="left")
        [self.servers, self.clients, self.jobs, self.approvals, self.audit, self.settings][n]()

    def servers(self):
        row = bar(self.body)
        t = table(
            self.body,
            [
                ("服务器", 130),
                ("SSH 连接", 104),
                ("CPU / 负载 1m", 125),
                ("内存 MiB", 126),
                ("磁盘已用", 110),
                ("检测时间 UTC", 168),
            ],
            3,
        )
        text = panel(self.body)

        def details(*args):
            if t.selection():
                srv = selected(t)
                r = self.status.get(srv)
                if not r:
                    show(
                        text,
                        "点击「检测已配置的服务器」获取实时状态。\n\n科研根目录   "
                        + ROOT
                        + "\n授权子目录   "
                        + self.db.settings(srv)["project"],
                    )
                elif r.get("error_code"):
                    show(text, r)
                else:
                    handoff = {
                        "MATCH": "脚本和指南与本机一致",
                        "MISMATCH": "版本不一致，请先核对脚本和指南",
                    }.get(r.get("handoff_check"), "尚未核实，请检查交接文件")
                    show(
                        text,
                        f"{r['hostname']}    ·    {r['user']}    ·    {r['os']}\n\n{r['cpu']}\n1 / 5 / 15 分钟负载    "
                        + "    /    ".join(f"{v:.2f}" for v in r["load"])
                        + f"\n可用内存    {r['memory_mib']['available']} MiB\n磁盘可用    {r['disk_bytes']['free'] / 2**30:.2f} GiB\n授权目录    {ROOT}/{self.db.settings(srv)['project']}\n连接耗时    {r['duration_ms']} ms\n科研交接    {handoff}",
                    )

        def update(srv, r=None):
            self.status[srv] = r
            if not r or r.get("error_code"):
                vals = [
                    srv,
                    "未检测" if not r else "未验证",
                    "—",
                    "—",
                    "—",
                    r["detected_at"][:19] if r else "—",
                ]
            else:
                m, d = r["memory_mib"], r["disk_bytes"]
                vals = [
                    srv,
                    "已连接",
                    f"{r['cores']} 核 / {r['load'][0]:.2f}",
                    f"{m['used']} / {m['total']}",
                    f"{d['used'] / d['total']:.1%}",
                    r["detected_at"][:19].replace("T", " "),
                ]
            if not t.exists(srv):
                t.insert("", "end", iid=srv)
            t.item(
                srv,
                values=vals,
                tags=("bad" if r and r.get("error_code") else "good" if r else "",),
            )
            details()

        def probe(targets):
            for srv in targets:
                t.set(srv, "1", "检测中…")
                self.run(
                    lambda s=srv: self.service.call("server_status", server=s),
                    lambda r, s=srv: update(s, r),
                )

        btn(row, "检测已配置的服务器", lambda: probe(SERVERS))
        btn(row, "仅检测选中项", lambda: probe([selected(t)]), SUB)
        for k in SERVERS:
            update(k, self.status.get(k))
        t.bind("<<TreeviewSelect>>", details)
        t.selection_set(next(iter(SERVERS)))
        details()

    def clients(self):
        path = bar(self.body)
        label(path, str(self.project), 10, SUB, wraplength=740)
        row = bar(self.body)
        t = table(
            self.body,
            [("产品", 155), ("本机版本", 190), ("配置范围", 150), ("本地诊断 / 厂商实调", 260)],
            7,
        )
        text = panel(self.body, 5)

        def refresh(versions=None):
            if versions is not None:
                self.versions = versions
            ident = t.selection()
            t.delete(*t.get_children())
            for p, (name, _) in PROJECTS.items():
                try:
                    current = effective_adapter(p, self.project)
                    ok = current.matches()
                except Exception:
                    ok = False
                t.insert(
                    "",
                    "end",
                    iid=p,
                    values=(
                        name,
                        self.versions.get(name, "未检出"),
                        ("项目" if current.profile == p else "用户全局") if ok else "未配置或冲突",
                        self.diag.get(p, "待验证"),
                    ),
                )
            for p, title, guide in (
                ("kimiwork", "Kimi / Work 只读", "仅清单与状态"),
                ("kimiworklab", "Kimi / Work 实验", "实验插件 / 可指定 root"),
            ):
                try:
                    shown = registered(p == "kimiworklab")
                    work_state = "个人插件已登记" if shown else "待核对或未登记"
                except Exception:
                    work_state = "登记核对失败"
                t.insert(
                    "",
                    "end",
                    iid=p,
                    values=(
                        title,
                        self.versions.get("Kimi", "未检出"),
                        work_state,
                        self.diag.get(p, guide),
                    ),
                )
            t.selection_set(ident[0] if ident else "minimax")

        def choose():
            s = filedialog.askdirectory(title="选择本地项目根目录")
            if s:
                self.project = Path(s)
                self.diag.clear()
                self.page(1)

        def change(action, apply):
            if selected(t) in ("kimiwork", "kimiworklab"):
                lab = selected(t) == "kimiworklab"
                name, _, _, listing = paths(lab)
                guide = (
                    f"Work → 插件 → 搜索 {name}。\n"
                    "请在 Work 内点击安装，卸载或移除个人登记也从这里操作。\n"
                    "登记仅限本机个人市场，可跨项目使用。回滚新增登记时先卸载再移除。\n"
                    "如尚未登记，按照 docs/clients.md 的预览和登记步骤操作。\n"
                )
                show(text, guide + str(listing) + "\n" + dump(spec(lab)))
                return
            if action == "install" and has_global(selected(t)):
                show(
                    text,
                    "已安装用户级 HRM。无需再安装同名项目配置。全局卸载与恢复方法见 docs/global-acceptance.md。",
                )
                return
            a = Adapter(selected(t), self.project)
            info = a.preview(action)
            msg = f"{info['change']}  {info['server']}\n{info['path']}\n" + dump(info["config"])
            show(text, msg)
            if (
                apply
                and info["change"] != "无变化"
                and messagebox.askyesno(
                    "确认配置差异", msg + "\n\n仅修改此项目，先备份。继续？", default="no"
                )
            ):
                a.apply(action, info["revision"])
                self.diag.pop(a.profile, None)
                refresh()

        def test():
            p = selected(t)
            workspace = self.project
            if p in ("kimiwork", "kimiworklab"):
                if not registered(p == "kimiworklab"):
                    raise Refuse("请先核对 Kimi Work 个人插件登记")
            elif not effective_adapter(p, workspace).matches():
                raise Refuse("请先安装本项目配置")
            show(text, "正在执行本地握手和 list_servers…")

            def check():
                from .diagnostics import check_profile

                try:
                    return asyncio.run(check_profile(p, workspace))
                except Exception:
                    return {"error": "连接失败"}

            def result(r):
                self.diag[p] = "连接失败" if "error" in r else "核心连接成功 / 厂商待验证"
                refresh()
                show(text, r)

            self.run(check, result)

        btn(row, "选择项目", choose, SUB)
        btn(row, "版本检测", lambda: self.run(installed, refresh), SUB)
        for title, action, apply in [
            ("预览", "install", False),
            ("安装", "install", True),
            ("卸载", "uninstall", True),
            ("回滚", "rollback", True),
        ]:
            btn(
                row, title, lambda a=action, b=apply: change(a, b), TEAL if title == "安装" else SUB
            )
        btn(row, "连接诊断", test)
        refresh()
        self.run(installed, refresh)
        show(
            text,
            "此处安装、卸载和回滚只改项目配置。Bunny 共用 MiniMax 用户级配置，实际可用性需逐会话验证。\nKimi Work 个人插件需在 Work 安装。已授权实验入口可执行 root 命令，详见 docs/global-acceptance.md。",
        )

    def jobs(self):
        row = bar(self.body)
        t = table(
            self.body,
            [
                ("服务器", 130),
                ("来源", 114),
                ("状态", 125),
                ("开始时间 UTC", 176),
                ("退出码", 75),
                ("任务编号", 380),
            ],
        )
        text = panel(self.body, 9)
        rows = {r["task"]: r for r in self.db.jobs()}
        for k, r in rows.items():
            t.insert(
                "",
                "end",
                iid=k,
                values=(
                    r["server"],
                    r["profile"],
                    r["state"],
                    r["started"] or r["created"],
                    r["exit_code"] if r["exit_code"] is not None else "—",
                    k,
                ),
            )

        def act(cancel=False):
            task = selected(t)
            srv = rows[task]["server"]
            if cancel:
                if not messagebox.askyesno(
                    "终止请求", f"只请求 TERM 终止此项及其进程组？\n{srv}\n{task}", default="no"
                ):
                    return
                p = dict(task_id=task, server=srv, request_id=uuid.uuid4().hex)
                req = self.service.call("cancel_task", **p)
                if req.get("error_code") != "APPROVAL_REQUIRED":
                    return show(text, req)
                self.db.decide(req["approval_id"], True)
                self.run(lambda: self.service.call("cancel_task", **p), result)
            else:
                self.run(
                    lambda: self.service.call("query_result", server=srv, task_id=task), result
                )
            show(text, "正在核实远端进程和退出记录…")

        def result(r):
            show(text, r)
            if r.get("task_id"):
                t.set(r["task_id"], "2", r["status"])
                t.set(r["task_id"], "4", r["exit_code"] if r.get("exit_code") is not None else "—")

        btn(row, "刷新本地索引", lambda: self.page(2), SUB)
        btn(row, "查询状态与日志", act)
        btn(row, "批准取消选中任务", lambda: act(True), ALERT)
        t.bind(
            "<<TreeviewSelect>>", lambda _: show(text, rows[selected(t)]) if t.selection() else None
        )
        show(text, "尚未选择任务。仅列出本机 HRM 登记的任务，UNKNOWN 时请使用原编号查询。")

    def approvals(self):
        row = bar(self.body)
        t = table(
            self.body,
            [
                ("客户端", 100),
                ("服务器", 126),
                ("操作", 160),
                ("到期时间（本机）", 185),
                ("请求编号", 230),
            ],
            4,
        )
        label(
            self.body,
            "执行 Bash 拥有 ubuntu 的全部权限。请完整核对命令、路径和费用风险。",
            10,
            ALERT,
            True,
        )
        text = panel(self.body, 10)
        for r in self.db.pending():
            t.insert(
                "",
                "end",
                iid=r["approval"],
                values=(
                    r["profile"],
                    r["server"],
                    r["op"],
                    datetime.fromtimestamp(r["expires"]).strftime("%Y-%m-%d %H:%M:%S"),
                    r["rid"],
                ),
            )

        def decide(allow):
            aid = selected(t)
            detail = self.db.review(aid)
            if allow and not messagebox.askyesno(
                "一次性授权",
                f"{detail['profile']}  /  {detail['parameters']['server']}\n{detail['operation']}\n请求 {detail['parameters']['request_id']}\n已读完并批准该操作一次？有效期 5 分钟。",
                default="no",
            ):
                return
            self.db.decide(aid, allow)
            self.page(3)

        btn(row, "刷新申请", lambda: self.page(3), SUB)
        btn(row, "批准一次", lambda: decide(True))
        btn(row, "拒绝", lambda: decide(False), ALERT)
        t.bind(
            "<<TreeviewSelect>>",
            lambda _: show(text, self.db.review(selected(t))) if t.selection() else None,
        )
        show(text, "选择上方申请查看完整内容。审批不会自动执行命令。")

    def audit(self):
        fields = {}
        for choices in [
            [("profile", "客户端", 14), ("server", "服务器", 16), ("task_id", "任务编号", 35)],
            [("since", "开始 UTC", 22), ("until", "结束 UTC", 22)],
        ]:
            row = bar(self.body)
            for k, title, width in choices:
                tk.Label(row, text=title, fg=INK, bg=BG, font=(FONT, 10)).pack(side="left", padx=5)
                fields[k] = ttk.Entry(row, width=width, font=(FONT, 10))
                fields[k].pack(side="left")
        t = table(
            self.body,
            [
                ("时间 UTC", 182),
                ("客户端", 110),
                ("服务器", 124),
                ("操作", 160),
                ("结果", 120),
                ("错误类型", 170),
            ],
        )
        text = panel(self.body, 6)
        records = {}

        def refresh():
            records.clear()
            t.delete(*t.get_children())
            for r in self.db.logs(**{k: w.get().strip() for k, w in fields.items()}, limit=200):
                key = str(r["id"])
                records[key] = r
                t.insert(
                    "",
                    "end",
                    iid=key,
                    values=(
                        r["at"][:19],
                        r["profile"],
                        r["server"] or "—",
                        r["op"],
                        r["outcome"],
                        r["error"] or "—",
                    ),
                )

        btn(row, "查询", refresh)
        t.bind(
            "<<TreeviewSelect>>",
            lambda _: show(text, records[selected(t)]) if t.selection() else None,
        )
        refresh()

    def settings(self):
        srv = ttk.Combobox(self.body, values=list(SERVERS), state="readonly", font=(FONT, 11))
        srv.pack(anchor="w", pady=8)
        srv.current(0)
        fields = {}
        for key, name in [
            ("project", "科研根下的授权目录（hrm-test 或 projects/项目名）"),
            ("slots", "异步任务上限（1–8）"),
            ("connect", "SSH 连接超时（2–60 秒）"),
        ]:
            label(self.body, name)
            fields[key] = ttk.Entry(self.body, font=(FONT, 11), width=50)
            fields[key].pack(anchor="w", pady=3)

        experiment = bar(self.body)
        targets = {
            "MiniMax 与 Bunny": "minimaxglobal",
            "Antigravity": "antigravityglobal",
            "Kimi Work 实验": "kimiworklab",
        }
        client = ttk.Combobox(experiment, values=list(targets), state="readonly", width=19)
        client.pack(side="left", padx=4)
        client.current(0)
        state = tk.StringVar()
        tk.Label(experiment, textvariable=state, bg=BG, fg=ALERT, font=(FONT, 10)).pack(
            side="left", padx=6
        )

        def access_status(*args):
            active = self.db.access(targets[client.get()], srv.get())
            state.set("可直执命令（含 root）" if active else "未授权实验命令")

        def set_access(enabled):
            server, name = srv.get(), client.get()
            notice = (
                "所有可调用该入口的项目均可直接执行命令，含 root，可更改整台服务器。HRM 不再逐条询问。"
                if enabled
                else "停止接受新的实验命令。已受理的任务继续运行。"
            )
            if messagebox.askyesno(
                "实验授权", f"{name} / {server}\n{notice}\n确认继续？", default="no"
            ):
                self.db.configure_access([targets[name]], [server], enabled)
            access_status()

        btn(experiment, "授权含 root", lambda: set_access(True), ALERT)
        btn(experiment, "撤销实验授权", lambda: set_access(False), SUB)
        client.bind("<<ComboboxSelected>>", access_status)

        def load(*args):
            access_status()
            config = self.db.settings(srv.get())
            for k, v in fields.items():
                v.delete(0, "end")
                v.insert(0, config[k])

        def save():
            if messagebox.askyesno(
                "核实目录授权",
                "所选目录将允许具有文件工具的 HRM 客户端浏览普通文件。确认仅含可分享数据？",
                default="no",
            ):
                self.db.configure(
                    srv.get(),
                    fields["project"].get(),
                    int(fields["slots"].get()),
                    int(fields["connect"].get()),
                )
                messagebox.showinfo("设置", "已保存。实验授权仍有效，文件传输需单独批准。")

        def diagnose():
            from .diagnostics import doctor

            show(text, "正在检测项目配置、已登记的 Work 插件和已配置的主机…")
            self.run(lambda: doctor(True), lambda r: show(text, r))

        srv.bind("<<ComboboxSelected>>", load)
        load()
        row = bar(self.body)
        btn(row, "保存设置", save)
        btn(row, "运行诊断", diagnose, SUB)
        btn(row, "打开交换目录", lambda: os.startfile(HOME / "exchange" / srv.get()), SUB)
        btn(row, "使用帮助", lambda: os.startfile(BASE / "docs" / "manual.md"), SUB)
        text = panel(self.body)
        show(
            text,
            "诊断使用默认工作区。安装回滚位于「AI 客户端」页。\n"
            + str(HOME)
            + "\nSSH_AUTH 请检查现有 Agent。SSH_HOST_KEY 请停止操作并人工核实指纹。",
        )


def launch():
    root = tk.Tk()
    Console(root)
    root.mainloop()
