# 站点管理员手册

用户已经有管理员发放的私有配置时，直接执行[安装流程](install-for-ai.md)。以下仅适用于管理自己的服务器。公开的示例使用不可解析的域名和无效占位公钥，无法用来登录。

## 私有清单

将 [servers.example.json](../examples/servers.example.json) 复制到源码树之外，更名为 hrm-servers.private.json。通过可信渠道核对并填写，UTF-8 编码。真实文件、地址、主机公钥和实验记录均不进入公共仓库。禁止在这份清单写入登录私钥、密码、API 密钥、代理命令或额外的 SSH 参数。

|字段|含义|
|---|---|
|version|整数 1|
|root|所有目标使用同一个科研根目录，格式为 /home/ubuntu/加单段名称，名称以小写英文字母开头，后续允许小写字母、数字、下划线和短横线|
|servers|1 到 8 个不同端点，ID 以小写字母开头，只含小写英文和数字，最长 31 位。ID 必须与远端交接中的 server 一致|
|address、port|IPv4 或 DNS 名称和整数端口，固定登录用户 ubuntu。当前不支持 IPv6 字面量或跳板机|
|hostname|系统实际 hostname，必须逐字匹配。不得将相同主机以多个名字重复登记|
|label|便于人类辨识的非敏感标签，最多 48 个字符|
|host_key|目标机器的 Ed25519 **主机公钥** 前两列。只含算法名、一个空格和公钥正文。禁止填入用户登录公钥或私钥|
|handoff|可选。接入已有兼容部署时提供已核实的 script、guide 两个 64 位小写 SHA-256 值，分别绑定该站点的交接程序及指南，所有目标须一致|
|roles|可选。现有部署的两个协作角色 ID，使用小写英文和数字，用于交接元数据。必须与受信脚本兼容|

通过已经验证的服务器控制台，管理员可用下面的只读命令核对目标机器。自己独立确认对应的 IP、端口和主机身份，不要把首次网络扫描结果当成可信来源。

~~~bash
hostname
cut -d ' ' -f 1,2 /etc/ssh/ssh_host_ed25519_key.pub
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
~~~

用户身份与主机身份独立。管理员核对新设备登录公钥指纹后，在现有 SSH 管理流程里仅为已授权的目标授予该设备登录权。离职、丢失或停用时撤销对应单台设备公钥。HRM 安装器没有该权限，也不会改动服务端密钥文件。密钥管理参考 [Microsoft OpenSSH 文档](https://learn.microsoft.com/windows-server/administration/openssh/openssh_keymanagement)。

## 现有实验室

既有部署只需发送可信的私有站点清单。不要向第二台电脑发送已授权客户端配置、数据库或 SSH 身份。清单中的 handoff 摘要必须来自管理员审核过的同一套脚本和指南。校验值只绑定内容，不证明外来脚本安全。HRM 会以 ubuntu 权限执行该程序，绝不能根据远端返回值自动采纳陌生脚本摘要。

实验服务器上持有版本化交接与科研文件。本机任务库、审批和本机任务审计按 Windows 用户、清单摘要隔离。每台电脑的异步限额单独计数，多个电脑不会共用一个配额。共用项目的交接引用和锁可以防止正常接口意外串写或重复启动，不能替代系统级隔离或全局调度。

## 独立新建实验室

仅在用户或管理员已明确授权时准备空白站点。需要 Ubuntu、/usr/bin/python3 对应 Python 3.12、OpenSSH 和可用的 SFTP，科研根目录及项目由 ubuntu 持有，禁止组或其他用户写入。为系统现有用户准备下列目录，未验证现有项目时不要改动或覆盖它们。

~~~text
<root>/
  hrm-test/
  projects/
  docs/
  .hrm/
~~~

首次以不含 handoff 的自有清单进行本地安装，随后在新站点管理员的 Windows 机器上导出按清单生成的交接文件。导出工具不会联网或写入服务器。

~~~powershell
.\Setup.cmd --site "$site" --apply
.\.venv\Scripts\python.exe -I scripts\export_host.py
~~~

产物位于当前本地数据目录的 new-host。包含主机标识，请私有保存。先审阅，再通过现有受控部署方式将目录里的三个文件放到各机科研根下的相同相对位置。目录建议 0700，文件建议 0600，属主 ubuntu。不能覆盖已有目录中的同名文件。保留 UTF-8 LF 和相同字节。已有的 AGENTS.md 和工作区规范由管理员维护，可加入交接指南链接。检查 server_status 返回的 handoff_check 为 MATCH 后才启用交接。只有显示 CONNECTED 时说明连通，不能据此假定交接部署成功。

## Windows 状态和更新

站点清单使用 %LOCALAPPDATA%\\HRM-Sites\\servers.json，信任文件在同目录下独立保存，数据放在 %LOCALAPPDATA%\\HRM-Data-<site_id>。SSH 采用独立参数及固定主机密钥，不读取用户自定义跳板配置。客户端配置只保存启动入口与 profile。

站点变更或重新签发主机密钥时关闭相关客户端，先撤销旧实验授权并安全保留旧目录。由管理员验证新清单，按需将旧 HRM-Sites 完整改名归档，重新执行 Setup.cmd。禁止修改系统 known_hosts 来绕过校验。新清单将产生新的数据库目录，恢复旧配置可能重新启用其历史状态。
