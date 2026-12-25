# Herdr 通过 dflink 查找远程电脑

PC0 是键鼠主机，PC1 是从机。两台 Windows 电脑都要能运行 Herdr，且已在同一个 dflink 配对中。示例中的 `studio-pc` 用 PC1 的 dflink 名称或节点 ID 替换。只需在 PC0 保留这个仓库和 Python。普通主题安装不执行以下步骤。

## 1. 在 PC0 准备两个文件

在仓库目录打开 PowerShell，确认 PC1 显示为 `connected`。

```powershell
python scripts/dflink_machine.py status
python scripts/dflink_machine.py prepare studio-pc
```

准备命令在 PC0 的 `~/.ssh/` 下创建或复用一把专用 Ed25519 密钥，并显示公钥指纹、输出目录和 PC1 命令。只把输出目录中的 `setup-pc1.ps1` 与 `pc0.pub` 复制到 PC1 的同一个文件夹，可用 dflink 传文件。**私钥留在 PC0。**

建议给密钥设置口令。Windows 后台重连需要免交互认证，设置了口令时，请先在 PC0 管理员 PowerShell 启用 SSH Agent，再回普通终端运行准备命令末尾显示的 `ssh-add.exe` 命令。已有可用 Agent 可跳过启用步骤。

```powershell
Set-Service -Name ssh-agent -StartupType Automatic
Start-Service -Name ssh-agent
```

## 2. 在 PC1 初始化 OpenSSH

仅在允许开启远程登录的电脑上执行。已有 SSH 服务或配置请看下文「已有 SSH」。PC1 先用平时的账户启动 Herdr 并保持打开。用**同一账户**的管理员 PowerShell 进入那两个文件所在目录，执行 PC0 打印的命令。脚本会用 `-MasterNode` 核对当前 dflink 主机身份，并在 PC1 读取已建立连接的来源地址。VPN 或 NAT 环境下，PC0 本机显示的网卡地址可能与此不同。

如果 PC1 无法调用 dflink 命令，可运行 `.\setup-pc1.ps1 -Check`。在确认 `DflinkSources` 中唯一的地址确实属于 PC0 后，使用 `.\setup-pc1.ps1 -MasterIP 192.0.2.10`，示例地址请替换成 PC1 看到的实际来源地址。

核对两边显示的 PC0 公钥指纹一致后，输入 `YES`。脚本会安装 Windows OpenSSH Server，限定内置 SSH 防火墙规则仅允许 PC0 地址访问 TCP 22，启用当前 Windows 账户的专用公钥登录，关闭密码登录及转发，校验配置并设置服务自动启动。已有配置或正在运行的服务会让脚本停止。若 Windows 要求重启，按提示重启后再继续。

保留最后显示的 **PC1 账户名和 SSH 主机指纹**。PC1 不需要 Python。若使用单独的管理员账户提权、Microsoft Entra 账户或受组织管控的 SSH 配置，请由本机管理员配置支持的登录方式。

## 3. 回 PC0 注册一次

用上一步显示的 PC1 账户替换 `devuser`。首次连接时，核对 SSH 提示的 PC1 指纹与 PC1 屏幕上的主机指纹相同再确认。检查失败则不会添加机器。

```powershell
python scripts/dflink_machine.py add studio-pc --user 'devuser' --name slave
hc.exe machine ls
```

成功后，从 Herdr 的机器列表选择 `slave` 并打开 PC1 的目录。也可以显式创建一个远程 Space。

```powershell
herdr-app do space.new --machine slave --name "PC1"
```

## 连接未成功时

1. 在 PC0 运行 `python scripts/dflink_machine.py doctor studio-pc`。这个检查只读取目标端口的协议问候信息，不使用密码或密钥。看到 `HTTP 502` 表示在 SSH 身份认证之前收到了 HTTP 网关错误，此时还无法判断用户名或密钥是否有效。
2. 在 PC1 管理员 PowerShell 中运行 `.\setup-pc1.ps1 -Check`。确认服务状态为 `Running`、`Port22Pids` 包含 `SshdPid`、`RuleEnabled` 为真，并核对 `RuleSources` 与 PC0 实际来源地址。若显示 `Not installed`，需要先完成第 2 步。安装功能报错时保留首条错误码，检查 Windows 可选功能或联系管理员。
3. 如果 SSH 已监听且地址正确，仍收到网关错误，请向网络管理员确认这两台电脑间是否允许 SSH。出现主机指纹确认后，再核对 `--user` 是否与初始化脚本输出的账户一致。

## 换 IP、断线和移除

- [Herdr 的机器连接](https://github.com/herdrdev/herdr-core/blob/v0.1.23/docs/machines.md)使用 `hc machine add --via`。每次连接时，脚本都用 `dflink status --json` 查找首次绑定的节点 ID，只使用已连接设备的地址。重连仍由 Herdr 管理。地址变化会中断原有 SSH 连接，恢复需要等待 dflink 重新发现设备及 Herdr 重试。
- [OpenSSH HostKeyAlias](https://man.openbsd.org/ssh_config#HostKeyAlias) 将主机密钥绑定到稳定的设备标识。不能用同名设备代替掉线节点。主机指纹改变时先查明原因，切勿跳过校验。dflink 的键鼠连接本身不能代替 SSH，也不负责转发 SSH 数据。
- PC1 换 IP 无需改配置。**PC0 换 IP** 时需在 PC1 管理员 PowerShell 中用 `Set-NetFirewallRule -Name OpenSSH-Server-In-TCP -RemoteAddress 新的PC0地址` 更新来源限制。跨网段、VPN 或组织防火墙仍可能限制 SSH。
- 可以用 `hc.exe machine login slave` 触发重连。若出现 `needs_login`，检查密钥是否已加载。若 PC1 登录时找不到核心，确认所用账户在桌面启动过 Herdr。远程 Space 暂不运行本仓库的本地 Git 助手。
- 注册记录包含本机脚本和程序的绝对路径。移动仓库、Python 路径变化或重新配对后，先用 `hc.exe machine rm slave` 移除旧记录，再重新注册。移除记录不会终止远程程序，也不会关闭 SSH。
- 若 PC1 仅为此功能开启 SSH，需要停用时，可在 PC1 管理员 PowerShell 执行 `Stop-Service -Name sshd` 和 `Set-Service -Name sshd -StartupType Disabled`。该操作会断开其他 SSH 客户端，请先确认没有其他用途。

## 已有 SSH

已有服务器时保留原配置，确认允许密钥登录并支持 Ed25519 主机密钥。已有能免交互登录的密钥时跳过准备和初始化，用 `add` 的 `--identity` 指定本机私钥路径，必要时用 `--port` 指定 SSH 端口。需要手动配置公钥时，参考微软的 [OpenSSH 安装说明](https://learn.microsoft.com/windows-server/administration/openssh/openssh_install_firstuse)、[Windows 公钥配置](https://learn.microsoft.com/windows-server/administration/openssh/openssh_keymanagement)和[服务端配置](https://learn.microsoft.com/windows-server/administration/openssh/openssh-server-configuration)。
