# MCP 工具接口

项目入口示例为 `.venv/Scripts/python.exe -I -m holmes_research_mcp --profile minimax`。MiniMax 与 Bunny 项目键为 `holmes_research`，Antigravity 项目键为 `holmes-research`。正式 schema 通过 tools/list 获取。Kimi Work 个人插件 `hrm-status` 使用 `kimiwork`，仅提供 `list_servers` 与 `server_status`。Codex 和 Kimi Code 不在默认安装范围。

用户级实验入口使用 `minimaxglobal`、`antigravityglobal` 与 `kimiworklab`。三者的 get_server_rules 还会返回 experiment_access。execute_command 增加 run_as，可选 ubuntu（默认）或 root，workdir 缺省使用当前授权目录，mode 默认 sync，timeout_seconds 默认 60。启用后命令直接执行，关闭时拒绝。requested_user 记录请求身份，实际身份用 id -u 验证。对应审计预留状态为 RESERVED_UBUNTU 和 RESERVED_ROOT。

结果同时包含 structuredContent 和相同的 JSON 文本。一般字段有 server、status、error_code、duration_ms 和 request_id。参数错误返回 isError 和 INVALID_ARGUMENTS，不回显参数。APPROVAL_REQUIRED 也是 isError，表示需要人处理。命令本身非零退出通过 FAILED 与 exit_code 表达，不能用 isError 单独判断实验结果。

|工具|输入|要点|
|---|---|---|
|list_servers|无|返回 servers 数组和用途，不连接主机|
|server_status|server|实际 hostname、user、os、cpu、cores、load、memory_mib、disk_bytes、ssh、detected_at。handoff_check 反映交接脚本和指南是否相同。连接失败为 UNVERIFIED 和 UNKNOWN|
|get_server_rules|server，实验入口可加 project、run、selection_id 和 candidate_offset|root、project、async_limit、sources 和 guidance。实验入口另有 handoff。和服务器 info 返回相同的字段定义、版本、提示与操作模板|
|list_files|server、path、offset=0、limit=50|项目内目录，返回 entries、next_offset、more。过滤隐藏项可能出现空页，按 more 继续|
|read_file|server、path、offset=0、limit=8192|UTF-8 普通文本，text、size、next_offset、truncated。最大文件 32 MiB|
|execute_command|server、command、workdir、timeout_seconds、request_id、mode、实验入口另有 run_as、purpose 和 handoff|普通项目需审批，实验入口依本机授权。sync 限 1–60 秒，async 限 1–604800 秒。命令 UTF-8 最多 8192 字节。启动执行返回 task_id、状态及可用日志|
|query_result|server、task_id、offset=0、limit=8192|stdout、stderr、各自的 _page 元数据、started_at、ended_at、observed_at、exit_code。断线后仍查这个编号|
|cancel_task|server、task_id、request_id|一次性申请 TERM，必须与原服务和登记一致。不承诺所有实验都可取消|
|upload_file|server、local_path、remote_path、request_id|仅当前 server 的本地交换目录，上传审批绑定快照摘要|
|download_file|server、remote_path、local_path、request_id|审批后下载，双方校验 size、sha256。已有文件返回 EXISTS|
|get_operation_logs|server、profile、task_id、since、until 均可选，offset=0、limit=50|本地审计按时间倒序返回 entries，时间使用 UTC ISO 8601，默认不含命令和 stdout 正文|

## 参数和重试

- server 只接受 labone 或 labtwo。task_id 由服务生成，含原服务器和 32 位十六进制随机串。request_id 为 1–80 位 ASCII 字母、数字、下划线、连字符，首位必须是字母或数字。全库唯一。严禁填入真实秘密。
- path 和 workdir 包含被批准的项目目录名，可相对科研根或带完整科研根前缀。local_path 使用交换目录内相对路径。父目录必须存在。列表每页 1–200 条，文件与单路日志每页 1–65536 字节。日志两路共享输入偏移。UTF-8 边界可能显示替代字符，需要完整保真时下载原文件并校验。
- 首次写操作得到 approval_id。原参数重调，批准消费后再次重调只返回 replayed 回执，日志请重新 query_result。UNKNOWN、ALREADY_RESERVED 或 INDEX_UPDATE_FAILED 时先查任务、审计和目标，禁止自动重复提交。槽位已满返回 ASYNC_LIMIT，不自动杀任务。
- 远程命令 exit_code 为 Python 进程返回码，信号退出可能为负数，如 -15。没有证据时为 null。观测时间是本地检查时间，起止时间来自服务器。取消未确认可能出现 CANCEL_UNCONFIRMED 或 PROCESS_UNVERIFIED。
- PATH_DENIED、LINK_DENIED、REPARSE_POINT、SENSITIVE_CONTENT、BINARY_FILE、TEXT_TOO_LARGE 阻止文件读取。INTEGRITY、SOURCE_CHANGED 表示未通过完整性检查。cleanup_warning 表示暂存清理未确认。连接错误与处理见 [使用教程](install-for-ai.md)。

## 默认交接流程 v2（保留 v1 历史格式）

获取 get_server_rules.handoff。用 server_status.handoff_check 核实版本，MATCH、MISMATCH、UNVERIFIED 分别表示两份文件一致、存在差异、未能核实。检查不影响普通状态查询。实验端可通过 execute_command 使用其中的 info、list、jobs、show、append 模板。详见[共用指南](research-handoff.md)。

实验入口 get_server_rules 只传 server 时返回离线规则。传 project 后自动读取 handoff_context。存在多个候选时返回 AMBIGUOUS_RUN，按下述流程选择。已有轮次写入必须传刚读到的 read_ref 和 latest 对应的 expected_revision。新轮次才用 0。
### 聊天选轮协议

实验入口的 list_servers 和 server_status 返回 research_policy=run-choice-chat-v2。Kimi Work 的 hrm-status 只负责状态，验收交接请使用 hrm-lab。以下示例名称均为演示。

1. 项目明确、轮次不明时调用 get_server_rules(server="labone", project="sample-project")。用户已明确给出完整轮次时首次查询可直接带 run。接手前核对服务器、项目、完整轮次及版本。进度直接用 status、revision 和 execution.exit_code，缺少的字段报告未知。
2. 多轮的 status 为 AMBIGUOUS_RUN，stop=true、retryable=false、next_action=ASK_USER。只显示 handoff_context.entries 中的序号、run、status、revision、time、actor。每页至多 8 行。用户明确要下一页时才把 next_offset 作为 candidate_offset 传回。不要推荐最新一轮或遍历详情。
3. 听到“选第二个”后，助手在原连接按实际展示顺序定位那一行。把其完整 run 和 selection_id 连同原 server、project 再传给 get_server_rules。用户无须填写标识或打开管理器。缺失、错配、串机或旧批次不能取回详情。选择后重读当前交接，同批标识一起失效。该标识不授予执行权限。
4. 定位失败或 stop=true 时立即向用户或分派者报告，不申请权限、换机、访问本机、查文件、日志或执行命令。收到用户对失败目标的明确纠正后，仅在原连接将 correction_id 作为 selection_id，带更正的完整目标重查。子任务自己读取，不能把其他连接的选择标识当作自己的。
5. 同一连接等待选择或纠正期间，HRM 拦截该服务器的文件、任务、命令和审计补查，无服务器过滤的审计也暂停。list_servers 和 server_status 仍可用于独立诊断。已接受的任务不会被终止。作用域见[安全边界](security.md)。

### 受管实验

以下是 execute_command 的 handoff 示例。

~~~json
{
  "project": "sample-project",
  "run": "20260101-120000-holmes-baseline",
  "expected_revision": 0,
  "goal": "比较已批准的两组基线",
  "summary": "准备按方案启动第一组，尚未核实任务退出",
  "next_step": "核对退出码和两组结果清单",
  "artifacts": ["README.md"]
}
~~~

桌面实验入口同步和异步都支持。async 默认科研，缺少 handoff 报 HANDOFF_REQUIRED。非科研的异步维护才可传 purpose=maintenance。普通同步查询不用附交接。actor 缺省取入口，MiniMax 分派可填 bunny 或 bunny-child。服务器使用 request_id 作为事件号，先核验交接脚本和指南、任务及预期版本，登记 planned 后才启动。成功回执含 handoff.project、run 和 revision。若 HANDOFF_VERSION 或 REVISION_CONFLICT 等错误伴随 command_started=false，原实验命令未启动。若连接丢失或状态 UNKNOWN，先查原任务、show 与对应产物，不换号重提。程序退出时另写自动回执，结果见 handoff_receipt，PENDING 时查询原任务，NEEDS_REVIEW 时核对证据再按授权 reconcile。分析后主动重读，用 append 更新计划、结论和证据，再 show 回查。
