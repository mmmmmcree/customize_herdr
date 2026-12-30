# Herdr 通过 dflink 查找远程电脑

主控端（PC0）与远程从机（**Windows / Linux / macOS**）都需要能运行 Herdr（`herdr-core` / `hc`），且已通过独立安装的 [dflink](https://github.com/mmmmmcree/dflink) CLI 完成配对。示例中的 `<peer>` 用从机的 dflink 名称或节点 ID 替换。只需在主控端保留本仓库和 Python 3.10+。普通主题安装不会开通远程登录。

**已有连接可以直接升级。** 更新主控端仓库时，请同时保留 `scripts/dflink_machine.py` 和相邻的 `scripts/herdr_remote/` 目录。只要仓库路径、Python 路径和设备配对不变，Herdr 已保存的连接仍能重连。无需重复执行 `prepare`、初始化从机或重新安装主题。

`status` 显示的是 dflink 的设备连接状态。即使显示 `connected`，仍需单独验证 SSH 是否可用。运行 `hc machine ls` 可查看已注册到 Herdr 的机器。

## 1. 在主控端准备专用密钥与引导脚本

在仓库目录打开终端，确认目标设备显示为 `connected`：

```powershell
python scripts/dflink_machine.py status
python scripts/dflink_machine.py prepare <peer>
```

`prepare` 会在主控端的 `~/.ssh/` 下创建或复用专用 Ed25519 密钥（`herdr-dflink-<node_id>`），只把 `pc0.pub` 与对应平台的引导脚本导出到 `local/herdr-ssh-<node_id>/`（Windows 复制 `setup-pc1.ps1`，Linux / macOS 复制 `setup-unix.sh`；**私钥留在主控端**），并直接打印可用的 `dflink cp` 传输命令。

若为私钥设置了口令，后台无交互重连需提前加载到 `ssh-agent`：

- **Windows**：先在管理员 PowerShell 启用 `ssh-agent`，再按 `prepare` 输出运行 `ssh-add.exe`：
  ```powershell
  Set-Service -Name ssh-agent -StartupType Automatic
  Start-Service -Name ssh-agent
  ```
- **macOS**：`ssh-add --apple-use-keychain ~/.ssh/herdr-dflink-<node_id>`
- **Linux**：`ssh-add ~/.ssh/herdr-dflink-<node_id>`

（如留空口令，可跳过加载步骤。）

## 2. 在从机初始化 OpenSSH

仅在允许开启远程登录的电脑上执行。已有自定义 SSH 配置请看文末「已有 SSH」。

### 2A. Windows 从机

先用平时的账户启动 Herdr 并保持打开。再用**同一账户**的管理员 PowerShell 进入 `pc0.pub` 与 `setup-pc1.ps1` 所在目录，执行 `prepare` 打印的命令：

```powershell
.\setup-pc1.ps1 -MasterNode <master_node_id>
```

若从机无法调用 `dflink`，先运行 `.\setup-pc1.ps1 -Check` 核对 `DflinkSources` 中唯一的来源地址，再改用 `.\setup-pc1.ps1 -MasterIP <实际来源地址>`。核对两边公钥指纹一致后输入 `YES`。保留结尾输出的 **账户名** 和 **Ed25519 主机指纹**。

### 2B. Linux 从机

若尚未安装 OpenSSH Server，先按发行版安装（例如 Ubuntu / Debian）：

```bash
sudo apt update && sudo apt install -y openssh-server
```

然后在 `pc0.pub` 与 `setup-unix.sh` 所在目录以普通桌面用户运行（脚本内部会在需要时调用 `sudo`，**不要直接用 `root` 运行**）：

```bash
bash setup-unix.sh --master-node <master_node_id>
```

脚本会核对公钥指纹并询问 `YES`，自动完成：
1. 启用并启动 `ssh` / `sshd`（缺失主机密钥时执行 `ssh-keygen -A`）；
2. 开启 `loginctl enable-linger -- "$USER"`（防止注销桌面后 Herdr 终端被结束）；
3. 写入 `~/.ssh/authorized_keys`（默认附带 `no-agent-forwarding,no-port-forwarding,no-X11-forwarding` 限制，权限 `700`/`600`，重复执行幂等）；
4. 检查 `herdr-core`（加 `--install-herdr` 可在缺失时自动安装），并输出 **账户名**、**Ed25519 主机指纹** 与可直接复制回主控端执行的 `add` 命令。

### 2C. macOS 从机

1. 打开 **系统设置 → 通用 → 共享 → 远程登录（Remote Login）**，允许当前用户通过 SSH 登录。
2. 若希望锁屏或无人操作时保持可达，在电源/节能设置中关闭休眠或按需配置 `caffeinate`。
3. 在 `pc0.pub` 与 `setup-unix.sh` 所在目录运行（以普通用户执行）：
   ```bash
   bash setup-unix.sh --master-node <master_node_id>
   ```
4. 记录结尾输出的 **账户名** 与 **Ed25519 主机指纹**。

> macOS 说明：如果通过桌面版 Herdr 安装 `herdr-core`，后台终端的隐私权限（辅助功能、输入监控、目录访问等）属于 `Herdr Core.app` 而非 `Herdr.app`。`dflink_machine.py` 与 `setup-unix.sh` 会自动探测 `~/.local/bin`、`/opt/homebrew/bin` 与 `/usr/local/bin`。

## 3. 回主控端验证并注册到 Herdr

推荐直接传入从机上看到的 `--host-fingerprint`（避免部分终端/ConPTY 下交互提示读取 EOF，且脚本直接用 `ssh` 探测主机密钥，绕开 Windows 自带 OpenSSH 9.5 `ssh-keyscan` 与新版 OpenSSH 10+ 的 KEX 兼容问题）：

```powershell
python scripts/dflink_machine.py add <peer> --user '<account>' --name slave --host-fingerprint 'SHA256:<从机显示的指纹>'
```

也可以省略 `--host-fingerprint`，在交互终端中核对脚本打印的指纹并输入 `yes`。若对端尚未安装 `herdr-core`（或版本过旧），可追加 `--install` 让 Herdr 自动安装/升级。

验证连接并创建远程 Space：

```powershell
hc machine ls
hc exec --on slave hostname
herdr-app do space.new --machine slave --name "Remote"
```

（Windows 下若 `hc` 未加入 `PATH`，可写 `hc.exe`。）

## 连接未成功时

1. 在主控端运行 `python scripts/dflink_machine.py doctor <peer>`。此检查只读取 SSH 协议问候信息，不使用密码或密钥；看到 `HTTP 502` 说明在 SSH 身份验证之前收到了 HTTP 网关错误。请先核对 SSH 监听、入站规则和网络路径。
2. 在从机执行只读诊断：
   - Windows：`.\setup-pc1.ps1 -Check`
   - Linux / macOS：`bash setup-unix.sh --check`
   重点核对 SSH 服务/监听端口、Ed25519 主机指纹、`~/.ssh` 权限、`$HOME` 是否被设成组/其他人可写（`StrictModes` 会拒绝公钥）、Linux `SystemdLinger` 以及 `HerdrCore` 是否存在。
3. 若出现 `Permission denied (publickey)`：确认 `--user` 与从机 `whoami` 一致、公钥已写入 `~/.ssh/authorized_keys`、若私钥有口令则已加载到 `ssh-agent`。
4. 若提示主机指纹不匹配：脚本不会覆盖已有 `~/.ssh/known_hosts` 记录，请先在从机重新核对 `/etc/ssh/ssh_host_ed25519_key.pub` 并查明原因。
5. 若企业/VPN 网络封禁了 22 端口，或虚拟网卡拦截同网段访问导致直连收 `HTTP 502`，可将从机 `sshd` 改到允许的端口（如 `36000`），并在主控端的 `doctor` 与 `add` 中加上 `--port 36000 --bind-address auto`（或显式传入局域网网卡 IP），让 SSH 绑定物理局域网地址直连。

## 换 IP、断线和移除

- `dflink_machine.py` 通过 `hc machine add --via` 每次重连都调用 `dflink status --json` 查询绑定的节点 ID，只使用当前已连接节点的 IP，并用 `HostKeyAlias=herdr-dflink-<node_id>` 固定主机密钥，换 IP 不会触发 `known_hosts` 冲突，也不会被同名设备冒充。
- 从机换 IP 无需改配置。**Windows 从机**在主控端换 IP 时，需在从机管理员 PowerShell 更新防火墙规则：`Set-NetFirewallRule -Name OpenSSH-Server-In-TCP -RemoteAddress <新主控端IP>`。
- 出现 `needs_login` 时可先排查网络/密钥，再执行 `hc machine login slave`。远程 Space 暂不运行本仓库的本地 Git 助手。
- 移动本仓库、更换 Python 路径或重新配对 `dflink` 后，先执行 `hc machine rm slave`，再重新运行 `add`。移除记录不会终止远程程序或关闭 SSH。

## 已有 SSH

已有 SSH 服务器时保留原配置，确认开启公钥登录并启用 Ed25519 主机密钥。已有可免交互登录的私钥时可跳过 `prepare` 与引导脚本，在 `add` 中传入 `--identity <私钥路径>`，必要时传入 `--port <端口>` 与 `--host-fingerprint <SHA256:...>`。Windows 手动配置可参考微软的 [OpenSSH 安装说明](https://learn.microsoft.com/windows-server/administration/openssh/openssh_install_firstuse)、[Windows 公钥配置](https://learn.microsoft.com/windows-server/administration/openssh/openssh_keymanagement)和[服务端配置](https://learn.microsoft.com/windows-server/administration/openssh/openssh-server-configuration)。

## 维护远程连接代码

`scripts/dflink_machine.py` 负责命令行参数、准备引导文件和调用以下模块。三个模块可以各自测试。

| 模块 | 职责 |
| --- | --- |
| [discovery.py](../scripts/herdr_remote/discovery.py) | 从 dflink 读取设备列表，核对节点 ID、在线状态和当前 IP。 |
| [ssh.py](../scripts/herdr_remote/ssh.py) | 管理 SSH 身份、主机指纹、连接诊断和登录。首次登录检查与重连共用连接参数。 |
| [herdr.py](../scripts/herdr_remote/herdr.py) | 校验机器名，按平台处理命令行引号，调用 `hc machine add`。 |

原有的 `_via` 命令名、参数顺序和末尾的 `--` 已写入 Herdr 的连接记录。重连时，Herdr 在 `--` 后追加一个参数。脚本使用隔离模式运行，每次按节点 ID 重新解析地址，将标准输入和标准输出直接交给 SSH。诊断消息只写入标准错误。

从仓库根目录运行以下测试即可验证设备解析、主机验证和重连兼容性。测试使用模拟数据，不需要在线从机或真实密钥。

```powershell
python -B -m unittest discover -s tests -p "test_dflink*.py"
```
