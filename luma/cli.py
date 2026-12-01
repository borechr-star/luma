"""Command line front-end: ``luma --list``, ``luma --set 60``, ``luma --diag``."""

from __future__ import annotations

import argparse
import sys

from . import APP_NAME, __version__


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="luma",
        description=f"{APP_NAME} - 轻量 Windows 屏幕亮度调节器",
    )
    parser.add_argument("-l", "--list", action="store_true", help="列出所有显示器")
    parser.add_argument("-g", "--get", type=int, nargs="?", const=-1, metavar="INDEX",
                        help="读取亮度，可指定显示器序号")
    parser.add_argument("-s", "--set", type=int, metavar="PERCENT",
                        help="设置亮度 0-100")
    parser.add_argument("-i", "--index", type=int, default=0,
                        help="目标显示器序号，默认 0")
    parser.add_argument("-d", "--diag", action="store_true",
                        help="打印每块屏的 DDC/CI 诊断（能力位、VCP 码、失败原因）")
    parser.add_argument("--no-force", action="store_true",
                        help="关闭强制兼容：DDC 握手失败的屏幕不参与接管")
    parser.add_argument("--overlay", action="store_true",
                        help="软件调光改用黑色遮罩（默认走全屏色彩矩阵）")
    parser.add_argument("--gamma", action="store_true",
                        help="软件调光改用 Gamma 曲线")
    parser.add_argument("--fix-gamma", action="store_true",
                        help="把之前被意外留在显卡上的调暗曲线恢复成正常值")
    parser.add_argument("-q", "--quiet", action="store_true", help="不输出额外信息")
    parser.add_argument("-v", "--version", action="store_true", help="显示版本号")
    return parser


def _print_displays(manager) -> None:
    print(f"{APP_NAME} v{__version__} - 检测到 {len(manager)} 个显示器")
    for index, display in enumerate(manager.displays):
        print(f"  [{index}] {display.name}")
        channel = f"{display.method} · {display.detail}" if display.detail else display.method
        print(f"      通道: {channel}   当前亮度: {display.read()}%")


def _hex(value: int) -> str:
    return f"0x{int(value) & 0xFFFFFFFF:08X}"


_instance_handle = None


def _fix_gamma() -> int:
    from .backends.gamma import restore_saved_ramps

    fixed = restore_saved_ramps()
    print(f"已恢复 {fixed} 块屏幕的 Gamma 曲线" if fixed else "没有需要恢复的记录")
    return 0


def _acquire_single_instance() -> bool:
    """Refuse a second GUI instance: two dimmers fight over the same screen."""

    from . import single

    if single.acquire():
        return True
    try:
        import ctypes

        ctypes.WinDLL("user32").MessageBoxW(None, "Luma 已经在运行了。", "Luma", 0x40)
    except Exception:
        pass
    return False


def _print_diagnostics() -> int:
    from .backends.ddc import enumerate_ddc_monitors

    monitors = enumerate_ddc_monitors(force=True)
    print(f"{APP_NAME} v{__version__} - DDC/CI 诊断，共 {len(monitors)} 个物理输出")
    if not monitors:
        print("  没有枚举到物理显示器（可能全部由虚拟显示适配器承载）")
        return 0
    try:
        for index, monitor in enumerate(monitors):
            info = monitor.diagnosis()
            ok10, cur10, max10 = info["vcp10"]  # type: ignore[misc]
            ok6b, cur6b, max6b = info["vcp6b"]  # type: ignore[misc]
            okhl, low, cur, high = info["high_level"]  # type: ignore[misc]
            print(f"\n  [{index}] {monitor.description}  (rect={monitor.rect})")
            if monitor.uid:
                print(f"      UID: {monitor.uid}")
            print(f"      能力位: ok={info['caps_ok']} caps={_hex(info['caps'])} "
                  f"err={_hex(info['caps_error'])}")
            print(f"      VCP 0x10: ok={ok10} 当前={cur10} 最大={max10}")
            print(f"      VCP 0x6B: ok={ok6b} 当前={cur6b} 最大={max6b}")
            print(f"      High Level: ok={okhl} {low}/{cur}/{high}")
            print(f"      选用通道: {info['channel'] or '无（需要软件兜底）'}")
            caps = monitor.capabilities_string()
            if caps:
                print(f"      能力串: {caps[:160]}")
    finally:
        for monitor in monitors:
            try:
                monitor.close()
            except Exception:
                pass
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = _build_parser().parse_args(argv)

    if args.version:
        print(f"{APP_NAME} {__version__}")
        return 0

    if args.diag:
        return _print_diagnostics()

    if args.fix_gamma:
        return _fix_gamma()

    force = not args.no_force
    if args.overlay:
        soft_mode = "overlay"
    elif args.gamma:
        soft_mode = "gamma"
    else:
        soft_mode = "auto"
    wants_cli = args.list or args.get is not None or args.set is not None

    if not wants_cli:
        from .ui.app import LumaApp

        if not _acquire_single_instance():
            return 0
        try:
            return LumaApp(force=force, soft_mode=soft_mode).run()
        except Exception as error:  # pragma: no cover - GUI start-up guard
            print(f"启动界面失败: {error}", file=sys.stderr)
            return 1

    from .displays import DisplayManager

    manager = DisplayManager(force=force, soft_mode=soft_mode)
    if not len(manager):
        print("没有找到可调节的显示器", file=sys.stderr)
        return 2

    try:
        if args.list:
            _print_displays(manager)
            return 0

        index = max(0, min(args.index, len(manager) - 1))
        display = manager.displays[index]

        if args.set is not None:
            value = max(0, min(100, args.set))
            ok = display.write(value)
            display.sync_labels()
            if not ok:
                print("写入失败：硬件与软件通道都没能接管这块屏幕", file=sys.stderr)
                return 3
            if not args.quiet:
                print(f"{display.name} -> {value}%  ({display.method})")
            return 0

        if args.get is not None:
            print(display.read())
            return 0
    finally:
        manager.close()

    return 0
