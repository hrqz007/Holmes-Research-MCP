import tkinter as tk

import pytest

from holmes_research_mcp.core import Service
from holmes_research_mcp.manager import PAGES, Console


@pytest.fixture(scope="module")
def interpreter():
    # Windows 的每个测试窗口共用一个 Tcl 解释器。反复启动 Tk 会间歇性丢失主题库。
    app = tk.Tk()
    app.withdraw()
    try:
        yield app
    finally:
        app.destroy()


def test_six_pages(tmp_path, interpreter):
    root = tk.Toplevel(interpreter)
    root.withdraw()
    app = Console(root, Service("manager", tmp_path))
    errors = []
    app.error = errors.append
    app.run = lambda fn, cb: None
    try:
        for i, title in enumerate(PAGES):
            app.menu[i].invoke()
            root.update_idletasks()
            assert app.body.winfo_children()[0].cget("text") == title
        assert not errors
    finally:
        root.destroy()


def test_per_client_access_controls(tmp_path, monkeypatch, interpreter):
    from tkinter import messagebox

    def descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)

    root = tk.Toplevel(interpreter)
    root.withdraw()
    app = Console(root, Service("manager", tmp_path))
    try:
        app.menu[5].invoke()
        controls = {w.cget("text"): w for w in descendants(app.body) if isinstance(w, tk.Button)}
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **kw: False)
        controls["授权含 root"].invoke()
        assert not app.db.access("minimaxglobal", "labone")
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **kw: True)
        controls["授权含 root"].invoke()
        assert app.db.access("minimaxglobal", "labone")
        assert not app.db.access("antigravityglobal", "labone")
        assert not app.db.access("minimaxglobal", "labtwo")
        controls["撤销实验授权"].invoke()
        assert not app.db.access("minimaxglobal", "labone")
    finally:
        root.destroy()
