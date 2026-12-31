# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""A short battle tick alternates with slower OCR checks for floor and choice changes."""

from __future__ import annotations

import time

from .battle import HudReader, Rotation, white_panel
from .config import save_json
from .realm_buffs import PAIR
from .windows import Interrupted, NotReady


def realm_loop(runner, mission):
    from .run import Gate, Paused

    r = runner
    state = mission.realm
    reader = HudReader()
    rotation = Rotation(mission.team)
    gate = Gate()
    started = progress = time.monotonic()
    next_scan = 0.0
    combat = False
    last = ""
    last_report = started
    actions = total_moves = 0
    while True:
        try:
            r.switches.check()
            now = time.monotonic()
            if now - started > r.conf.realm_minutes * 60:
                raise Interrupted("已到乐土整局时限，保留当前进度")
            if now - progress > max(40, r.conf.wait_seconds):
                raise Interrupted("乐土画面没有进展，停止于" + (last or "等待楼层"))
            try:
                f = r.read_frame()
            except NotReady as e:
                rotation.interrupt(r.controls)
                gate.previous = None
                combat = False
                if "全黑" in str(e) or "遮挡" in str(e):
                    r.delay(0.25)
                    continue
                raise
            if combat:
                hud = reader.scan(
                    f, now, permit_ocr=False, detect_role=mission.team.style in ("识别角色", "千星开环")
                )
                if hud.live and not white_panel(f) and (rotation.held or now < next_scan):
                    r.publish_scan(f)
                    rotation.tick(hud, now, r.controls, r.conf.keys)
                    if now - last_report >= 6:
                        r.log(f"乐土第 {state.floor} 层 · 已执行 {total_moves + rotation.moves} 个战斗动作")
                        last_report = now
                    r.delay(0.025)
                    continue
                if not hud.live or white_panel(f):
                    rotation.interrupt(r.controls)
                    combat = False
            # Expensive OCR and gate detection are performed only with no buttons held.
            if rotation.held:
                rotation.interrupt(r.controls)
            decision = mission.decide(f)
            r.publish_scan(f, decision)
            if decision.op == "stop":
                if decision.tag == "relogin":
                    r.log("乐土登录状态发生变化，请在游戏内完成验证", "login")
                raise Interrupted(decision.note)
            if (
                state.open_only
                and decision.op not in ("wait", "done", "login")
                and decision.tag
                not in {
                    "er_home",
                    "entry",
                    "er_tab",
                    "er_open",
                    "er_quick",
                    "er_deep",
                    "er_notice",
                    "er_update",
                    "session",
                    "enter",
                }
            ):
                raise Interrupted("只打开深层序列，已阻止其他操作")
            if decision.op == "battle":
                hud = reader.scan(
                    f,
                    time.monotonic(),
                    permit_ocr=True,
                    detect_role=mission.team.style in ("识别角色", "千星开环"),
                )
                if not hud.live or white_panel(f):
                    combat = False
                    rotation.interrupt(r.controls)
                    gate.previous = None
                    r.delay(0.21)
                    continue
                if not combat:
                    if not gate.consider(decision):
                        r.delay(0.12)
                        continue
                    combat = True
                    r.log(f"第 {state.floor} 层 · 开始乐土战斗 · {mission.team.style}", "running")
                    last_report = now
                progress = now
                next_scan = time.monotonic() + 0.69
                rotation.tick(hud, time.monotonic(), r.controls, r.conf.keys)
                r.delay(0.02)
                continue
            rotation.interrupt(r.controls)
            combat = False
            if decision.op in ("login", "wait"):
                if decision.op == "login":
                    r.log("乐土登录状态发生变化，请在游戏内完成登录", "login")
                    raise Interrupted("登录状态变化，请重新登录后核对当前挑战")
                gate.previous = None
                if last != decision.note:
                    last = decision.note
                    r.log(last, "waiting")
                r.delay(0.26)
                continue
            if not gate.consider(decision):
                r.delay(0.1)
                continue
            if decision.op == "done":
                return f"{decision.note} · {total_moves + rotation.moves} 个战斗动作"
            if time.monotonic() - now > 1.6:
                r.log("放弃过期的乐土画面，重新识别")
                continue
            if actions >= 650:
                raise Interrupted("已到乐土动作上限")
            r.switches.check()
            if decision.op == "walk":
                r.window.check(r.camera.bounds, grid=True)
                r.walk(*decision.point)
            elif decision.op == "key":
                key = {"er_quick": "F", "er_enter": r.conf.keys["interact"], "er_dialog": "SPACE"}[
                    decision.tag
                ]
                r.window.check(r.camera.bounds, grid=True)
                try:
                    r.controls.key(key, True)
                    r.controls.wait(94)
                finally:
                    r.controls.release()
            elif decision.op == "click":
                r.perform(decision)
            elif decision.op == "mark" and decision.tag.startswith("er_floor_"):
                total_moves += rotation.moves
                reader = HudReader()
                rotation = Rotation(mission.team)
                gate = Gate()
            else:
                raise Interrupted("未知乐土操作，已停止")
            mission.commit(decision)
            if decision.tag in ("er_lite", "er_normal") and decision.proof == PAIR:
                mode = "减负战斗" if decision.tag == "er_lite" else "普通战斗"
                try:
                    save_json(r.directory / "realm_buffs.json", {"负荷": [15, 15], "合计": 30, "入口": mode})
                    r.log("已保存战前增益 · 15 + 15 = 30 · " + mode, "running")
                except OSError:
                    r.log("已核实两项 15 增益，本地记录写入失败", "waiting")
            actions += 1
            progress = time.monotonic()
            last = decision.note
            r.log(last, "running")
            r.delay(decision.settle if decision.op != "mark" else 0.07)
        except Paused:
            before = time.monotonic()
            rotation.interrupt(r.controls)
            gate.previous = None
            combat = False
            r.resume()
            started += time.monotonic() - before
            progress = time.monotonic()
