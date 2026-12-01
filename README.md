# Luma

**轻量、原生手感的 Windows 屏幕亮度调节器。** 不弹广告、常驻内存约 20 MB，拖动即调，支持全局热键与命令行。

![screenshot](docs/screenshot.png)

## 特性

- **五段调光链路，逐级降级**：内置屏走 WMI（`WmiMonitorBrightness`）→ 外接屏走 DDC/CI（VCP `0x10` / `0x6B` / High Level API 三通道）→ 都调不动时用**黑色遮罩**软件调光 → 最后才退回 Gamma。
- **只显示真正点亮的那块屏**：按 DisplayConfig 的活动路径判定每块屏对应哪台显示器，合盖 / 单外接时不会再去调那块看不见的内屏（v1.1.1 修复）。
- **强制兼容模式**：显示器读不出能力位（`GetMonitorCapabilities` 返回 `0xC0262582`）也照样尝试盲写，写完回读校验；成功就固化通道，失败自动切软件遮罩，不再“点了没反应”。
- **软件遮罩兜底**：每屏一块点击穿透的置顶黑色半透明层，颜色不发灰、截屏录屏可见，最接近真实降背光。
- **真·硬件调光**：能走硬件时调的是背光，不影响截图与录屏。
- **多显示器**：窗口顶部按屏切换，各自记忆亮度。
- **全局热键**：`Ctrl+Alt+↑ / ↓` 每档 5%，窗口不在前台也生效；被显卡驱动占用时自动改用 `Ctrl+Alt+PgUp/PgDn`、`Ctrl+Alt+Shift+↑/↓`。
- **键盘操作**：`↑ ↓ ← →` 微调，`Home / End` 一键最亮 / 最暗，`Esc` 收起窗口。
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
| `Ctrl+Alt+↑ / ↓` | 全局加 / 减 5%（可自定义组合，见下） |
| `↑ ↓ ← →` | 窗口聚焦时微调 |
| `Home / End` | 100% / 0% |
| 关闭窗口 | 退出并恢复 Gamma 状态 |

亮度会写入 `%APPDATA%\Luma\config.json`，下次启动沿用。

命令行：

```powershell
python -m luma --list        # 列出所有显示器与通道
python -m luma --get         # 读取当前亮度
python -m luma --set 45      # 设为 45%
python -m luma -s 80 -i 1    # 第二块屏设为 80%
python -m luma --diag        # 打印 DDC/CI 诊断（能力位、VCP 码、失败原因）
python -m luma --no-force    # 关闭强制兼容，只接管握手成功的屏幕
```

打包版请用 **`Luma-cli.exe`**（控制台版，输出可直接查看或重定向），命令与上面一致；`Luma.exe` 是窗口版，带参数启动时会把输出写到父控制台。`--diag` 会逐台物理输出打印：能力位与错误码、`VCP 0x10`、`VCP 0x6B`、High Level API 的读数、最终选用的通道，以及显示器返回的 MCCS 能力串。

## 调光通道说明

| 通道 | 适用 | 原理 | 备注 |
| --- | --- | --- | --- |
| WMI | 笔记本内置屏 | `root\WMI` 的 `WmiMonitorBrightnessMethods.WmiSetBrightness` | 与系统设置里的亮度滑杆同一通道 |
| DDC/CI | 支持 MCCS 的外接显示器 | `dxva2!SetVCPFeature(0x10/0x6B)` 或 `SetMonitorBrightness` | 需要显示器菜单里开启 DDC/CI |
| 软件遮罩 | 以上都不支持的屏幕 | 置顶 `WS_EX_LAYERED` 黑色窗口 + alpha | 颜色不发灰，点击穿透，退出即消失 |
| Gamma | 最后的兜底 | `gdi32!SetDeviceGammaRamp` | 画面会略失对比度，退出即恢复 |

## 常见问题

**外接屏调不动？** 先跑 `python -m luma --diag` 看结论：

- `能力位 err=0xC0262582`（`ERROR_GRAPHICS_DDCCI_VCP_NOT_SUPPORTED`）说明 I2C 通、但显示器不认这条 VCP。先检查显示器 OSD 里的 *DDC/CI* 开关（很多品牌出厂默认关闭），再确认没走 HDMI 转接器 / KVM / 采集卡——这些中间设备会直接掐断 DDC。
- 打开开关后仍然是 `0xC0262582`，说明固件确实没实现亮度 VCP：硬件调不了，Luma 会自动改用**软件遮罩**接住这块屏，功能上照样能拖。

**强制兼容安全吗？** 强制模式只做三件事：跳过能力位检查、按 `0x10 → 0x6B → High Level` 顺序盲写、写完立刻回读比对。写错码最多是无效，不会改坏显示器；不放心可以随时 `--no-force` 关掉。

**为什么调完亮度，截图也变暗了？** 说明这块屏走的是软件遮罩（不是背光），截图录屏会带上那层黑色。想验证通道，看窗口左下角：`DDC/CI` 是硬件，`软件调光 · 黑色遮罩` 是软件。

**笔记本合盖接外接屏，拖了没反应？** 1.1.1 之前会误把“看不见的内屏”当成目标。现在用 DisplayConfig 的活动路径判断真正点亮的屏；仍有问题就跑 `--list`，只应列出一条正在显示的屏幕。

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
