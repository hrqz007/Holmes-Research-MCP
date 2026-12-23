<h1 align="center">
  <img src="docs/assets/observatory.svg" alt="Holmes Research MCP" width="100%">
</h1>

<p align="center">
  <strong>换个桌面 AI，接着做同一轮实验。</strong>
</p>

<p align="center">
  <a href="https://github.com/hrqz007/Holmes-Research-MCP/releases/tag/v1.1.0"><img src="docs/assets/release.svg" alt="下载 Windows v1.1.0 安装包与校验值"></a>
  <a href="docs/install-for-ai.md"><img src="docs/assets/install.svg" alt="新电脑安装指南"></a>
  <a href="docs/upgrade-for-ai.md"><img src="docs/assets/upgrade.svg" alt="已有电脑原地升级指南"></a>
</p>

<p align="center">
  <a href="#ai">AI 提示词</a> · <a href="docs/research-handoff.md">科研交接</a> · <a href="docs/tools.md">工具列表</a> · <a href="CHANGELOG.md">更新记录</a>
</p>

**Holmes Research MCP（HRM）** 通过 SSH 将 Windows 桌面 AI 连接到你的 Ubuntu 科研服务器。实验在服务器上运行，交接记录也保存在那里。客户端按需启动 HRM，电脑重启后也无需手动打开管理器。

## MiniMax 跑实验，Kimi 看进度

以虚构的 `retrieval` 项目为例。昨晚你用 MiniMax Code 跑了两轮检索实验，今天打开 Kimi Work 查看结果。

> **你**　看看 labone 上 retrieval 项目的进度，先别重跑。
>
> **Kimi**　有两轮实验，① 基线检索，② 加入重排。你想看哪一轮？
>
> **你**　选第二个。
>
> **Kimi**　重排实验已完成。交接记录显示，有 12 条查询的排名下降了，下一步是逐条复核。

HRM 按 **服务器 → 项目 → 实验轮次** 区分记录。多轮并存时，在原聊天里选一次就行，无需打开管理器。之后在 Antigravity 里指定同一轮，就能继续分析这 12 条查询。

- **接手前**，助手先读服务器上的交接。Bunny 主会话和分派的子任务各自读取，找不到目标就停下报告。
- **工作后**，HRM 记录受管命令的退出状态，助手再补充结论、产物路径和下一步。纯查询不写交接。
- **换电脑时**，新设备需独立获得 SSH 授权。各端共享[服务器上的实验记录](docs/research-handoff.md)，聊天、审批库和任务索引留在原电脑。

<a id="ai"></a>
## 让 AI 安装或升级

**首次接入**需要管理员提供的私有站点文件，以及本机 Windows SSH Agent 中已获服务器授权的身份。把站点文件放在仓库外，只告诉助手本地路径。自行部署请先读[站点管理员手册](docs/site.md)。

**已有安装**可在原目录升级到 v1.1.0，沿用站点、客户端和权限。本次升级无需修改服务器上的交接文件。

<details>
<summary><strong>首次安装</strong>　·　展开后复制给新电脑上的 AI</summary>

~~~text
请在这台 Windows 电脑上安装 Holmes Research MCP v1.1.0。
仓库 https://github.com/hrqz007/Holmes-Research-MCP
先读目标版本的 AGENTS.md、docs/install-for-ai.md 和 docs/security.md。
发现已有安装时停止新装，先核对原目录和版本。

使用我私下提供的站点文件路径，只接入我指定且已经安装的客户端。
可选 MiniMax Code（含 Bunny）、Kimi Work 桌面版、Antigravity 独立桌面版。
先预览，核对授权范围后再安装。核验服务器身份、交接版本并逐项只读验收。
遇到设备公钥授权、本人登录或 Kimi 插件安装时，告诉我需要操作哪一步。
不要上传站点资料、复制私钥、放宽主机校验或自行授予实验权限。
分别报告实际通过、失败和未验证的项目，Bunny 主会话与子任务分开验证。
~~~

</details>

<details>
<summary><strong>已有安装</strong>　·　展开后复制给原电脑上的 AI</summary>

~~~text
请将本机 Holmes Research MCP 原地升级到 v1.1.0。
发布页 https://github.com/hrqz007/Holmes-Research-MCP/releases/tag/v1.1.0
先读目标版本的 AGENTS.md 和 docs/upgrade-for-ai.md。
确认原目录及 Git 或 Windows ZIP 安装方式，检查本地修改，核验来源，保留回退副本。
遇到本地修改先停下，不能覆盖。按手册更新公开源码，再预览并应用 Setup.cmd --upgrade。
保留原站点、主机信任、客户端、数据库和已有权限，不重新注册、授权或上传私有资料。
重载客户端后，按已有许可做只读验收，检查聊天选轮和定位失败后的停止行为。
分别报告 MiniMax、Bunny 主会话和子任务、Kimi Work、Antigravity 的实测结果和未验证项。
~~~

</details>

<details>
<summary><strong>手动安装</strong>　·　展开查看 PowerShell 命令</summary>

准备 Windows x64、Git、uv、系统 OpenSSH Client 和已加载身份的 SSH Agent。仅用于新装。以下示例接入 MiniMax Code 和 Antigravity，`--connect` 在应用时检查清单中的**全部服务器**。请先按[安装手册](docs/install-for-ai.md)核对范围，替换文件路径和客户端名称。

**第一步　下载固定版本并预览**

~~~powershell
git clone --branch v1.1.0 --depth 1 https://github.com/hrqz007/Holmes-Research-MCP.git
if ($LASTEXITCODE) { throw 'Clone failed. Check existing installation.' }
Set-Location -LiteralPath .\Holmes-Research-MCP -ErrorAction Stop
$site = Join-Path $HOME 'Documents\hrm-servers.private.json'
.\Setup.cmd --site "$site" --connect --clients minimax antigravity
if ($LASTEXITCODE) { throw 'Preview failed' }
~~~

**第二步　核对站点、主机数量和客户端后，在同一窗口应用**

~~~powershell
.\Setup.cmd --site "$site" --connect --clients minimax antigravity --apply
if ($LASTEXITCODE) { throw 'Inspect the last completed step' }
~~~

接入 Kimi Work 时，两条命令的客户端列表都要加上 `kimi`。没有 Git 可下载 [Windows ZIP 和 SHA-256 校验文件](https://github.com/hrqz007/Holmes-Research-MCP/releases/tag/v1.1.0)，按[校验与解压说明](docs/upgrade-for-ai.md#zip)操作。跨项目安装使用 `Setup.cmd`，旧的 `Install.cmd` 和 `scripts/install.ps1` 仅用于开发或单独工作区。

</details>

## 验证客户端连接

安装或升级后，完全退出并重新打开客户端。先用 `list_servers` 列出服务器，再用 `server_status` 核验目标身份。使用共享交接的站点还要检查 `handoff_check=MATCH`。[查看完整验收步骤](docs/upgrade-for-ai.md#verify)

| 客户端 | 在哪里验证 |
| --- | --- |
| **MiniMax Code** | 从另一个可信项目打开新会话，验证 HRM 能连接指定服务器。 |
| **Bunny** | 与 MiniMax 共用配置。检查主会话和新分派子任务各自的工具调用记录。 |
| **Kimi Work** | 在桌面版「个人插件」中确认安装 `hrm-lab`。`hrm-status` 仅支持清单和状态查询。 |
| **Antigravity** | 使用独立桌面版，按客户端提示核对工具、服务器和请求范围。 |

## 工具与权限

HRM 的 [11 个工具](docs/tools.md)支持查询服务器和规则、查看文件、执行同步或异步命令、追踪任务、传输文件及查看审计记录。客户端通过本地 stdio 调用，HRM 不运行本地模型，也不需要新增公网监听端口。

> [!IMPORTANT]
> **安装不会自动授予实验权限。** 启用全局实验入口后，所有能访问它的工作区都可以提交命令。默认以 `ubuntu` 执行。显式请求 `root` 时，能否执行取决于服务器现有的 sudo 权限。仅在可信环境启用。上传、下载和取消任务仍需单独审批。[阅读安全说明](docs/security.md)

**运行环境**　Windows x64、uv 管理的 Python 3.12、Windows OpenSSH。Ubuntu 端使用系统 Python 3.12，需配置 Ed25519 主机公钥、`ubuntu` 登录用户和[科研目录](docs/site.md)。

<p align="center">
  <img src="docs/assets/meridian.svg" alt="" width="100%">
</p>

<p align="center">
  <a href="docs/architecture.md">系统架构</a> · <a href="docs/development.md">开发与测试</a> · <a href="docs/third-party.md">第三方依赖</a>
</p>

<p align="center">
  本项目公开源码，采用 <a href="LICENSE">MITNC-1.0</a> 许可，包含 <strong><a href="CLAUDE.md">NO CLAUDE 使用限制</a></strong>。
</p>
