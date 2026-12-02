# Luma

**轻量、原生手感的 Windows 屏幕亮度调节器。** 常驻内存约 20 MB，拖动即调，支持全局热键与命令行。

![dock button](docs/dock.png)

![tray flyout](docs/tray.png)

## 特性

- **没有主窗口**（v1.3.4）：启动后只有右下角按钮 + 任务栏图标 + 亮度面板，本体常驻内存，不再弹出一个大窗口。
- **任务栏托盘常驻**（v1.3.0）：任务栏通知区一个 Luma 图标，左键点开亮度浮窗（数值 + 滑块 + 预设），右键菜单有亮度浮窗开关 / 桌面按钮 / 任务栏图标设置 / 恢复 100% / **完全退出 Luma**。`Ctrl+Alt+B` 可从任何界面直接叫出浮窗，点面板外的任何地方或右上角 `✕` 收起。图标被折叠进 `^` 里也照样可点（v1.3.5）：部分系统不会把折叠区的点击发给程序，Luma 自己用低级鼠标钩子命中并接管这一次点击。
- **浮窗可以关掉**（v1.3.2）：右键菜单里「亮度浮窗：开 / 关」一键切换，设置写进配置，下次启动保持。
- **右下角常驻按钮**（v1.3.3）：任务栏上方一颗橙色小太阳「☀ 100%」，不会被 `^` 折叠区藏起来。左键开合浮窗，右键是同一套菜单（含**完全退出 Luma**），按住可拖到任意位置，位置会记住。v1.3.5 起不再置顶：全屏窗口、其它置顶窗口可以正常盖住它，不再挡在别人上面。窗口被资源管理器重启弄丢也能自动补回图标。
- **全屏色彩矩阵**（v1.2.0 新增，默认软件通道）：走 Magnification API 的 `MagSetFullscreenColorEffect`，在合成器输出前对整屏做 RGB 缩放。任务栏、任务栏预览里的 DWM 缩略图、任何置顶窗口都会被一起压暗——黑色遮罩做不到这点（预览缩略图由 DWM 画在遮罩之上）。
- **五段调光链路，逐级降级**：内置屏走 WMI（`WmiMonitorBrightness`）→ 外接屏走 DDC/CI（VCP `0x10` / `0x6B` / High Level API 三通道）→ 都调不动时用**全屏色彩矩阵** → 再退 Gamma → 最后才是黑色遮罩。
- **只显示真正点亮的那块屏**：按 DisplayConfig 的活动路径判定每块屏对应哪台显示器，合盖 / 单外接时不会再去调那块看不见的内屏（v1.1.1 修复）。
- **强制兼容模式**：显示器读不出能力位（`GetMonitorCapabilities` 返回 `0xC0262582`）也照样尝试盲写，写完回读校验；成功就固化通道，失败自动降级，不再“点了没反应”。
- **被强杀也不会残留**：色彩矩阵是进程级的，进程一退系统自动撤销；Gamma 基准曲线会存到 `%APPDATA%\Luma\gamma_base.json`，下次启动自动修复上次留下的暗曲线（`--fix-gamma` 可手动恢复）。
- **真·硬件调光**：能走硬件时调的是背光，不影响截图与录屏。
- **多显示器**：面板标题显示当前屏幕与通道，点标题可切到下一块屏，各自记忆亮度。
- **全局热键**：`Ctrl+Alt+↑ / ↓` 每档 5%，任何界面都生效；被显卡驱动占用时自动改用 `Ctrl+Alt+PgUp/PgDn`、`Ctrl+Alt+Shift+↑/↓`。
- **键盘操作**：面板里 `← →` 微调，`Home / End` 一键最亮 / 最暗，`Esc` 收起。
- **零运行时依赖**：打包后为单文件 `Luma.exe`，双击即用。
- **命令行**：`luma --list`、`luma --get`、`luma --set 60`、`luma --diag`，方便脚本与排障。

## 安装

从 [Releases](https://github.com/borechr-star/luma/releases) 下载 `Luma.exe` 直接运行，无需安装。要在命令行里用，下载 `Luma-cli.exe`（同一个程序的控制台版）。

从源码运行：

```powershell
git clone https://github.com/borechr-star/luma.git
cd luma
python -m pip install -r requirements.txt
python main.py
```

要求 Windows 10/11 + Python 3.10 以上（源码运行）；打包版无需 Python。

## 使用

| 操作 | 说明 |
| --- | --- |
| 拖动滑块 / 点击滑轨 | 实时调节当前显示器亮度 |
| `25% 50% 75% 100%` | 一键跳到常用档位 |
| **托盘左键** | 弹出亮度浮窗（数值 + 滑块 + 预设），再点一次收起 |
| **托盘右键** | 亮度浮窗：开·关 / 桌面按钮：开·关 / 任务栏图标设置 / 恢复 100% / 完全退出 Luma |
| **右下角 ☀ 按钮** | 左键开合浮窗，右键同一套菜单（含完全退出）；拖动可换位置 |
| 面板标题「显示器 N · 通道」 | 点一下切到下一块屏（多显示器时） |
| `Ctrl+Alt+B` | 从任何界面直接弹出 / 收起亮度浮窗 |
| `Ctrl+Alt+↑ / ↓` | 全局加 / 减 5%（可自定义组合，见下） |
| `↑ ↓ ← →` | 面板有焦点时微调 |
| `Home / End` | 100% / 0% |
| 面板右上角 `✕` / 点面板外 | 收起面板（程序继续在托盘里跑） |

亮度会写入 `%APPDATA%\Luma\config.json`，下次启动沿用。

命令行：

```powershell
python -m luma --list        # 列出所有显示器与通道
python -m luma --get         # 读取当前亮度
python -m luma --set 45      # 设为 45%
python -m luma -s 80 -i 1    # 第二块屏设为 80%
python -m luma --diag        # 打印 DDC/CI 诊断（能力位、VCP 码、失败原因）
python -m luma --no-force    # 关闭强制兼容，只接管握手成功的屏幕
python -m luma --overlay     # 软件通道改用黑色遮罩（默认色彩矩阵）
python -m luma --gamma       # 软件通道改用 Gamma 曲线
python -m luma --fix-gamma   # 恢复被意外留在显卡上的暗 Gamma 曲线
```

打包版请用 **`Luma-cli.exe`**（控制台版，输出可直接查看或重定向），命令与上面一致；`Luma.exe` 是窗口版，带参数启动时会把输出写到父控制台。`--diag` 会逐台物理输出打印：能力位与错误码、`VCP 0x10`、`VCP 0x6B`、High Level API 的读数、最终选用的通道，以及显示器返回的 MCCS 能力串。

## 调光通道说明

| 通道 | 适用 | 原理 | 备注 |
| --- | --- | --- | --- |
| WMI | 笔记本内置屏 | `root\WMI` 的 `WmiMonitorBrightnessMethods.WmiSetBrightness` | 与系统设置里的亮度滑杆同一通道 |
| DDC/CI | 支持 MCCS 的外接显示器 | `dxva2!SetVCPFeature(0x10/0x6B)` 或 `SetMonitorBrightness` | 需要显示器菜单里开启 DDC/CI |
| 全屏色彩矩阵 | 以上都不支持的屏幕 | `Magnification!MagSetFullscreenColorEffect` 5×5 RGB 缩放矩阵 | **默认软件通道**，任务栏预览也一起变暗；全局生效，多屏时自动让位 |
| 黑色遮罩 | 兜底方案 | 置顶 `WS_EX_LAYERED` 黑色窗口 + alpha | 颜色不发灰、点击穿透；但 DWM 预览缩略图会浮在它上面 |
| Gamma | 部分显卡可用 | `gdi32!SetDeviceGammaRamp` | 有的 DP 输出直接忽略 LUT，此时会继续降级 |

## 常见问题

**外接屏调不动？** 先跑 `python -m luma --diag` 看结论：

- `能力位 err=0xC0262582`（`ERROR_GRAPHICS_DDCCI_VCP_NOT_SUPPORTED`）说明 I2C 通、但显示器不认这条 VCP。先检查显示器 OSD 里的 *DDC/CI* 开关（很多品牌出厂默认关闭），再确认没走 HDMI 转接器 / KVM / 采集卡——这些中间设备会直接掐断 DDC。
- 打开开关后仍然是 `0xC0262582`，说明固件确实没实现亮度 VCP：硬件调不了，Luma 会自动改用**全屏色彩矩阵**接住这块屏，功能上照样能拖。

**强制兼容安全吗？** 强制模式只做三件事：跳过能力位检查、按 `0x10 → 0x6B → High Level` 顺序盲写、写完立刻回读比对。写错码最多是无效，不会改坏显示器；不放心可以随时 `--no-force` 关掉。

**任务栏预览窗口还是全亮？** 那是 1.1.x 的黑色遮罩方案：任务栏预览里的实时缩略图由 DWM 直接绘制，永远浮在置顶窗口之上，遮罩盖不住它。1.2.0 起默认改用全屏色彩矩阵，在合成阶段缩放 RGB，预览缩略图、任务栏、置顶播放器都会一起变暗。想回到遮罩用 `--overlay`。

**为什么调完亮度，截图也变暗了？** 说明这块屏走的是软件通道（不是背光），截屏录屏会带上同样的压暗。想验证通道，看窗口左下角：`DDC/CI` 是硬件，`软件调光 · 全屏色彩矩阵` 是软件。

**软件调光退出后屏幕变灰/变暗了？** 1.2.0 之前如果进程被强杀，Gamma 曲线会留在显卡上。现在基准曲线存在 `%APPDATA%\Luma\gamma_base.json`，下次启动自动修复，也可以直接跑 `--fix-gamma`。

**笔记本合盖接外接屏，拖了没反应？** 1.1.1 之前会误把“看不见的内屏”当成目标。现在用 DisplayConfig 的活动路径判断真正点亮的屏；仍有问题就跑 `--list`，只应列出一条正在显示的屏幕。

**托盘图标找不到？** Windows 11 默认把新图标放进任务栏的 `^` 折叠区：点 `^` 找到 Luma，右键「固定到任务栏」或把它拖到常显区域即可。1.3.3 起右下角还有一颗常显的 `☀` 按钮，点它一样能开亮度面板，不受折叠区影响；资源管理器重启后图标也会自动补回来。1.3.5 起折叠区里的图标左键、右键都能正常出面板/菜单。

**热键没反应？** 某些显卡驱动（尤其 Intel）默认占用 `Ctrl+Alt+↑/↓` 做屏幕旋转，Luma 会自动尝试后续组合，并在窗口右下角显示实际生效的按键。

**亮度被系统重置？** Windows 在休眠唤醒、切换电源计划后会重写背光值，重新拖动一次即可；配置里的档位会在下次启动时恢复。

## 构建

```powershell
python -m pip install -r requirements.txt pyinstaller
.\build.ps1 -Clean          # 生成 dist\Luma.exe
```

图标可用 `python tools\make_icon.py` 重新生成；`tools\capture_window.py` 用于抓取窗口截图。

打 tag 后 GitHub Actions 会自动构建并挂到 Release：

```powershell
git tag v1.0.0
git push origin v1.0.0
```

## 项目结构

```
luma/
├── luma/
│   ├── backends/       # ddc.py / wmi.py / overlay.py / gamma.py
│   ├── ui/             # app.py / widgets.py / theme.py
│   ├── displays.py     # 显示器发现与通道选择（含强制兼容与降级）
│   ├── hotkeys.py      # 全局热键
│   ├── config.py       # %APPDATA%\Luma\config.json
│   └── cli.py          # 命令行入口（--list / --get / --set / --diag）
├── main.py             # 启动入口
├── Luma.spec           # PyInstaller 配置
└── build.ps1
```

## English

Luma is a tiny Windows brightness controller with a native-feeling dark UI. It talks to the internal panel through WMI, to external monitors through DDC/CI (VCP 0x10 / 0x6B / High Level API), and falls back to a click-through black overlay and finally a gamma ramp when a panel refuses DDC. A force mode blind-writes and verifies even when a monitor reports no capabilities. Single-file `Luma.exe`, global hotkeys, multi-monitor support, a small CLI with `--diag`. MIT licensed.

## License

[MIT](LICENSE)
