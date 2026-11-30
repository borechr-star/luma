"""Command line front-end: ``luma --list``, ``luma --set 60``."""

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
    parser.add_argument("-q", "--quiet", action="store_true", help="不输出额外信息")
    parser.add_argument("-v", "--version", action="store_true", help="显示版本号")
    return parser


def _print_displays(manager) -> None:
    print(f"{APP_NAME} v{__version__} - 检测到 {len(manager)} 个显示器")
    for index, display in enumerate(manager.displays):
        print(f"  [{index}] {display.name}")
        print(f"      通道: {display.method}   当前亮度: {display.read()}%")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = _build_parser().parse_args(argv)

    if args.version:
        print(f"{APP_NAME} {__version__}")
        return 0

    wants_cli = args.list or args.get is not None or args.set is not None

    if not wants_cli:
        from .ui.app import LumaApp

        try:
            return LumaApp().run()
        except Exception as error:  # pragma: no cover - GUI start-up guard
            print(f"启动界面失败: {error}", file=sys.stderr)
            return 1

    from .displays import DisplayManager

    manager = DisplayManager()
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
            if not ok:
                print("写入失败，该显示器可能不支持硬件调光", file=sys.stderr)
                return 3
            if not args.quiet:
                print(f"{display.name} -> {value}%")
            return 0

        if args.get is not None:
            print(display.read())
            return 0
    finally:
        manager.close()

    return 0
