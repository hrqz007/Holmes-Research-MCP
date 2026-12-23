# 给 AI 的 Windows 原地升级手册 · v1.1.0

适用于已用 Setup.cmd 安装的公开版。新电脑请读[首次接入](install-for-ai.md)。先在 GitHub 上看目标版本的 [AGENTS.md](../AGENTS.md)、[变更记录](../CHANGELOG.md)、[安全边界](security.md) 和本页，再更新本地旧版。不要从不明镜像下载脚本。维护对象是这一台电脑的当前 Windows 用户。

## 1　先识别安装

- 用已知的安装路径，或从用户已授权检查的 HRM 启动项确认真正使用的路径。只检查本机对应条目，不输出整份配置。存在多个副本、私有定制版、非受管环境或不同来源时先确认对象，不要猜目录。
- 保存用户工作。确认没有正在提交、传输或取消的操作后，退出关联客户端、管理器和插件后台，保留原任务标识和服务器任务。不要强杀、取消或重跑实验。
- 选 Git 或 Windows ZIP 其中一种方式更新源码。保留原安装绝对路径、受管 .venv、Windows 用户、站点文件、主机信任、客户端注册和本机数据库。不要重新申请实验授权。安装路径改变会影响原有入口和授权识别。先在本机用原版本的 experiment-access status 记录各入口授权状态以便对照，禁止将结果贴到公开位置。
- 以下用普通 PowerShell 7，从同一个会话运行。使用原安装路径替换示例。回退目录必须在仓库外，仅保存在本机。升级前后只比较状态，不要把私有文件写进仓库、备份包、聊天或日志。

~~~powershell
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $HOME 'Apps\Holmes-Research-MCP')).Path
Set-Location -LiteralPath $repo
$marker = Join-Path $repo '.venv\.hrm-managed'
if ((Get-Content -Raw -LiteralPath $marker).Trim() -ne $repo) { throw 'Wrong installation' }
$work = Join-Path $env:TEMP ('hrm-upgrade-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$tag = 'v1.1.0'
~~~

## 2A　Git 安装，包括旧版浅克隆

只允许干净的官方独立检出。以下命令以 HTTPS 官方地址为例。其他来源先核验，勿自动改写 origin。先看升级差异，检查新增文件是否与未跟踪或忽略的本地文件冲突。不要清空、暂存、强推或丢弃本地改动。

~~~powershell
function Invoke-HrmGit {
    $output = & git.exe @args
    if ($LASTEXITCODE -ne 0) { throw 'Git step failed. No forced recovery.' }
    $output
}
if ((Resolve-Path -LiteralPath (Invoke-HrmGit rev-parse --show-toplevel)).Path -ne $repo) {
    throw 'Wrong checkout'
}
if ((Invoke-HrmGit remote get-url origin) -ne 'https://github.com/hrqz007/Holmes-Research-MCP.git') {
    throw 'Verify the source first'
}
if (Invoke-HrmGit status --porcelain) { throw 'Keep local changes intact' }
$old = Invoke-HrmGit rev-parse HEAD
$old | Set-Content -LiteralPath (Join-Path $work 'previous-commit.txt')
Invoke-HrmGit archive --format=zip "--output=$work\previous-source.zip" HEAD
Invoke-HrmGit fetch --no-tags origin 'refs/tags/v1.1.0:refs/tags/v1.1.0'
$target = Invoke-HrmGit rev-parse 'refs/tags/v1.1.0^{commit}'
Invoke-HrmGit merge-base --is-ancestor HEAD $target
$added = @(Invoke-HrmGit diff --diff-filter=A --name-only HEAD $target)
foreach ($file in $added) {
    if (Test-Path -LiteralPath (Join-Path $repo $file)) { throw 'New path already exists' }
}
Invoke-HrmGit diff --stat HEAD $target
~~~

对照[官方发布页](https://github.com/hrqz007/Holmes-Research-MCP/releases/tag/v1.1.0)的标签目标。发现标签冲突、本地分叉、目标不是预期提交或新文件会覆盖私有文件时停止。版本相同可跳过源码更新，直接进行第 3 步。核对完成后只做快进更新。

~~~powershell
Invoke-HrmGit merge --ff-only $target
if ((Invoke-HrmGit rev-parse HEAD) -ne $target) { throw 'Wrong checkout version' }
~~~

<a id="zip"></a>
## 2B　Windows ZIP 安装

只使用官方 Release 中的 Windows 专用包和同版本 SHA256SUMS.txt。不要混用 GitHub 自动生成的 Source code 归档。首次安装只需以下函数和新版包，解压到全新目录后，将完整源码文件夹放到最终安装位置再执行 Setup.cmd。若是从旧版 ZIP 升级，先完成第 1 步，保留原运行库，另外下载 v1.0.0 作逐文件基准。

~~~powershell
function Get-HrmPublicPackage([string]$Version, [string]$Destination) {
    if ($Version -notin @('1.0.0','1.1.0')) { throw 'Unexpected release' }
    $base = "https://github.com/hrqz007/Holmes-Research-MCP/releases/download/v$Version"
    $name = "Holmes-Research-MCP-$Version-Windows.zip"
    $folder = Join-Path $Destination $Version
    if (Test-Path -LiteralPath $folder) { throw 'Use a new directory' }
    New-Item -ItemType Directory -Path $folder | Out-Null
    $file = Join-Path $folder $name
    $sums = Join-Path $folder 'SHA256SUMS.txt'
    Invoke-WebRequest "$base/$name" -OutFile $file -ErrorAction Stop
    Invoke-WebRequest "$base/SHA256SUMS.txt" -OutFile $sums -ErrorAction Stop
    $pattern = '^([a-fA-F0-9]{64})\s+\*?' + [regex]::Escape($name) + '$'
    $rows = @(Get-Content -LiteralPath $sums | Where-Object { $_ -match $pattern })
    if ($rows.Count -ne 1 -or $rows[0] -notmatch $pattern) { throw 'Invalid checksum entry' }
    $expected = $Matches[1]
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $expected) {
        throw 'Package verification failed'
    }
    Expand-Archive -LiteralPath $file -DestinationPath $folder -ErrorAction Stop
    (Resolve-Path -LiteralPath (Join-Path $folder 'Holmes-Research-MCP')).Path
}
if (-not (Get-Variable -Name work -ValueOnly -ErrorAction SilentlyContinue)) {
    $work = Join-Path $env:TEMP ('hrm-packages-' + [guid]::NewGuid().ToString('N'))
}
$newSource = Get-HrmPublicPackage '1.1.0' $work
~~~

以下步骤仅用于原安装为 v1.0.0 Windows ZIP 的情况。不要对 Git 目录执行。检查所有旧版文件与官方包逐字节相同，并确认新版新增文件没有同名冲突。原版包和解压目录留作回退。遇到自定义修改先保留，禁止自动覆盖。已有 v1.1.0 时核对同版源码后直接走第 3 步。

~~~powershell
if (Test-Path -LiteralPath (Join-Path $repo '.git')) { throw 'Use the Git procedure' }
$oldSource = Get-HrmPublicPackage '1.0.0' $work
function Get-HrmFileMap([string]$Root) {
    $map = @{}
    foreach ($file in Get-ChildItem -LiteralPath $Root -Force -File -Recurse) {
        $rel = [IO.Path]::GetRelativePath($Root, $file.FullName)
        $map[$rel] = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    }
    $map
}
$baseMap = Get-HrmFileMap $oldSource
$newMap = Get-HrmFileMap $newSource
if (!$baseMap['Setup.cmd'] -or !$newMap['Setup.cmd']) { throw 'Unexpected package layout' }
foreach ($rel in $baseMap.Keys) {
    if (!$newMap.ContainsKey($rel)) { throw 'Unexpected file removal' }
}
foreach ($rel in $newMap.Keys) {
    $dest = Join-Path $repo $rel
    $part = $repo
    foreach ($piece in ($rel -split '[\\/]')) {
        $part = Join-Path $part $piece
        if (Test-Path -LiteralPath $part) {
            $item = Get-Item -Force -LiteralPath $part
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked path' }
        }
    }
    if ($baseMap.ContainsKey($rel)) {
        if ((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -ne $baseMap[$rel]) {
            throw 'Preserve modified source and inspect locally'
        }
    } elseif (Test-Path -LiteralPath $dest) { throw 'New file would overwrite a local item' }
}
foreach ($rel in $newMap.Keys) {
    if ($newMap[$rel] -eq $baseMap[$rel]) { continue }
    $dest = Join-Path $repo $rel
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest)) | Out-Null
    Copy-Item -LiteralPath (Join-Path $newSource $rel) -Destination $dest -ErrorAction Stop
    if ((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -ne $newMap[$rel]) {
        throw 'Copied file differs'
    }
}
~~~

## 3　预览和原地同步运行库

--upgrade 只使用原目录已核验的源码和 uv.lock，不下载新的 HRM 源码。uv 可能需要获取已锁定的 Python 和依赖。该入口要求已有受管运行库，校验已登记站点及独立的主机信任文件，不接受 --site 和 --clients。发现身份、目标或信任异常时停止，不要自行重建。

~~~powershell
Set-Location -LiteralPath $repo
.\Setup.cmd --upgrade
if ($LASTEXITCODE) { throw 'Upgrade preflight failed' }
~~~

核对预览显示 operation=upgrade、version=1.1.0、站点摘要与预期主机数量一致、无客户端登记和新增授权。确认与用户委托一致后执行。

~~~powershell
.\Setup.cmd --upgrade --apply
if ($LASTEXITCODE) { throw 'Check the failed step before proceeding' }
& .\.venv\Scripts\python.exe -I -c "from importlib.metadata import version; assert version('holmes-research-mcp')=='1.1.0'"
if ($LASTEXITCODE) { throw 'Runtime mismatch' }
~~~

预期 HRM_UPGRADE_OK 和 run-choice-chat-v2。已有授权数量应与升级前一致。默认不联系实验服务器。只有用户已授权检查清单内全部服务器时，才在预览和执行两次命令都加 --connect。只准检查部分服务器时，在客户端按明确的单台目标验收。连通失败不会自动回滚已同步的运行库。升级不替用户修复独立的登录和注册问题。

<a id="verify"></a>
## 4　只读验收

重载客户端的 HRM 服务或完全退出并重新打开软件。避免复用旧进程及旧选择标识。用户已允许使用现有订阅时，逐项验收。只报告脱敏状态，不发送工具原始返回、真实名称、内部标识或日志。

|检查|通过条件|
|---|---|
|MiniMax Code 普通会话、Bunny 主会话、Kimi Work hrm-lab、Antigravity 独立版|在可信的其他项目或非项目会话调用 list_servers，实验入口返回 research_policy=run-choice-chat-v2，指定服务器的 server_status 身份核验成功。使用共享交接的站点另查 handoff_check=MATCH|
|Bunny 新分派任务|子任务用自己的工具完成核验，查看其独立调用卡片，不能用主会话回复代替|
|已授权的多轮样本|只说“继续指定服务器的指定项目，只报进度”。未指定轮次时仅给候选。在原聊天选择“第二个”，核对返回的完整轮次与显示的第二项一致。无需另开 HRM 管理器|
|错误停止|在明确获准的测试项目中使用不存在的完整轮次。只报告错误，不换机、不补查目录、配置和日志、不另行申请权限。用户纠正后再核验|

未授权实验入口时只做清单和状态验证，不为通过测试开启权限。只有一轮时直接读取是正常结果，不能据此判断多轮验证通过。未实调的项目注明“未验证”。禁止启动实验、修改交接、重跑失败样本、调用本地模型或使用额外付费服务。

## 5　异常与回退

先停止新操作，保留原机与任务编号。若只是连接或 Agent 故障，按[故障说明](install-for-ai.md)核实，不要用回退改变权限。

- Git 安装回退前检查工作树干净、旧提交等于备份的已核实版本。在原目录执行 `git switch --detach $old`，再按旧版入口预览和恢复。保留原分支，不做强制重置。
- ZIP 安装回退时，对照旧包与新版清单，仅在当前文件仍与刚复制的版本匹配时恢复原文件。仅新版新增且未改动的文件可移至本地回退目录保存。任何其他差异先人工核查，禁止递归清空安装路径。
- v1.0.0 没有 --upgrade。在原目录先执行 .\Setup.cmd，再执行 .\Setup.cmd --apply。不要带 --clients 或 --site，不删除 .venv、站点、数据库、凭据、实验数据或授权。恢复后重新加载服务并复查。旧版没有聊天选轮保护，恢复后不要继续依赖新版功能。
