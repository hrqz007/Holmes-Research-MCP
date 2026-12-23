r"""Read-only cross-check of client tool cards against selected local HRM probe receipts.

Run with .venv\Scripts\python.exe -I scripts\client_evidence.py --after 60.
Live client attribution still needs the application's own task and tool UI.
"""

import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from holmes_research_mcp.policy import HOME, ROOT_PROFILES

SAFE_FIELDS = "id,at,profile,server,op,outcome,error,ms"
READ_TOOLS = ("list_servers", "get_server_rules", "server_status")
PROFILES = (
    "minimaxglobal",
    "antigravityglobal",
    "kimiworklab",
    "minimax",
    "bunny",
    "kimi",
    "kimiwork",
    "antigravity",
    "codex",
)


def receipts(database: Path, after: int, through: int | None = None) -> list[dict[str, Any]]:
    if after < 0 or (through is not None and through < after):
        raise ValueError("Invalid audit window")
    ops = ",".join("?" for _ in READ_TOOLS)
    clients = ",".join("?" for _ in PROFILES)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=5)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f"SELECT {SAFE_FIELDS} FROM audit WHERE id>? AND (? IS NULL OR id<=?) "
            f"AND op IN ({ops}) AND profile IN ({clients}) ORDER BY id",
            (after, through, through, *READ_TOOLS, *PROFILES),
        )
        return [dict(r) for r in rows]


def identity_receipts(database: Path, after: int, through: int) -> list[dict[str, Any]]:
    """Only include this acceptance run's explicit UID probes. Never export command bodies."""
    rows = [r for r in receipts(database, after, through) if r["profile"] in ROOT_PROFILES]
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=5)) as conn:
        conn.row_factory = sqlite3.Row
        for row in conn.execute(
            f"SELECT {SAFE_FIELDS},rid,task,exit_code FROM audit WHERE id>? AND id<=? "
            "AND op='execute_command' ORDER BY id",
            (after, through),
        ):
            if row["profile"] not in ROOT_PROFILES:
                continue
            if not re.fullmatch(r"HRM-(MMG|BCG|BMG|AGG|KWG)-[0-9]{2}", row["rid"] or ""):
                continue
            if not re.fullmatch(r"[a-z][a-z0-9]{0,30}-[0-9a-f]{32}", row["task"] or ""):
                continue
            rows.append(dict(row))
    return sorted(rows, key=lambda r: r["id"])


def main():
    parser = argparse.ArgumentParser(
        description="只读核对 HRM 的客户端探针。仅凭 profile 不能确定调用者。"
    )
    parser.add_argument("--after", type=int, required=True, help="起始 ID，不含此行")
    parser.add_argument("--through", type=int, help="结束 ID，含此行")
    parser.add_argument(
        "--identity-probes", action="store_true", help="包含全局身份验收编号、任务号和退出码"
    )
    args = parser.parse_args()
    if args.identity_probes and args.through is None:
        parser.error("--identity-probes requires --through")
    lookup = identity_receipts if args.identity_probes else receipts
    data = lookup(HOME / "hrm.sqlite3", args.after, args.through)
    print(json.dumps(data, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
