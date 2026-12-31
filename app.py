# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Desktop entry. Opening the panel never initiates a run."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from bh3.config import REALM_CHECK, TASKS, Config, load_records
from bh3.paths import DATA, FROZEN


def output(data):
    line = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2)
    if sys.stdout:
        print(line, flush=True)
    else:
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "diagnostic.txt").write_text(line + "\n", encoding="utf8")


def main():
    # Source users may invoke Python directly. Ask before loading the UI. The Windows
    # executable already requires elevation at creation time and never relaunches itself.
    if not FROZEN and len(sys.argv) == 1:
        from bh3.startup import admin, start_source_panel

        if not admin():
            return 0 if start_source_panel() else 1

    from bh3.windows import dpi_aware

    dpi_aware()
    parser = argparse.ArgumentParser(description="崩坏3一条龙")
    cmd = parser.add_mutually_exclusive_group()
    cmd.add_argument("--game-status", action="store_true", help="只检查崩坏3窗口和遮挡情况，不截图或输入")
    cmd.add_argument("--probe", action="store_true", help="仅读取前台游戏画面一次")
    cmd.add_argument("--plan", action="store_true", help="仅显示待执行任务")
    cmd.add_argument("--image", type=Path, help="分析本地截图，不连接游戏")
    cmd.add_argument("--check", action="store_true", help="离线验证资源、OCR 和设置")
    cmd.add_argument(
        "--realm-once", action="store_true", help="从当前减负准备或选角页开启一局正式深层序列，改变挑战进度"
    )
    cmd.add_argument("--realm-takeover", action="store_true", help="只接管已在关内的深层序列，禁止开新局")
    cmd.add_argument(
        "--realm-check", action="store_true", help="从乐土减负准备或选角页核对当前出战位，不开战"
    )
    cmd.add_argument("--practice", action="store_true", help="单独运行免费角色教学，需前台和管理员权限")
    cmd.add_argument("--run", action="store_true", help="仅允许执行已保存的无消耗非战斗任务")
    cmd.add_argument("--ui-test", type=Path, help="离线渲染各页到 PNG 文件")
    if not FROZEN:
        cmd.add_argument("--source-panel", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.game_status:
        from bh3.windows import Interrupted, NotReady, Window, key_down

        try:
            game = Window.find()
            game.check(grid=True)
            if key_down(1) or key_down(2):
                raise NotReady("正在操作鼠标")
        except Interrupted as exc:
            output({"就绪": False, "原因": str(exc)})
            return 1
        output({"就绪": True, "窗口": "BH3.exe"})
        return 0
    if args.probe or args.image:
        from bh3.inspect import diagnose, probe
        from bh3.vision import Frame, read_image

        output(asdict(diagnose(Frame(read_image(args.image)))) if args.image else probe())
        return 0
    if args.check:
        from bh3.selftest import check

        Config.load().validate()
        load_records()
        output(check())
        return 0
    if args.realm_once or args.realm_takeover:
        from bh3.ui import run_current_realm

        return run_current_realm(takeover=args.realm_takeover)
    if args.plan or args.run or args.practice or args.realm_check:
        from bh3.lock import single_instance
        from bh3.run import Runner, Switches

        config = Config.load()
        if args.realm_check:
            config.realm_mode = REALM_CHECK
            plan = ["realm"]
        else:
            plan = ["practice"] if args.practice else config.plan(load_records())
        config.validate_plan(plan)
        if args.plan:
            output([{"任务": TASKS[k].title, "说明": config.describe_cost(k) or TASKS[k].desc} for k in plan])
            return 0
        if args.run and any(TASKS[k].cost or TASKS[k].combat for k in plan):
            raise ValueError("含战斗或消耗任务，请在桌面面板确认后执行")
        # CLI runs never start a client, even with the GUI default enabled.
        config.launch = False

        def emit(code, state, line):
            if sys.stdout:
                print(line, flush=True)

        with single_instance():
            ok = Runner(config, Switches(), emit).run(plan)
        return 0 if ok else 2
    from bh3.ui import show

    return show(args.ui_test)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - final error boundary for the windowed executable
        if sys.stderr:
            traceback.print_exc()
        else:
            import ctypes

            try:
                folder = DATA / "logs"
                folder.mkdir(parents=True, exist_ok=True)
                (folder / f"error-{datetime.now():%Y%m%d-%H%M%S}.log").write_text(
                    traceback.format_exc(), encoding="utf8"
                )
            except OSError:
                pass
            if len(sys.argv) == 1:
                ctypes.windll.user32.MessageBoxW(None, str(exc), "崩坏3一条龙 · 运行异常", 0x10)
        raise SystemExit(1)
