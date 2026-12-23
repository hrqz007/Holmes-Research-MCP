# 构建与验证

面向 Windows x64、uv 管理的 CPython 3.12 和系统 OpenSSH。源码按 MITNC-1.0 发布。仓库不包含私有站点、真实测试记录、身份文件、客户端登录或旧版私有提交历史。

~~~powershell
uv sync --frozen --managed-python --python 3.12 --link-mode copy
$py = '.\.venv\Scripts\python.exe'
& $py -I -m pytest -q
& $py -I -m ruff check src scripts tests
& $py -I -m ruff format --check src scripts tests
uv lock --check
uv pip check
~~~

开发测试请使用独立工作副本，避免与部署目录的受管 .venv 混用。测试目录通过 conftest 隔离站点和数据库。labone、labtwo 为离线模拟主机，未配置真实清单时禁止 SSH。不要把演示主机数量或标识写进真实工作流。

## v1.1.0 升级验证

在隔离 Windows 用户数据目录中，使用虚构地址和临时数据库分别验证新装、旧版 Git 浅克隆升级、Windows ZIP 升级和重复同步。检查原有站点文件、独立主机信任、模拟注册、授权、设置和审计记录保持一致。不要让演示配置连接真实服务器。安装包不含 Python 运行库、私有数据或已登录客户端。

## 首次发布的验证范围

- Windows 自动化覆盖配置字段校验、动态服务器限制、只读入口、DPAPI 备份、授权、审批、任务状态、文件边界和 stdio 握手。测试使用假数据，不能代替真实连通性。
- 在隔离 Windows 用户目录下以独立私有清单验证两台已授权服务器的 SSH 登录身份、交接摘要和多轮消歧。测试没有变更服务端项目、账户、授权或运行中的实验。
- 模拟用户级配置验证了 MiniMax 和 Antigravity 的启动入口。单独验证 Kimi Work 启动桥和协议，不声称已经在另一台物理电脑上登录厂商应用。插件构建器、登录、文件夹信任及授权界面仍以目标设备实际状态为准。
- 不支持把 WSL、Linux 或 macOS 当作 Windows 客户端。未验证所有操作系统版本、厂商版本、网络策略和容器。生产接入前按[验收步骤](install-for-ai.md)逐项复核。

更多细节见[架构](architecture.md)、[安全边界](security.md)和[工具契约](tools.md)。
