# HRM 安装与维护约定

若任务是安装客户端，先阅读 [docs/install-for-ai.md](docs/install-for-ai.md) 和 [docs/security.md](docs/security.md)。若任务是维护站点，先阅读 [docs/site.md](docs/site.md)。遵守 [LICENSE](LICENSE) 和 [CLAUDE.md](CLAUDE.md)。

- 只在用户授权的 Windows 用户、主机及客户端范围内操作。源码目录只放公开内容。真实配置必须在仓库外，通过本地文件路径传给 Setup.cmd。禁止将真实清单、SSH 密钥、登录材料、客户端配置、完整终端日志或数据库发给聊天、GitHub 或其他服务。
- 先预览再应用。安装不含实验授权、付费实验、服务器修改、切换到其他主机、放宽 SSH 校验或导入别人的身份。若需手工操作，说明要处理的窗口和原因。已授权的独立步骤可以继续。
- MiniMax 与 Bunny 共用配置。选择 Kimi Work 桌面版与独立 Antigravity。不得顺带注册其他客户端。只读验收从 list_servers、server_status 开始。真实客户端会话要与本地协议测试分开报告。
- 承接实验前按 [skills/hrm/SKILL.md](skills/hrm/SKILL.md) 先读所选服务器的交接。轮次不明时返回候选。禁止用最新一轮替代用户选择。纯查询不写交接。
- 维护代码时用隔离目录和模拟地址测试。执行 uv lock --check、pytest、ruff 和公开内容检查。禁止通过安装器自动执行下载的第三方项目脚本或改动系统 SSH 配置。
