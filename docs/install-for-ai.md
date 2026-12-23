# Windows 新电脑接入手册 · v1.1.0

已装过 HRM 或发现指向现有安装的客户端条目时，先读[原地升级手册](upgrade-for-ai.md)。不要把新仓库覆盖到已有目录，不要把另一台电脑的安装目录复制过来。

目标是让桌面客户端自动发现本地 HRM，并用这台电脑自己的身份访问管理员授权的实验服务器。安装、注册、连通、实验权限、客户端实调是五个独立的验收项。

## 1　确认范围和设备身份

1. 确认目标是当前 Windows 用户。列出用户要求且实际已装的客户端。可选名为 minimax、antigravity、kimi。Bunny 包含在 minimax 内。请勿替用户配置 Codex、Kimi Code 或 Antigravity IDE。
2. 用户只需提供私有文件所在的本地路径。首次使用建议放在个人 Documents 下的 hrm-servers.private.json。不要打开文件后把内容贴回对话。不要从公开仓库、帖子或聊天猜测 IP、别名、主机密钥、端口或密码。
3. 站点文件包含连接地址、服务器身份和校验信息，不能替代登录身份。新电脑需要服务器已授权的 SSH 公钥对应的本机身份。不要移动或复制其他设备的私钥、.venv、Windows 凭据、客户端配置、SQLite 或 DPAPI 备份。
4. 在非管理员 PowerShell 中检查依赖。确认同一台电脑上是否已有安装，若仅其他用户已装，不得读取他们的安装资料。只汇总可用性，不输出密钥和环境变量。

~~~powershell
Get-Command git.exe, uv.exe, ssh.exe, ssh-add.exe -ErrorAction SilentlyContinue
Get-Service ssh-agent | Select-Object Name, Status, StartType
ssh-add.exe -l *> $null
$LASTEXITCODE
~~~

已获准安装依赖时可按 [Astral 安装说明](https://docs.astral.sh/uv/getting-started/installation/) 使用 `winget install --id=astral-sh.uv -e`，安装后重新打开 PowerShell。没有 Git 时可使用 GitHub Release 源码包。系统 OpenSSH Client 缺失、Agent 未启动或密钥未加载时，参照 [Microsoft 的 Windows OpenSSH 密钥说明](https://learn.microsoft.com/windows-server/administration/openssh/openssh_keymanagement)。需要管理员或本人交互时告知用户，勿改系统策略或开启额外服务器服务。

**没有新设备授权时**，请求管理员为当前设备单独登记公钥。若已有合适的已授权身份，只需由用户在本机解锁并加载到 Windows Agent。若需新建身份，在本人同意后由本人运行下面的命令并设置口令。密钥文件路径必须尚未使用。只将生成的 .pub 公钥通过私有可信渠道交给管理员，由其核验指纹后为每台目标机授权。不要把没有 .pub 后缀的文件发给任何人。用户可使用已加载的独立硬件身份代替新建文件。

~~~powershell
$dir = Join-Path $HOME '.ssh'
$key = Join-Path $dir 'hrm_device_ed25519'
if ((Test-Path -LiteralPath $key) -or (Test-Path -LiteralPath "$key.pub")) { throw 'Choose a new path' }
New-Item -ItemType Directory -Force -Path $dir | Out-Null
ssh-keygen.exe -t ed25519 -a 64 -f "$key"
if ($LASTEXITCODE -ne 0) { throw 'Key creation failed' }
ssh-keygen.exe -lf "$key.pub"
ssh-add.exe "$key"
~~~

管理员授权前可以完成本地准备，不能声称已经连接。若服务器登录失败，先核对这台设备公钥的授权范围。禁止改用其他用户、临时跳板、密码猜测或关闭校验。

## 2　获取并核对固定版本

在普通用户可写、不会被其他人修改的本地磁盘目录操作。不要把 HRM 放在临时目录、下载缓存、共享盘或链接目录。

~~~powershell
$parent = Join-Path $HOME 'Apps'
New-Item -ItemType Directory -Path $parent -Force | Out-Null
$repo = Join-Path $parent 'Holmes-Research-MCP'
if (Test-Path -LiteralPath $repo) { throw 'Existing directory. Verify it before reuse.' }
git clone --depth 1 --branch v1.1.0 https://github.com/hrqz007/Holmes-Research-MCP.git "$repo"
if ($LASTEXITCODE -ne 0) { throw 'Clone failed' }
Set-Location -LiteralPath $repo -ErrorAction Stop
$commit = git rev-parse HEAD
if ($LASTEXITCODE) { throw 'Unknown revision' }
$tag = git rev-parse 'refs/tags/v1.1.0^{commit}'
if ($LASTEXITCODE -or $tag -ne $commit) { throw 'Unexpected revision' }
$changes = git status --porcelain
if ($LASTEXITCODE -or $changes) { throw 'Inspect the checkout first' }
~~~

若目录已存在，核对 origin、版本和本地修改，禁止覆盖。不要直接执行从网页复制的远程脚本。没有 Git 时使用[固定版 Windows ZIP](https://github.com/hrqz007/Holmes-Research-MCP/releases/tag/v1.1.0)，按[校验及解压步骤](upgrade-for-ai.md#zip)在空目录核对 SHA-256。新装只需解压新版到最终位置，切换到含 Setup.cmd 的目录继续第 3 步。先阅读 Setup.cmd、scripts/setup_pc.py、inventory.py、onboard.py 与相应客户端适配器。运行时依赖按 uv.lock 安装。预览阶段 uv 可能先准备 Python 解释器。

## 3　预览和执行

先替换站点文件路径，删去没有安装或未获准的客户端名。--connect 表示检查清单内所有主机。用户只允许一部分时，须取得管理员提供的子集清单。未获准联网时只做本地准备。

~~~powershell
$site = Join-Path $HOME 'Documents\hrm-servers.private.json'
if (-not (Test-Path -LiteralPath $site -PathType Leaf)) { throw 'Missing private site file' }
.\Setup.cmd --site "$site" --connect --clients minimax antigravity kimi
if ($LASTEXITCODE -ne 0) { throw 'Preview failed' }
.\Setup.cmd --site "$site" --connect --clients minimax antigravity kimi --apply
if ($LASTEXITCODE -ne 0) { throw 'Check the last completed step before retrying' }
~~~

- 不带 --apply 只显示站点摘要、数量、客户端和计划。核对用户授权范围、site_id 和预期主机数量。预览不探测服务器，不修改客户端。内容变化后须重新预览。
- 只装运行库并导入配置用 `.\Setup.cmd --site "$site" --apply`。已导入后运行 `.\Setup.cmd --connect --apply` 可重新检测全部服务器，不写客户端。
- --apply 使用 uv 创建本仓库 .venv，安装受管 Python 3.12，生成独立的站点信任文件，通过严格 SSH 主机密钥和实际主机名验证身份。连接失败会在本次客户端登记前停止。不会自动授权执行命令。
- 同一份清单可重复导入。遇到 SITE_CONFLICT 或未知的 .venv、同名异源客户端条目时停止，先核对原安装。不要删除其他配置。客户端分步完成，后一步失败保留先前已成功的步骤。
- 老的 Install.cmd 与 scripts/install.ps1 属于工作区安装路径。跨项目安装只使用本页的 Setup.cmd。不要在同一目录混用两套安装流程。

## 4　客户端的收尾动作

|客户端|安装结果和待办|
|---|---|
|MiniMax Code 和 Bunny|用户级 .minimax/mcp.json 下的 holmes_research。完全退出重开，选择任一可信项目。Bunny 主会话与分派任务各自验证一次，不能用主会话的结果代替子任务|
|Antigravity 独立桌面版|用户级 .gemini/config/mcp_config.json 下的 holmes-research。重开后按客户端提示确认，先核对工具名、主机和只读范围|
|Kimi 桌面版 Work|需要本机 PATH 中可用的 python.exe、node.exe 和随 Kimi Work 安装的插件构建工具。安装器只登记个人插件 hrm-lab。请本人在 Work 个人插件中选择并确认安装「HRM 科研实验（可用 root）」。hrm-status 只列清单和状态。没有构建工具时保留前两项并报告 Kimi 未接入|

安装路径需要保持稳定。已有同名项目配置可能优先于全局配置。重新打开客户端以载入更新。用户无需在每次开机后手工启动 HRM 管理器。若 ssh-agent 未加载身份，先由用户解锁。

## 5　只读验收与实验权限

对每个获准会话发送下面的提示。真实客户端可能消耗订阅额度，需在用户已有授权内使用。

> 仅通过当前客户端的 HRM 工具运行 list_servers。按我的目标选择一台机器，用 server_status 验证用户和连接，读取 get_server_rules 的离线规则。只回复是否通过、交接版本是否匹配和工具名称，禁止列出真实连接资料、执行实验、改文件或申请付费服务。

Bunny 应再分派一个全新任务，让子任务亲自重复同一只读检查。分别保留工具卡或本机脱敏审计。显示 11 个工具只验证本地协议，不能代替厂商应用实调。未实调标 NOT TESTED。没有交接脚本的普通站点可以只验证连接，不宣称已具备跨机交接。

**命令授权由用户另行决定。** 运行 HRM.cmd，在管理器中逐个核对客户端、主机和实验授权范围。启用实验入口后，其所有可见工作区都有可能请求 root。仅以 ubuntu 开始普通实验，上传、下载和取消仍须单独审批。请勿为了完成连通测试而自动开启实验权限。查看现有授权用以下命令。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
& $py -I -m holmes_research_mcp experiment-access status
~~~

获得实验授权后，先通过 get_server_rules(server,project,run) 读取已获准的交接。只给项目且多轮并存时仅列候选，等用户在对话里选序号或轮次。助手带上原候选的 selection_id 重查。不增加 HRM 选轮审批。按[升级后的只读验收](upgrade-for-ai.md#verify)核对 run-choice-chat-v2、跨项目调用、Bunny 独立分派和错误停止。新电脑没有旧任务的本机标记，原查询或取消接口可能返回 TASK_NOT_FOUND。通过同机 context、show、jobs 和产物核对，不复制旧电脑的数据库，不重复启动。详见[共用指南](research-handoff.md)。

## 6　故障和撤回

|提示|处理|
|---|---|
|AMBIGUOUS_RUN / RUN_SELECTION_REQUIRED|只给候选，等用户在聊天选择。不可自己按时间挑选，不能把选择当作执行授权|
|HANDOFF_NOT_FOUND / NO_HANDOFF / LOOKUP_STOPPED|报告真实错误并停止。只在用户纠正后用原连接的更正标识查询，不换机、不申请目录权限|
|SSH_AGENT_UNAVAILABLE / SSH_AUTH|确认 Windows Agent 已启动、已加载当前身份、该公钥已在对应主机授权。不要让用户把私钥发到聊天|
|SSH_HOST_KEY / IDENTITY_MISMATCH|暂停该主机，向管理员独立核对主机公钥、实际 hostname，以及是否发生重装。不要自动接受新密钥|
|HANDOFF_VERSION / MISMATCH / UNVERIFIED|核对站点的脚本和指南摘要。连接可能成功，但交接还未验证。禁止自动覆盖远端文件|
|SITE_NOT_READY / SITE_CONFLICT|核对私有清单、同机旧配置及独立信任文件。身份轮换时先备份并由管理员处理|
|NAME_CONFLICT / PROJECT_OVERRIDES_GLOBAL|核对现有项目和用户配置的来源。只处理经授权的 HRM 条目|
|EXPERIMENT_ACCESS_DISABLED|已连接但未授权执行。报告状态即可，不得自批|

先撤销实验权限，关闭客户端。管理器可预览解绑与回滚。以下命令先预览单一用户级条目，核对后再对原命令附加 --apply。Kimi 在 Work 手动卸载并移除个人列表。完全卸载前确认没有依赖此运行库的其他入口，之后使用 Uninstall.cmd。保留站点清单、实验记录和远端任务，不要删除系统 SSH 文件。

~~~powershell
& $py -I -m holmes_research_mcp client uninstall minimax --global-config
& $py -I -m holmes_research_mcp client uninstall antigravity --global-config
~~~

最终逐项汇报版本、本地运行库、各主机校验、各客户端注册、本地握手、真实会话、Bunny 分派、实验授权和遗留事项。只报告脱敏状态。
