# Holmes Research MCP

**用 Windows 桌面 AI 管理自己的 Ubuntu 科研服务器。** HRM 作为本地 stdio MCP 进程，由客户端按需启动。任务在服务器执行，交接记录按服务器、项目和实验轮次保存。

[给 AI 的新电脑安装手册](docs/install-for-ai.md) · [准备自己的站点](docs/site.md) · [工具契约](docs/tools.md) · [科研交接](docs/research-handoff.md) · [安全边界](docs/security.md)

## 先说清楚谁能连接

仓库提供源码、安装器和演示配置。下载代码不会取得任何科研服务器的访问权。使用已有站点需要管理员私下提供的配置文件，以及目标服务器已认可、由新电脑本地 Windows SSH Agent 持有的用户身份。管理员可以撤销单台设备的登录权。

|场景|怎么开始|
|---|---|
|新电脑接入现有站点|把私有站点文件放在仓库之外，让 AI 按下方指令操作|
|给自己的实验室部署|阅读[站点手册](docs/site.md)，自行建立受信清单和科研目录|
|只想看代码或测试|读[开发说明](docs/development.md)，离线测试无需真实服务器|
|想让另一个 AI 接着分析|指定服务器、项目名和实验轮次，读取对应交接后再操作|

## 复制给新电脑上的 AI

> 请在 Windows 上安装 https://github.com/hrqz007/Holmes-Research-MCP 的 v1.0.0，先读 AGENTS.md 和 docs/install-for-ai.md。使用我私下提供的站点文件，按实际安装的客户端选择 MiniMax Code（含 Bunny）、Antigravity 独立桌面版和 Kimi Work。先预览，再安装、核验主机公钥和交接版本，执行只读验收。禁止上传站点文件、复制私钥、关闭主机校验或自行授予实验权限。遇到本人登录、授权新设备或 Kimi 点击安装时明确提示。请逐项报告已验证和未验证的功能。

## 快速开始

准备 Windows x64、Git、uv、系统 OpenSSH Client 和已授权的 SSH Agent。以下以两个客户端为例。在 PowerShell 中运行，替换站点文件路径。已有同名目录时先检查来源。

~~~powershell
git clone --branch v1.0.0 --depth 1 https://github.com/hrqz007/Holmes-Research-MCP.git
Set-Location .\Holmes-Research-MCP
$site = Join-Path $HOME 'Documents\hrm-servers.private.json'
.\Setup.cmd --site "$site" --connect --clients minimax antigravity
.\Setup.cmd --site "$site" --connect --clients minimax antigravity --apply
~~~

只选择已获准的客户端。Kimi Work 在客户端列表增加 `kimi`，登记后需在桌面应用中确认安装。首次启动或更新后完全退出再打开相应软件。平时无需常驻管理器。旧入口 Install.cmd 和 scripts/install.ps1 供开发或单独工作区使用，没有导入站点的功能。

## 能力与限制

- 11 个工具涵盖服务器清单、状态、规则、受限文件读写、同步与异步命令、查询、取消和审计。Kimi 的独立状态插件只有两项只读工具。
- 默认没有持续执行授权。授权实验入口后，其所有可见项目均可提交命令，明确选择 root 还取决于远端现有 sudo 权限。只给可信环境启用。上传、下载与取消仍需审批。
- 不运行本地模型，无需引入新的公网监听服务。服务器使用系统 Python，异步任务带独立监护进程。新电脑通过服务器交接读取实验事实，不迁移旧电脑的聊天、审批库和任务标记。
- 当前面向 Windows 与 Ubuntu，要求 Windows OpenSSH、Ed25519 主机公钥、ubuntu 登录用户、指定目录结构及 Python 3.12。实测和局限详见[开发说明](docs/development.md)。

本项目公开源码，采用 [MITNC-1.0](LICENSE)，包含 NO CLAUDE 限制。请阅读 [CLAUDE.md](CLAUDE.md) 和[第三方依赖清单](docs/third-party.md)。
