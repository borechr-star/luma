# Luma

**Windows 屏幕亮度控制器** — 常驻托盘、单文件、免安装。

[![Release](https://img.shields.io/github/v/release/borechr-star/luma)](https://github.com/borechr-star/luma/releases)
[![Downloads](https://img.shields.io/github/downloads/borechr-star/luma/total)](https://github.com/borechr-star/luma/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6)](#系统要求)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Luma 用两个轻量入口取代传统设置窗口：任务栏托盘图标与屏幕右下角的悬浮按钮。拖动滑块即可调节当前显示器亮度；调光通道在 WMI、DDC/CI、全屏色彩矩阵、Gamma 与遮罩之间自动选择并逐级降级，因此在笔记本内置屏、支持 MCCS 的外接屏以及完全不支持 DDC 的显示器上都能工作。

![亮度面板与悬浮按钮](docs/panel.png)

![悬浮按钮右键菜单](docs/menu.png)

## 功能

### 交互

- **无主窗口**：启动后不弹出任何窗口，只在任务栏上方显示悬浮按钮，并在通知区注册托盘图标。
- **亮度面板**：数值、滑块与 `25% / 50% / 75% / 100%` 预设。点面板外任意位置或右上角 `✕` 收起，`Esc` 亦可。
- **托盘图标**：左键开合亮度面板，右键打开功能菜单。图标被 Windows 11 折叠进 `^` 溢出区后仍可正常点击——系统不保证向程序转发折叠区点击，Luma 通过图标矩形命中与低级鼠标钩子自行接管。
- **悬浮按钮**：显示「☀ 当前亮度」，左键开合面板，右键同一套菜单；按住可拖动到任意位置，位置写入配置。按钮不置顶，全屏窗口与其他置顶窗口可正常覆盖它。
- **多显示器**：面板标题显示「显示器 N · 通道」，点击循环切换屏幕，各屏亮度分别记忆。
- **全局热键**：`Ctrl+Alt+B` 随时唤出面板；`Ctrl+Alt+↑ / ↓` 以 5% 为步长调节。
- **键盘操作**：面板获得焦点时，`← →` 微调、`Home / End` 最亮 / 最暗。

### 调光引擎

- **五级通道，逐级降级**：WMI → DDC/CI（VCP `0x10` / `0x6B` / High Level API）→ 全屏色彩矩阵 → Gamma → 黑色遮罩。优先使用硬件背光，不可用时才启用软件通道。
- **全屏色彩矩阵**：基于 Magnification API 的 `MagSetFullscreenColorEffect`，在桌面合成阶段对整屏做 RGB 缩放。任务栏、任务栏预览缩略图与置顶窗口会一并变暗，这是置顶遮罩窗口无法覆盖的区域。
- **强制兼容模式**：显示器不报告 MCCS 能力（如 `GetMonitorCapabilities` 返回 `0xC0262582`）时，仍按 `0x10 → 0x6B → High Level` 顺序盲写并回读校验；写入成功即固化通道，失败自动降级。
- **只操作点亮的屏幕**：通过 `QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS)` 的活动路径解析显示器 UID，笔记本合盖外接时不会误调不可见的内屏。

### 稳定性

- **无残留**：色彩矩阵为进程级效果，进程退出后由系统自动撤销；Gamma 基准曲线持久化于 `%APPDATA%\Luma\gamma_base.json`，异常退出留下的暗曲线会在下次启动时修复，也可用 `--fix-gamma` 手动恢复。
- **托盘自愈**：监听 `TaskbarCreated` 并配合守护线程，资源管理器重启后 3 秒内补回图标。
- **单实例**：重复启动只提示已运行，不会出现两个进程争抢同一块屏幕。
- **零运行时依赖**：发布包为单文件 `Luma.exe`，目标机器无需安装 Python 或运行库。

### 命令行

`Luma-cli.exe`（或源码下的 `python -m luma`）提供脚本与排障接口：

| 命令 | 说明 |
| --- | --- |
| `--list` | 列出活动显示器与可用通道 |
| `--get` | 读取当前亮度 |
| `--set 45` | 设为 45% |
| `-s 80 -i 1` | 将第二块屏设为 80% |
| `--diag` | 打印 DDC/CI 诊断：能力位、VCP 码、各通道读数与最终选择 |
| `--no-force` | 关闭强制兼容模式 |
| `--overlay` | 软件通道改用黑色遮罩 |
| `--gamma` | 软件通道改用 Gamma 曲线 |
| `--fix-gamma` | 恢复被意外保留在显卡上的暗 Gamma 曲线 |

## 系统要求

- Windows 10 / 11（x64）
- 运行发布版无需额外组件；从源码运行需 Python 3.10 及以上

## 安装

从 [Releases](https://github.com/borechr-star/luma/releases) 下载对应文件：

- `Luma.exe` — 窗口版，双击即用
- `Luma-cli.exe` — 控制台版，供命令行与脚本使用

从源码运行：

```powershell
git clone https://github.com/borechr-star/luma.git
cd luma
python -m pip install -r requirements.txt
python main.py
```

## 使用

| 操作 | 行为 |
| --- | --- |
| 拖动滑块 / 点击滑轨 | 实时调节当前显示器亮度 |
| `25% 50% 75% 100%` | 跳转到预设档位 |
| 托盘图标左键 | 开合亮度面板 |
| 托盘图标右键 | 亮度浮窗开关 / 桌面按钮开关 / 任务栏图标设置 / 恢复 100% / 完全退出 Luma |
| 悬浮按钮左键 | 开合亮度面板 |
| 悬浮按钮右键 | 与托盘右键相同的菜单 |
| 悬浮按钮拖动 | 移动位置并记忆 |
| 面板标题「显示器 N · 通道」 | 切换到下一块屏幕 |
| `Ctrl+Alt+B` | 唤出 / 收起亮度面板 |
| `Ctrl+Alt+↑ / ↓` | 全局加 / 减 5% |
| `↑ ↓ ← →` | 面板聚焦时微调 |
| `Home / End` | 100% / 0% |

亮度与界面状态写入 `%APPDATA%\Luma\config.json`，重启后沿用。热键被显卡驱动占用时，Luma 会依次尝试 `Ctrl+Alt+PgUp / PgDn` 与 `Ctrl+Alt+Shift+↑ / ↓`，并在面板中标注实际生效的组合。

## 工作原理

### 通道优先级

| 顺序 | 通道 | 适用场景 | 实现 | 说明 |
| --- | --- | --- | --- | --- |
| 1 | WMI | 笔记本内置屏 | `WmiMonitorBrightnessMethods.WmiSetBrightness` | 与系统亮度滑杆同一通道 |
| 2 | DDC/CI | 支持 MCCS 的外接显示器 | `dxva2!SetVCPFeature`（`0x10` / `0x6B`）或 High Level API | 需在显示器 OSD 中开启 DDC/CI |
| 3 | 全屏色彩矩阵 | 以上均不可用 | `Magnification!MagSetFullscreenColorEffect` 5×5 RGB 矩阵 | 默认软件通道；全局生效，多屏时让位于逐屏通道 |
| 4 | Gamma | 部分显卡 | `gdi32!SetDeviceGammaRamp` | 部分 DP 输出会忽略 LUT，此时继续降级 |
| 5 | 黑色遮罩 | 最终兜底 | `WS_EX_LAYERED` 置顶窗口 + alpha | 点击穿透；DWM 预览缩略图会浮于其上 |

### 强制兼容与校验

当显示器拒绝报告能力位时，强制模式只做三件事：跳过能力位检查、按固定顺序盲写、写入后立即回读比对。写错 VCP 码最多产生无效写入，不会损坏显示器；可通过 `--no-force` 关闭。

## 配置

配置文件位于 `%APPDATA%\Luma\config.json`：

| 键 | 含义 |
| --- | --- |
| `levels` / `last_index` | 各显示器亮度档位与当前屏幕 |
| `hotkeys` | 热键组合 |
| `start_minimized` / `close_to_tray` | 启动与关闭行为 |
| `flyout_enabled` | 是否使用亮度浮窗（关闭后左键直接打开面板） |
| `dock_enabled` / `dock_pos` | 悬浮按钮开关与位置 |
| `tray_hint_shown` | 首次运行提示是否已展示 |

## 故障排查

**外接屏调节无效。** 先运行 `--diag` 查看结论。若能力位为 `0xC0262582`（`ERROR_GRAPHICS_DDCCI_VCP_NOT_SUPPORTED`），说明 I2C 通信正常但显示器未声明该 VCP：检查 OSD 中的 DDC/CI 开关（部分品牌出厂关闭），并确认链路中未经过 HDMI 转接器、KVM 或采集卡。开启后仍报同一错误，说明固件未实现亮度 VCP，Luma 会自动改用全屏色彩矩阵接管该屏。

**任务栏预览仍然偏亮。** 该现象属于 1.1.x 的黑色遮罩方案：预览缩略图由 DWM 直接绘制，始终位于置顶窗口之上。1.2.0 起默认使用全屏色彩矩阵，在合成阶段压暗，预览缩略图、任务栏与置顶播放器会同步变化；如需回到遮罩方案使用 `--overlay`。

**调节后截图与录屏也变暗。** 说明当前屏幕走的是软件通道而非背光调节。通道可在面板标题右侧查看：`DDC/CI` 为硬件调光，`软件调光 · 全屏色彩矩阵` 为软件调光。

**退出后屏幕持续偏暗。** 1.2.0 之前强杀进程可能将 Gamma 曲线留在显卡上。当前版本会在下次启动时依据 `gamma_base.json` 自动修复，也可运行 `--fix-gamma`。

**合盖外接时调节无响应。** 1.1.1 之前会误将未点亮的内屏作为目标。当前版本仅枚举活动显示路径；可用 `--list` 确认只列出正在显示的屏幕。

**找不到托盘图标。** Windows 11 默认将新图标放入 `^` 溢出区：点开 `^`，将 Luma 拖到常显区域或右键固定。悬浮按钮不受折叠区影响，功能与托盘图标一致；资源管理器重启后图标会自动恢复。

**热键无效。** 部分显卡驱动（尤其 Intel）会占用 `Ctrl+Alt+↑ / ↓` 执行屏幕旋转。Luma 会自动尝试备选组合，并在面板中显示实际生效的按键。

**休眠唤醒后亮度被重置。** Windows 在唤醒与切换电源计划时会重写背光值，重新调节一次即可；配置中的档位会在下次启动时恢复。

## 构建

```powershell
python -m pip install -r requirements.txt pyinstaller
.\build.ps1 -Clean
```

产物为 `dist\Luma.exe` 与 `dist\Luma-cli.exe`。图标可用 `python tools\make_icon.py` 重新生成。

推送 `v*` 标签后，GitHub Actions 会自动构建并将两个可执行文件附加到对应 Release：

```powershell
git tag v1.3.5
git push origin v1.3.5
```

## 项目结构

```
luma/
├── luma/
│   ├── backends/       # ddc.py / wmi.py / matrix.py / gamma.py / overlay.py
│   ├── ui/             # app.py / dock.py / tray.py / popup.py / widgets.py / theme.py
│   ├── displays.py     # 显示器发现与通道选择（强制兼容、降级）
│   ├── hotkeys.py      # 全局热键
│   ├── config.py       # %APPDATA%\Luma\config.json
│   └── cli.py          # 命令行入口
├── main.py             # 启动入口
├── Luma.spec           # PyInstaller 配置
└── build.ps1
```

## 更新日志

各版本的变更记录见 [CHANGELOG.md](CHANGELOG.md)，发布说明见 [Releases](https://github.com/borechr-star/luma/releases)。

## English

Luma is a lightweight brightness controller for Windows 10/11. It drives the internal panel through WMI and external monitors through DDC/CI (VCP `0x10` / `0x6B` / High Level API), then degrades to a fullscreen colour matrix, a gamma ramp, or a click-through overlay when a display refuses those channels. It ships as a single `Luma.exe` with tray integration, a draggable on-screen button, global hotkeys, multi-monitor support, and a diagnostic CLI.

## 许可证

[MIT](LICENSE)
