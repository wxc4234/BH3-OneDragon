# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""A short battle tick alternates with slower OCR checks for floor and choice changes."""

from __future__ import annotations

import time

from .battle import HudReader, Rotation, white_panel
from .config import save_json
from .doors import camera_changed, landscape, sighted
from .realm_buffs import PAIR
from .realm_final import FINAL_MARKS
from .realm_hud import RealmSkills, charge, pause_button, pause_colors, skill_lit, travel_hud
from .realm_party import same_slot, slot_signature, verified_input
from .realm_shop import field_coins, recent_visit, remember_visit
from .realm_view import MOVES, TURNS
from .windows import Interrupted, NotReady


def realm_loop(runner, mission):
    from .config import REALM_TAKEOVER
    from .run import Gate, Paused

    r = runner
    state = mission.realm
    reader = HudReader()
    skills = RealmSkills(r.conf.keys)
    rotation = Rotation(mission.team)
    gate = Gate()
    started = progress = time.monotonic()
    next_scan = 0.0
    combat = False
    last = ""
    last_report = started
    actions = total_moves = 0
    uncertain = False
    notice_since = None
    before_turn = None
    unchanged = 0
    portrait = None
    away = None
    current_only = getattr(r, "realm_here", False)
    state.party_only = current_only and r.conf.realm_mode != REALM_TAKEOVER
    state.start_paused = current_only and r.conf.realm_mode == REALM_TAKEOVER
    vita = mission.team.style == "千星开环"
    game_pid = getattr(r.window, "pid", None)
    restore_visit = r.conf.realm_mode == REALM_TAKEOVER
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
                if "不在前台" in str(e) or "最小化" in str(e):
                    if away is None:
                        away = time.monotonic()
                        r.log("已松开按键，等待崩坏3回到前台后重新识别", "waiting")
                    r.delay(0.32)
                    continue
                if "全黑" in str(e) or "遮挡" in str(e):
                    r.delay(0.25)
                    continue
                raise
            if away is not None:
                away = None
                r.log("游戏已返回前台，重新核对当前画面", "running")
            if combat:
                hud = reader.scan(
                    f, now, permit_ocr=False, detect_role=mission.team.style in ("识别角色", "千星开环")
                )
                if hud.live and not white_panel(f) and not pause_colors(f):
                    check_f = not state.f_pressed and skill_lit(f)
                    if not check_f and (rotation.held or now < next_scan):
                        r.publish_scan(f)
                        skills.tick(rotation, hud, time.monotonic(), r.controls, r.log, frame=f)
                        if now - last_report >= 6:
                            r.log(
                                f"乐土第 {state.floor} 层 · 已执行 {total_moves + rotation.moves} 个战斗动作"
                            )
                            last_report = now
                        r.delay(0.014 if skills.mech else 0.025)
                        continue
                else:
                    rotation.interrupt(r.controls)
                    combat = False
            # Expensive OCR and gate detection are performed only with no buttons held.
            if rotation.held:
                rotation.interrupt(r.controls)
            decision = mission.decide(f)
            if decision.tag == "er_timer_check":
                if notice_since is None:
                    notice_since = now
                elif now - notice_since >= 4.5:
                    raise Interrupted("失败提示持续未消失，保留当前进度")
            else:
                notice_since = None
            if before_turn is not None:
                if decision.op in {"look", "walk"}:
                    if camera_changed(before_turn, f):
                        unchanged = 0
                    else:
                        unchanged += 1
                        if unchanged >= 2:
                            raise Interrupted("两次转动后背景未变化，已停止拖动视角")
                before_turn = None
            if decision.tag != "er_unpause":
                state.start_paused = False
            r.publish_scan(f, decision)
            if decision.op != "stop":
                uncertain = False
            if decision.op == "stop":
                rotation.interrupt(r.controls)
                gate.previous = None
                combat = False
                if decision.tag == "er_warning" and not uncertain and state.floor:
                    # No input while a transient match is rechecked against a fresh frame.
                    r.log("复核 · " + decision.note, "waiting")
                    uncertain = True
                    r.delay(0.15)
                    continue
                if decision.tag == "relogin":
                    r.log("乐土登录状态发生变化，请在游戏内完成验证", "login")
                raise Interrupted(decision.note)
            limited = state.check_party or (state.party_only and not state.in_stage)
            if current_only and decision.tag in {"session", "enter", "er_continue", "er_lite", "er_normal"}:
                raise Interrupted("仅处理当前一局，已阻止额外的导航、登录或续打")
            if (
                limited
                and decision.op not in ("wait", "done")
                and not verified_input(state.entry, decision, f, allow_start=not state.check_party)
            ):
                raise Interrupted("出战位核对已阻止其他操作")
            if (
                decision.tag in ("er_start", "er_checked")
                and state.entry.pc_slot
                and not same_slot(portrait, f)
            ):
                raise Interrupted("返回后出战位头像发生变化，未开战")
            if current_only and r.conf.realm_mode == REALM_TAKEOVER and decision.tag == "er_start":
                raise Interrupted("关内接管禁止开战")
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
                if not hud.live or white_panel(f) or pause_colors(f):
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
                skills.observe(f, time.monotonic(), fighting=decision.tag == "er_enemy", log=r.log)
                if vita:
                    skills.observe_mech(f, hud, r.log, slow=True)
                # Never press J using a frame captured before a slow OCR pass.
                r.delay(0.01)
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
                return f"{decision.note} · {total_moves + rotation.moves} 个战斗动作 · F 按下 {skills.attempts} 次，能量下降 {skills.spent} 次"
            if time.monotonic() - now > 1.6:
                r.log("放弃过期的乐土画面，重新识别")
                continue
            if actions >= 650:
                raise Interrupted("已到乐土动作上限")
            r.switches.check()
            shop_input = decision.tag.startswith("er_shop_") or (
                decision.tag in {"er_enter", "er_panel"} and decision.proof == "商店"
            )
            # Rebuild the decision from current UI evidence and the outstanding order.
            if shop_input and (not state.can_shop or state.decide(f) != decision):
                raise Interrupted("无法复核本局银币商店操作，未继续输入")
            if decision.tag.startswith("er_bless_") and state.decide(f) != decision:
                raise Interrupted("无法复核专属刻印选择栏，未继续滑动")
            if decision.tag in MOVES | TURNS | FINAL_MARKS | {"er_compare", "er_centered"} and (
                not travel_hud(f) or state.decide(f) != decision
            ):
                raise Interrupted("没有核实战后门排，停止回中操作")
            if decision.op == "walk":
                if not (skills.f_key and skills.l_key) or skills.last_press is not None:
                    skills.observe(f, time.monotonic(), fighting=False, log=r.log)
                r.window.check(r.camera.bounds, grid=True)
                if decision.tag in {"er_orbit_step", "er_ground", "er_unblock"}:
                    r.walk(*decision.point, settle=0.21, watch=sighted)
                else:
                    r.walk(*decision.point, settle=0.18)
            elif decision.op == "look":
                if not (
                    r.conf.realm_walk
                    and travel_hud(f)
                    and decision.tag in TURNS | {"er_look_left", "er_look_right"}
                    and decision.point
                    and decision.point[1] == 0
                ):
                    raise Interrupted("未能复核战后界面和转向，已停止寻找传送门")
                before_turn = landscape(f)
                r.controls.turn_view(decision.point[0], unlock=r.conf.layout == "键鼠")
            elif decision.op == "key":
                key = {
                    "er_quick": "F",
                    "er_f": "F",
                    "er_enter": r.conf.keys["interact"],
                    "er_shop_open": r.conf.keys["interact"],
                    "er_dialog": "SPACE",
                }[decision.tag]
                r.window.check(r.camera.bounds, grid=True)
                try:
                    r.controls.key(key, True)
                    r.controls.wait(94)
                finally:
                    r.controls.release()
            elif decision.op == "click":
                if decision.tag == "er_unpause":
                    if not (
                        state.start_paused
                        and current_only
                        and r.conf.realm_mode == REALM_TAKEOVER
                        and actions == 0
                        and (button := pause_button(f))
                        and button.xy == decision.point
                    ):
                        raise Interrupted("未核实乐土继续战斗按钮，保留暂停状态")
                    state.start_paused = False
                if decision.tag == "er_slot" and decision.proof == state.entry.slot_proof:
                    portrait = slot_signature(f)
                if decision.tag == "er_start" and (
                    state.check_party or state.in_stage or state.hits["er_start"] or state.hits["er_continue"]
                ):
                    raise Interrupted("已阻止重复开战")
                r.perform(decision)
            elif decision.op == "mark" and (
                decision.tag in FINAL_MARKS
                or decision.tag.startswith("er_pick_")
                or decision.tag in {"er_shop_resume", "er_shop_upgraded", "er_shop_realign"}
                or decision.tag in {"er_bless_rank", "er_shop_select", "er_shop_rank", "er_shop_missed"}
                or decision.tag in {"er_f_reset", "er_shop_paid", "er_relocate", "er_compare", "er_centered"}
            ):
                # Acknowledgements update state only, without issuing a further input.
                pass
            elif decision.op == "mark" and decision.tag.startswith("er_floor_"):
                total_moves += rotation.moves
                skills.reset_floor()
                reader = HudReader()
                rotation = Rotation(mission.team)
                gate = Gate()
            else:
                raise Interrupted("未知乐土操作，已停止")
            if decision.tag == "er_f":
                skills.note_press(charge(f))
            if decision.tag == "er_f_reset":
                skills.observe(f, time.monotonic(), fighting=False, log=r.log)
            mission.commit(decision)
            if decision.tag.startswith("er_floor_") and restore_visit:
                restore_visit = False
                if (
                    not state.shop.done
                    and travel_hud(f)
                    and recent_visit(r.directory, game_pid, state.floor, field_coins(f))
                ):
                    state.shop.done = True
                    r.log("本局本层已离店，跳过摊位并查看出口", "running")
            if (
                state.shop.done
                and state.shop.wallet is not None
                and (decision.tag == "er_shop_back" or decision.tag.startswith("er_floor_"))
            ):
                try:
                    remember_visit(r.directory, game_pid, state.floor, state.shop.wallet)
                except OSError:
                    r.log("已离店，本地未能记录本层访问", "waiting")
            if decision.tag in {"er_shop_upgrades", "er_shop_paid", "er_shop_upgraded"}:
                gate = Gate()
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
            if decision.op == "walk":
                forward, right = decision.point
                steps = " ".join(
                    f"{key} {abs(ms)}ms"
                    for key, ms in (
                        ("前" if forward > 0 else "后", forward),
                        ("右" if right > 0 else "左", right),
                    )
                    if ms
                )
                last += f" · 计划 {steps}"
            if decision.op in {"walk", "look"} and (visible := getattr(f, "_realm_hits", ())):
                last += " · " + "、".join(f"{h.kind}({h.x},{h.h})" for h in visible[:5])
            r.log(last, "running")
            r.delay(decision.settle if decision.op != "mark" else 0.07)
        except Paused:
            before = time.monotonic()
            rotation.interrupt(r.controls)
            gate.previous = None
            combat = False
            r.resume()
            if state.entry.pc_slot and not state.in_stage:
                # Never use proof obtained before a pause to start a battle.
                raise Interrupted("准备阶段已暂停，角色核对失效，请重新运行")
            started += time.monotonic() - before
            progress = time.monotonic()
