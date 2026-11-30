# Luma

**轻量、原生手感的 Windows 屏幕亮度调节器。** 不弹广告、常驻内存约 20 MB，拖动即调，支持全局热键与命令行。

![screenshot](docs/screenshot.png)

## 特性

- **三种调光通道，自动挑选**：内置屏走 WMI（`WmiMonitorBrightness`），外接屏走 DDC/CI（VESA MCCS），都不支持时退回 Gamma 软件调光。
- **真·硬件调光**：调的是背光而不是画面蒙版，不会发灰、不影响截图与录屏。
- **多显示器**：窗口顶部按屏切换，各自记忆亮度。
- **全局热键**：`Ctrl+Alt+↑ / ↓` 每档 5%，窗口不在前台也生效；被显卡驱动占用时自动改用 `Ctrl+Alt+PgUp/PgDn`、`Ctrl+Alt+Shift+↑/↓`。
- **键盘操作**：`↑ ↓ ← →` 微调，`Home / End` 一键最亮 / 最暗，`Esc` 收起窗口。
- **零运行时依赖**：打包后为单文件 `Luma.exe`，双击即用；仅 10 MB。
- **命令行**：`luma --get`、`luma --set 60`、`luma --list`，方便脚本与自动化调用。

## 安装

从 [Releases](https://github.com/borechr-star/luma/releases) 下载 `Luma.exe` 直接运行，无需安装。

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
```

## 调光通道说明

| 通道 | 适用 | 原理 | 备注 |
| --- | --- | --- | --- |
| WMI | 笔记本内置屏 | `root\WMI` 的 `WmiMonitorBrightnessMethods.WmiSetBrightness` | 与系统设置里的亮度滑杆同一通道 |
| DDC/CI | 支持 MCCS 的外接显示器 | `dxva2!SetMonitorBrightness` | 需要显示器菜单里开启 DDC/CI |
| 软件调光 | 以上都不支持的屏幕 | `gdi32!SetDeviceGammaRamp` | 画面会略失对比度，退出即恢复 |

## 常见问题

**外接屏调不动？** 在显示器 OSD 菜单里打开 *DDC/CI*（部分品牌叫 *Display Data Channel*），并在显卡驱动中允许 DDC 通信；仍无效时程序会自动退回软件调光。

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
│   ├── backends/       # ddc.py / wmi.py / gamma.py
│   ├── ui/             # app.py / widgets.py / theme.py
│   ├── displays.py     # 显示器发现与通道选择
│   ├── hotkeys.py      # 全局热键
│   ├── config.py       # %APPDATA%\Luma\config.json
│   └── cli.py          # 命令行入口
├── main.py             # 启动入口
├── Luma.spec           # PyInstaller 配置
└── build.ps1
```

## English

Luma is a tiny Windows brightness controller with a native-feeling dark UI. It talks to the internal panel through WMI, to external monitors through DDC/CI, and falls back to gamma-ramp dimming. Single-file `Luma.exe` (10 MB), global hotkeys, multi-monitor support and a small CLI. MIT licensed.

## License

[MIT](LICENSE)
