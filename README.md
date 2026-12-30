# Customize Herdr

为 Herdr 提供同一套紫、蓝、青渐变的深浅双主题、可左右停靠的侧栏和多仓库 Git 面板。深色版沿用 Dark 2026 + One Dark Pro 配色，浅色版采用冷白底和深色文本。切换 Space 时，面板跟随当前终端所在目录。日常的查看、暂存、提交和同步在侧栏完成，查看代码差异和处理冲突时打开 VS Code。

<img src="docs/source-control.png" alt="Herdr 中的双仓库、暂存区和合并图表" width="310">

## 安装

在 Windows 上先安装并启动一次 Herdr 桌面版，保持窗口打开。需要 Git 和 Python 3.10 以上。可选安装 VS Code 并将 `code` 添加到 PATH，用于打开文件和对比。字体推荐 BitstromWera Nerd Font。

```powershell
git clone https://github.com/mmmmmcree/customize_herdr.git
cd customize_herdr
python scripts/install.py
```

安装脚本会自动检测壁纸模糊和明暗预合成所需的 Pillow。已有可用版本时直接复用，否则通过 pip 下载与当前 Python 匹配的二进制包，安装到 Herdr 的 `mods/vc-source/.pillow/`。无需单独执行 pip 命令，也不会修改全局 Python 环境。

默认左侧，侧栏底部的图层按钮打开背景设置，旁边的停靠按钮切换左右。首次安装就想停靠在右侧可运行 `python scripts/install.py --side right`。已安装后可从「源代码管理 → …」切换侧栏位置，或者打开 Herdr 命令面板搜索 `dock`。非 Git 目录也可以通过命令面板切换。左右布局各自保留 Herdr 的尺寸状态。

安装器读取本机 Herdr 自带的布局和模组，生成独立的 `vc-left` / `vc-right` 布局、`vc-dark` 与 `vc-light` 主题和 `vc-*` 模组。默认目录为 `~/.config/herdr-app`，支持 `HERDR_APP_HOME` 和 `--home PATH`。加 `--no-switch` 可跳过布局切换，之后从 Herdr 布局选择器启用。已在 Windows 的 Herdr 0.1.21 上进行开发，升级 Herdr 后可重新安装以适配新版内置模组。

## 明暗切换与终端输入框

点击窗口右上角的太阳或月亮，或者在命令面板搜索 `toggle theme`。左右布局共用明暗选择，切换时保留当前壁纸。首次安装默认深色。侧栏从上到下依次为 Spaces、Agents、源代码管理，底部保留设置工具栏。

在 Windows 上，Codex CLI 0.177.4 启动时会读取终端颜色。普通会话的输入行和历史消息可能继续沿用之前的底色。根据需要选择一种打开方式。

- **保留完整配色**。先切好主题再启动 Codex。已有对话可在项目目录中运行 `codex resume` 选择恢复。
- **让输入框实时跟随明暗**。点 Codex 面板标题行右侧的「恢复 · 跟随明暗」，在新标签页中选择原会话。也可以在 Herdr 命令面板搜索「新建 Codex 会话」或「恢复 Codex 会话」。等待原会话完成任务后再恢复，未发送的草稿需单独保留。

「跟随明暗」仅用于本机 Windows，需要 PowerShell 及 PATH 中的 Codex CLI。它在子进程中设置 `FORCE_COLOR=1`，输入行使用终端背景，Codex 和继承该变量的工具可能只显示 16 色。不会修改系统环境变量、默认启动命令或关闭原标签页。

## 智能 Ctrl+C（Windows / Linux）

在 Windows 和 Linux 上，默认不改动 `keys.json`。如果需要像桌面应用一样用 `Ctrl+C` 复制选区，可在安装或更新时显式启用：

```powershell
python scripts/install.py --ctrl-c smart   # 推荐：有选区时复制并清除选区，无选区时发送 Ctrl+C 中断
python scripts/install.py --ctrl-c copy    # 仅复制：Ctrl+C 仅复制（无选区时也不中断会话），Ctrl+Shift+C 发送 Ctrl+C 中断
python scripts/install.py --ctrl-c off     # 还原 keys.json 中的相关快捷键
python scripts/install.py --codex-copy off # 可选：仅关闭 Herdr 的 programs.json Codex 启动参数注入
```

- 升级安装时未传 `--ctrl-c` 会保留当前模式；卸载时自动恢复原文件（若之后还手动改过其他快捷键，则只精准还原由本工具管理的绑定）。
- 启用 `--ctrl-c smart/copy` 时（也可通过 `--codex-copy on|off` 单独开关），安装器会仅在 Herdr 的 `programs.json` 中为新启动的 Codex 注入 `tui.copy_on_select=always` 与 `tui.copy_on_select_clear_selection=true`（明暗自适应启动器同样携带，不修改 `~/.codex/config.toml`）；在 Codex 仍保留全屏 TUI 与鼠标能力的前提下，直接鼠标拖选松手即复制，对于手敲或既有 Codex 会话，`copy-only` 也会在检测到 Codex 选区提示栏时透传 `Ctrl+C` 复制（任何时候仍可通过 `Shift` + 拖拽拉出 Herdr 原生选区）。
- macOS 本身已区分 `Cmd+C` 与 `Ctrl+C`，安装器会自动跳过 `--ctrl-c`，但显式 `--codex-copy on` 仍可使用。
- 该功能通过 `vc-tabs` 响应，切回 Herdr 自带的 `main` 布局时不生效。

## 多工作区同屏分屏

支持将 2 个或任意多个工作区（含远程机器 Space）同屏分屏，类似 VS Code 的拖拽分屏：

- **拖拽分屏**：从左侧/右侧边栏按住任意 Space 或 Agent（含子 Agent 助手及折叠窄栏图标）拖出到工作区区域，或从顶部标签栏向下拖出 Tab 到工作区左/右/上/下边缘即可横/纵向分屏（显示霓虹预览框），拖到中心可替换分屏或与主工作区交换（Agent 拖到主工作区中心为聚焦）。在侧栏内上下拖动仍用于 Space 排序。
- **工作区去重（防镜像）**：属于某个工作区的主 Agent 在分屏时按**整个工作区**处理，打开到该 Agent 所在标签/终端；同一工作区不会在屏幕上重复镜像。已在分屏中的 Space 显示青色圆点，点击会直接聚焦对应分屏，拖拽到其他位置会移动或交换；若通过快捷键将主工作区切换到已分屏的工作区，原分屏会自动与旧主工作区交换（或关闭）。仅后台子 Agent 助手或顶部非当前活动 Tab 按独立终端方式分屏（同样按终端去重）。
- **嵌套与重排**：支持在任意分屏上继续切分，实现 2、3、N 个工作区或 Agent 同屏。按住分屏标题栏拖拽可移动到其他边缘或与其他分屏交换位置。
- **快捷入口**：右键未分屏的 Space 或 Agent 可选择「向右分屏 / 向下分屏」，已分屏时显示「聚焦分屏 / 与主工作区交换 / 关闭分屏」；命令面板搜索 `split workspace`（选择框自动过滤已在屏幕上显示的工作区，含「关闭所有工作区分屏」）。
- **分屏标题栏**：每个额外分屏保留独立标题栏，显示 Space 或子 Agent 名称、实时 Agent 状态（工作/待处理/完成）、该工作区的 Tab 列表（多窗格 Tab 再次点击可轮换窗格）、`+` 新建后台标签、与主工作区交换、继续分屏或关闭分屏（仅移除分屏视图，不关闭终端）。
- **兼容性**：额外分屏使用 Herdr 的 `{ "terminal": "..." }` 组合块，主工作区 `"main"` 保持完整。壁纸与深浅主题会同步应用到所有分屏，安装器升级与卸载时也会自动忽略动态分屏结构，不误判为手改布局。

## 连接 IP 会变化的远程电脑

已有 [dflink](https://github.com/mmmmmcree/dflink) 配对时，可按 [Herdr 远程连接与首次 SSH 设置](docs/dflink.md) 添加 Windows、Linux 或 macOS 远程机器。Herdr 每次重连都按配对设备 ID 查询最新地址，SSH 单独验证主机密钥。此功能独立启用，安装主题不会开通远程登录。

## 多仓库工作区

把 [示例清单](examples/project.version-control-workspace) 保存到项目根目录，例如 `Studio.version-control-workspace`。名称仅用于显示，路径相对于清单文件。每个目录对应一个本地 Git 仓库。

```json
{
  "folders": [
    { "name": "App", "path": "app" },
    { "name": "Engine", "path": "lib/engine" },
    { "name": "Tools", "path": "tools" }
  ]
}
```

从 Herdr 打开项目目录，或在终端进入其子目录。面板从当前目录向上查找最近的清单，同层优先选 `.version-control-workspace` 或 `*.version-control-workspace`，再选 `*.code-workspace`。同类文件优先选与所在目录同名的文件，其余按名称排序。兼容注释和尾逗号，只读取 `folders`，不执行 VS Code 任务。

- 同一个仓库的多个子目录只列一次。无清单时自动使用当前 Git 仓库，普通目录收起源代码管理。
- 点击仓库切换更改、提交草稿和图表。后台仓库只读取分支和更改数量。执行 Git 命令时只作用于所选仓库。
- 适用于本机文件夹和本地 worktree。远程 Space 暂不运行 Git 助手。若终端未向 Herdr 报告目录变化，可直接用目标目录创建 Space。

## 源代码管理

| 操作 | 用法 |
| --- | --- |
| 暂存与取消暂存 | 悬停文件或分组，点击 `+` 或 `−`。部分暂存的文件会同时出现在两组中。 |
| 查看改动 | 点击文件，用 VS Code 比较工作树与索引，或索引与 HEAD。冲突文件在 VS Code 打开。 |
| 放弃更改 | 只对已跟踪文件的未暂存修改提供该操作，确认后从索引恢复。 |
| 提交 | 输入消息后点「提交」或按 Ctrl+Enter。只提交暂存区，未解决冲突时禁用。 |
| 同步与分支 | 点击分支切换已有本地分支。更多菜单提供提取、拉取、推送和同步。拉取只允许快进，同步先拉取再推送，使用已有上游。 |
| 图表 | 查看提交、合并轨道、分支及标签。单击选择提交，可复制完整提交 ID。首批 60 条，按需加载，最多 500 条。 |
| 文件统计 | 悬停更改组、目录或文件查看增删行及比例条。树形和列表模式可切换。 |

后台只读取本地状态，网络 Git 操作由用户主动触发。对较大的仓库会降低刷新频率。切换分支、推送和丢弃修改等操作都有确认步骤。Herdr 自带的 Changes 面板仍由 Herdr 管理。

## 背景图片

在 Herdr 命令面板搜索 `wallpaper`，选择「选择背景图库」或「背景图片设置」。可在图库中随机切换图片、调整图片不透明度、模糊或关闭背景。每次启动时随机选择一张可用图片，尽量避免与上一次重复。支持 JPG、PNG、BMP、WebP。背景显示在终端区域，侧栏保持纯色以便阅读。使用 Pillow 时，同一张图会生成深浅两个本地缓存，切换主题无需重新抽图。

初次启用时尝试读取本机 VS Code 的 `backgroundCover.randomImageFolder`、`backgroundCover.opacity` 和 `backgroundCover.blur`。没有现成配置时可直接选择文件夹。图片和选择记录仅保留在本机。

离线安装可以加 `--offline` 跳过下载。如果没有可用的 Pillow 且无法下载，主题和随机壁纸仍可使用，透明度由 Herdr 处理，暂时没有模糊和预合成。恢复联网后重新运行 `python scripts/install.py` 即可重试。

## 更新与恢复

```powershell
git pull --ff-only
python scripts/install.py
```

运行 `python scripts/uninstall.py` 还原原先的同名文件及布局，同时移除本安装器安装的 Pillow 副本。切回 Herdr 自带布局可直接运行 `herdr-app do layout.switch --name main`。安装器在 Herdr 配置目录的 `.customize-herdr` 中记录安装清单、原文件备份和本机壁纸偏好。遇到手动修改过的已安装模组会停止覆盖，手改布局会先归档。建议在本仓库中维护定制并重新安装。

## 验证与素材

```powershell
python -B -m unittest discover -s tests
node --test tests/*.mjs
herdr-app check mods/vc-source
herdr-app status
```

测试使用临时 Git 仓库和临时 Herdr 目录。渲染测试在检测到 Herdr CLI 时运行。JavaScript 测试使用 Node.js 22 或更高版本，运行模组本身不需要 Node.js。

[文件图标](mods/vc-source/icons) 选自 [Material Icon Theme](https://github.com/material-extensions/vscode-material-icon-theme)，保留其 [MIT 许可](mods/vc-source/icons/LICENSE.txt)。安装时从本机 Herdr 派生的布局和模组沿用 Herdr 自身的许可。外观生成器包含用于匹配、调整 Herdr 0.1.21 自带 JavaScript 的代码片段，改动涉及侧栏、标签页、面板标题与主题，详见 [Herdr 的 Apache 2.0 许可](notices/Herdr-Apache-2.0.txt)。
