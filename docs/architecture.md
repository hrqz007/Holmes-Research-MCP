# 架构与生命周期

```text
本机 MiniMax / Bunny / Kimi Work / Antigravity
           │ 客户端按用户配置、项目配置或 Work 插件启动本地 stdio
           ▼
FastMCP → 严格输入校验 → Service → 独立 SSH 白名单、版本化的只读规则
                           │                  │
中文管理器 ── 授权与撤销 ── SQLite WAL        Windows OpenSSH
                           │                  │
               任务索引、操作回执、审计        Ubuntu 临时 Python 或 SFTP
                                              └─ .hrm/jobs/<task_id>
```

## 连接内的实验定位

桌面实验入口在 Service 中按已登记服务器建立 SelectionGuard。候选匹配、错误停止和同机请求准入在每台机器的独立锁内判断。跨机器的审计查询按固定顺序取锁。实验执行不占用选轮锁。候选不写进数据库，不新增审批类型，重连后重新读取目标服务器的交接。

## 进程与信任边界

`server.py` 使用官方 mcp 1.30.0 的 FastMCP 注册工具，扩展调用入口检查 JSON Schema 多余参数，在线程中执行阻塞 I/O。stdout 只承载 UTF-8 JSON-RPC。[stdio 规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)规定了消息的行边界。没有 HTTP 服务、端口、代理、驻留监控或云端中转。Python 3.12 为本次安装版本，运行时依赖由 uv.lock 锁定。界面和诊断按需运行，不是远端实验的存活条件。

`core.py` 统一调度，`inventory.py` 加载当前用户的私有主机清单，`policy.py` 绑定服务器标识、期望 hostname 与路径规则。用户可变的每机目录、并发数和连接超时在本机 SQLite settings。客户端只能选择已登记的服务器标识，不可传入目标地址、SSH 用户或 SSH 参数。SSH 使用系统目录下原生程序、参数数组与禁止转发选项。补入由系统接口取得的 ProgramData，适应部分 stdio 客户端的最小环境。

`transport.py` 把本地可信 worker.py 压缩后作为固定 Python 引导代码传给登录 shell。请求数据仅走 stdin JSON。服务器不需要安装任何 Python 包，worker 使用标准库。路径通过目录文件描述符逐级打开。项目入口的命令逐条审批。实验入口由 experiment_access 表核对安装路径、profile 和服务器，获授权后在同一事务内预留请求。默认用 ubuntu，显式 root 经现有 sudo -n 切换。对该子进程检查 sudo 名称、真实 UID 和有效 UID，再复核进程组等信息。文件由原生 sftp.exe 批处理传送，命令文本只包含预设操作和随机十六进制暂存名。客户端提供的中文路径不会插入终端命令。

## 状态机与并发

实验权限独立于单次审批。关闭实验授权会拒绝新命令。目录变化只撤销单次待审及未消费批准。用户界面、命令行与有效范围见[全局入口](install-for-ai.md)。

`storage.py` 每次事务独立连接，WAL、同步 FULL、15 秒争用超时。schema 版本 1，创建语句可重入，拒绝未知较新版本。requests.rid 全库唯一，绑定 profile、server、操作、规范化参数、作用域和上传摘要。SQLite BEGIN IMMEDIATE 串行化审批消费、槽位预留和任务登记。长网络操作在事务之外。审批决策由 `manager.py` 本机处理，MCP 不提供批准工具。

- PENDING → APPROVED 或 DENIED。待审 10 分钟，批准后有效 5 分钟。过期为 EXPIRED，修改该服务器设置将未用授权标记为 REVOKED。已消费的批准变为 USED。
- 本地先登记 SUBMITTING。远端以独占 mkdir 创建任务目录并原子替换元数据和退出文件。远端每次核对启动标识和任务绑定。重试只返回登记结果或已有回执，用户通过原编号 query_result 获取新状态。
- 每台服务器默认 1 个异步名额，允许用户设为 1–8。SUBMITTING、RUNNING 和 UNKNOWN 占用名额。仅统计当前共享索引中的异步任务。跨电脑、同步命令和 HRM 外进程不受该上限控制。没有常驻轮询，完成后需要主动查询以回收名额。
- 远程启动通过 fork、setsid、忽略 HUP、重定向标准流实现。临时监护进程为子进程建立独立会话，写入 meta、identity、events、stdout、stderr 和 exit。极短命令可能在采样前退出，此时使用 wait 的真实退出码，禁止凭缺失的身份取消。
- 查询确认 RUNNING 要求 owner、boot、启动时钟 tick、PID、PGID、SID 及父子关系匹配。监护进程自身在 SSH 结束后会被重新托管，所以不依赖它的原父 PID。取消仅写入与当前身份相符的请求，由原监护进程在子进程尚未回收时复核，向其进程组发 TERM。无强杀机制。已确认的终态来自退出记录，连接中断、身份不明、残余同组进程或缺失退出记录为 UNKNOWN。
- 任务终态为 SUCCEEDED、FAILED、CANCELLED 或 TIMED_OUT。查询断线时本次返回 UNKNOWN，数据库中已确认的终态不会被网络故障覆盖。任务登记后、远端启动前本地崩溃也可能留下 UNKNOWN；保持占位，人工核对，不自动重发。

## 文件和历史系统

默认本地根为 `%LOCALAPPDATA%\HRM-Data-<site_id>\exchange\<server>`，远端为 `/home/ubuntu/research-lab/hrm-test`。快照分块 1 MiB，SFTP 独立连接沿用相同别名和严格指纹检查。远端先通过已核实的会话独占创建 128 位随机目录，确保 SFTP 目标只在原机准备，随后原机复验。临时文件校验后以硬链接独占发布，再去除临时名。要求目标和暂存位置在同一支持硬链接的文件系统。网络故障可能留下暂存，不承诺跨系统两阶段事务。

|旧系统用途|HRM 对应能力|差异|
|---|---|---|
|TAT 连接与状态|server_status|返回 SSH 与主机身份，不表示 TAT 在线|
|发送命令、查询结果|execute_command、query_result|使用本地请求号、远端任务号和退出记录，无 TAT 命令 ID|
|传输和回执|upload_file、download_file|原生 SFTP、字节数和 SHA-256，不能复用 TAT 上传句柄|
