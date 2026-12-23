"""Write the inventory for the environment that ran the acceptance suite."""

import importlib.metadata as metadata
from pathlib import Path

rows = [
    "# 第三方依赖清单",
    "",
    "由 scripts/notices.py 从本次 Windows 验收虚拟环境的发行元数据生成，包含开发和传递依赖。具体条款以各发行包的 LICENSE、NOTICE 和元数据为准。未打包第三方二进制或另行授权发布。构建后端为 hatchling 1.27.0，外部工具为 Windows OpenSSH、PowerShell、uv 与 CPython（含 Tcl/Tk）。",
    "",
    "|名称|版本|发行元数据中的许可|",
    "|---|---|---|",
]
for d in sorted(metadata.distributions(), key=lambda d: d.name.lower()):
    if d.name == "holmes-research-mcp":
        continue
    info = d.metadata
    lic = (
        info.get("License-Expression")
        or info.get("License")
        or ", ".join(
            c.split(" :: ")[-1]
            for c in info.get_all("Classifier", [])
            if c.startswith("License ::")
        )
        or "见包内说明"
    )
    rows.append(f"|{d.name}|{d.version}|{lic.splitlines()[0][:100]}|")
(Path(__file__).resolve().parents[1] / "docs" / "third-party.md").write_text(
    "\n".join(rows) + "\n", encoding="utf8"
)
