# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Queue runner shared by the desktop panel and the standalone CLI."""

from __future__ import annotations

import os
import threading
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from .battle import HudReader, Rotation, Tutorial, lesson_speech, white_panel
from .config import ACTIVITY_GOAL, ACTIVITY_TASKS, REALM_CHECK, TASKS, Config, load_records, period, save_json
from .flow import Mission, Step
from .inspect import blocked, bridge, identify, login_state
from .paths import DATA
from .startup import admin, start_game
from .training import advance, classroom_result, end_notice, find_beacon, interaction
from .vision import Frame, engine
from .windows import Camera, Controls, Interrupted, MissingWindow, NotReady, Window, game_running, key_down


class Paused(RuntimeError):
    pass


class Stopped(Interrupted):
    pass


class Switches:
    def __init__(self):
        self.stop = threading.Event()
        self.pause = threading.Event()
        self.finished = threading.Event()
        self.hud_cycles = 0
        self.login_until = 0.0

    def toggle(self):
        if self.pause.is_set():
            self.pause.clear()
        else:
            self.pause.set()

    def monitor(self):
        f7, f8 = key_down(0x76), key_down(0x77)
        while not self.finished.wait(0.025):
            if key_down(0x78):
                self.stop.set()
                return
            overlay = key_down(0x76)
            if overlay and not f7:
                self.hud_cycles += 1
            f7 = overlay
            down = key_down(0x77)
            if down and not f8:
                self.toggle()
            f8 = down

    def check(self):
        if self.stop.is_set():
            raise Stopped("已手动停止")
        if self.pause.is_set():
            raise Paused


class Gate:
    """Require fresh, consecutive and spatially consistent decisions. Bound all repeated actions."""

    def __init__(self, limit=45):
        self.limit = limit
        self.previous = None
        self.same = None
        self.repeats = 0
        self.total = 0
        self.actions = Counter()

    def consider(self, d: Step):
        if d.op not in {"click", "mark", "return", "done", "battle", "walk", "look", "key"}:
            self.previous = None
            return False
        if self.previous is None or not self.previous.corroborates(d):
            self.previous = d
            return False
        self.previous = None
        if d.op == "click":
            if not d.point or any(
                not (0 <= x < 1280 and 0 <= y < 720) for x, y in [d.point, d.end or d.point]
            ):
                raise Interrupted("目标范围无效")
            self.total += 1
            self.actions[d.tag] += 1
            self.repeats = self.repeats + 1 if self.same == d.note else 1
            self.same = d.note
            if self.total > self.limit or self.repeats > 4 or self.actions[d.tag] > 10:
                raise Interrupted(f"重复操作没有进展，停止于「{d.note}」")
        return True


class Runner:
    def __init__(self, config: Config, switches: Switches, event, *, directory: Path = DATA):
        self.conf, self.switches, self.event = config, switches, event
        self.directory = directory
        self.code = ""
        self.window = None
        self.cold_start = False
        self.realm_here = False
        self.bound = self.scanned = None
        self.last_scan = -1.0
        self.first_frame = None
        self.camera = None
        self.controls = None
        self.records = {}
        self.last_detail = ""
        self.results = {}
        self.skipped = {}
        self.reserved = {}
        self.partial = {}
        self.activity = None
        self.activity_issue = ""
        self.day = period("daily")
        self.in_queue = False
        self.log_path = (
            directory / "logs" / (datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}.log")
        )

    def log(self, text, state=""):
        line = f"{datetime.now():%H:%M:%S}  {TASKS[self.code].title if self.code else '一条龙'}  {text}"
        with self.log_path.open("a", encoding="utf8") as stream:
            print(line, file=stream, flush=True)
        self.event(self.code, state, line)

    def publish_scan(self, frame, decision=None, *, private=False):
        if self.scanned is None:
            return
        now = time.monotonic()
        if decision is None and now - self.last_scan < 0.12:
            return
        self.last_scan = now
        target = decision.point if decision and decision.op == "click" else None
        if decision:
            private = private or decision.op == "login" or decision.tag in {"session", "enter"}
        activity = decision.points if decision and decision.points is not None else self.activity
        self.scanned(frame.scan(private=private, target=target, activity=activity))

    def read_frame(self):
        if self.first_frame is not None:
            frame, captured = self.first_frame
            self.first_frame = None
            if time.monotonic() - captured < 1.25:
                self.window.check(self.camera.bounds, grid=True)
                return frame
        return Frame(self.camera.read())

    def enter_if_needed(self, first):
        """Check a running client as well as a newly started one, independent of daily completion."""
        if first == "login":
            return
        if not self.cold_start:
            try:
                captured = time.monotonic()
                frame = Frame(self.camera.read())
                self.first_frame = (frame, captured)
                if not login_state(frame) and not frame.text("正在加载|着色器编译|正在连接服务器"):
                    return
            except NotReady as exc:
                if "全黑" not in str(exc):
                    raise
        self.log("正在核对登录状态，进入舰桥后继续本轮任务", "waiting")
        entry = Mission("login", self.conf)
        entry.entry_only = True
        entry.realm_route = first in ("realm", "realm_open", "realm_reward")
        result = self.drive(entry)
        self.controls.release()
        self.log(result + "，继续任务", "running")

    def delay(self, seconds):
        until = time.monotonic() + seconds
        while True:
            self.switches.check()
            left = until - time.monotonic()
            if left <= 0:
                return
            self.switches.stop.wait(min(0.05, left))

    def connect(self):
        """Make at most one launch attempt, only before a client or game window has been seen."""
        started = time.monotonic()
        timeout = 90
        last = ""
        checked = False
        activated = False
        client = None
        missing = "等待崩坏3游戏窗口"
        while True:
            self.switches.check()
            try:
                window = Window.find()
                checked = True
                if not activated:
                    activated = True
                    window.activate()
                window.check(grid=True)
                self.window = window
                return
            except MissingWindow:
                if not checked:
                    checked = True
                    if self.conf.launch:
                        self.cold_start = True
                        timeout = 180
                        if game_running():
                            missing = "BH3.exe 正在运行，等待游戏窗口就绪，不重复启动"
                        else:
                            self.switches.check()
                            client = start_game(self.conf.game_exe)
                            missing = "已启动 BH3.exe，等待游戏窗口并核对登录状态"
                    else:
                        missing = "自动启动已关闭，请手动打开崩坏3，或在「游戏设置」中开启自动启动"
                elif client is not None and time.monotonic() - started >= 8:
                    status = client.poll()
                    if status is not None and not game_running():
                        raise Interrupted(
                            f"BH3.exe 已退出（退出码 {status}），请先用米哈游启动器检查更新和游戏文件"
                        ) from None
                message = missing
            except NotReady as exc:
                message = str(exc)
            if time.monotonic() - started >= timeout:
                raise Interrupted("连接超时。" + message)
            if message != last:
                last = message
                self.log(f"{last}，最多等待 {timeout} 秒", "waiting")
            self.delay(0.65)

    def resume(self):
        self.controls.release()
        self.log("已暂停。将崩坏3切回前台，按 F8 继续", "paused")
        while self.switches.pause.is_set():
            if self.switches.stop.wait(0.08):
                raise Stopped("已停止")
        self.log("3 秒后重新识别画面", "running")
        self.delay(3)
        self.window.check(self.camera.bounds, grid=True)

    def perform(self, d: Step):
        self.switches.check()
        self.window.check(self.camera.bounds, grid=True)
        if self.code == "realm_reward" and d.tag == "er_week":
            self.controls.realm_reward(d.point)
        elif self.code == "realm" and d.end and (d.tag.startswith(("er_bless_", "er_shop_"))):
            self.controls.click(d.point, d.hold, d.end, 160)
        else:
            self.controls.click(d.point, d.hold, d.end)

    def walk(self, forward, right, *, settle=0.36, watch=None):
        holds = {
            "forward" if forward >= 0 else "back": abs(forward),
            "right" if right >= 0 else "left": abs(right),
        }
        try:
            for action, ms in holds.items():
                if ms:
                    self.controls.key(self.conf.keys[action], True)
            start = time.monotonic()
            next_watch = start + 0.15
            while any(holds.values()):
                remains = min(ms for ms in holds.values() if ms) - (time.monotonic() - start) * 1000
                self.controls.wait(max(1, min(18, remains)))
                elapsed = (time.monotonic() - start) * 1000
                for action, ms in holds.items():
                    if ms and elapsed >= ms:
                        self.controls.key(self.conf.keys[action], False)
                        holds[action] = 0
                if any(holds.values()):
                    live = Frame(self.camera.read())
                    if not live.match("pause", (0, 0, 153, 113), 0.78) or white_panel(live):
                        break
                    if watch and time.monotonic() >= next_watch:
                        if watch(live):
                            break
                        next_watch = time.monotonic() + 0.16
        finally:
            self.controls.release()
        self.delay(settle)

    def leave_classroom(self, moves):
        self.log("已出现教学结束指引，停止出招，定位蓝圈")
        previous = last = None
        steps = stale = settled = tries = 0
        attempted_at = -1
        gate = Gate()
        start = time.monotonic()
        while time.monotonic() - start < 43:
            self.switches.check()
            try:
                frame = Frame(self.camera.read())
            except NotReady as exc:
                if "全黑" in str(exc) or "遮挡" in str(exc):
                    self.delay(0.31)
                    previous = None
                    gate.previous = None
                    continue
                raise
            if login_state(frame):
                self.publish_scan(frame, private=True)
                self.log("战斗中登录状态变化，请在游戏内重新登录", "login")
                raise Interrupted("登录状态变化，请核对教学进度")
            if blocked(frame) or frame.text(
                "放弃战斗|继续战斗|是否复活|挑战失败|消耗体力|战斗失败|购买|挑战书|确认退出"
            ):
                raise Interrupted("出现退出、失败或费用提示，未继续")
            paused_icon = frame.match("pause", (0, 0, 159, 119), 0.79)
            self.publish_scan(frame)
            if not paused_icon:
                settled = settled + 1 if classroom_result(frame) else 0
                if settled >= 2:
                    return f"教学已结算 · {moves} 个战斗动作，{steps} 次蓝圈定位移动"
                previous = None
                gate.previous = None
                self.delay(0.35)
                continue
            if a := interaction(frame):
                action = Step("click", "与教学终点交互", a.xy, tag="end_lesson")
                if gate.consider(action):
                    if gate.total > 2:
                        raise Interrupted("等待蓝圈交互结果，未继续点击")
                    self.window.check(self.camera.bounds, grid=True)
                    key = self.conf.keys["interact"]
                    try:
                        self.controls.key(key, True)
                        self.controls.wait(90)
                    finally:
                        self.controls.release()
                    self.log(action.note + " · " + key)
                    self.delay(1.6)
                previous = None
                self.delay(0.1)
                continue
            gate.previous = None
            if gate.total or not end_notice(frame):
                previous = None
                self.delay(0.26)
                continue
            target = find_beacon(frame, last)
            if (
                not target
                or not previous
                or abs(target.x - previous.x) > 52
                or abs(target.bottom - previous.bottom) > 51
            ):
                previous = target
                self.delay(0.14)
                continue
            if steps >= 16:
                raise Interrupted("到达教学移动上限，未盲走")
            crossing = last and (last.x - 606) * (target.x - 606) < 0
            near = target.bottom >= 487 and (
                abs(target.x - 606) < 195 or (crossing and abs(target.x - 606) < 310)
            )
            if near and tries < 4 and attempted_at != steps:
                attempted_at = steps
                tries += 1
                last = target
                key = self.conf.keys["interact"]
                self.window.check(self.camera.bounds, grid=True)
                try:
                    self.controls.key(key, True)
                    self.controls.wait(95)
                finally:
                    self.controls.release()
                self.log("已到蓝圈附近，按指引交互 · " + key)
                self.delay(1.1)
                previous = None
                continue
            if last and abs(target.x - last.x) + abs(target.bottom - last.bottom) < 11:
                stale += 1
                if stale > 2:
                    raise Interrupted("蓝圈没有接近，停止移动")
            else:
                stale = 0
            forward, right = advance(target)
            self.log(f"蓝圈 {target.x}, {target.bottom} · 向前 {forward} ms，横移 {right:+} ms")
            self.walk(forward, right)
            last = target
            steps += 1
            previous = None
        raise Interrupted("已执行教学步骤，但未核实蓝圈交互及最终结算")

    def battle(self, mission: Mission):
        self.log(f"等待战斗画面，使用「{mission.team.style}」", "running")
        rotation = Rotation(mission.team)
        reader = HudReader()
        tutor = Tutorial() if mission.code == "practice" else None
        prev_hint = ""
        lines = 0
        bubble_seen = False
        obstruction = 0.0
        next_exit_check = 0.0
        start = last_live = last_report = time.monotonic()
        check_after = 0.0
        result = ""
        confirmed = 0
        prev_role = ""
        while True:
            self.switches.check()
            now = time.monotonic()
            if now - start > self.conf.battle_seconds:
                raise Interrupted("战斗超过设定时间，已松开按键")
            try:
                frame = Frame(self.camera.read())
                obstruction = 0.0
            except NotReady as exc:
                rotation.interrupt(self.controls)
                bubble_seen = False
                if "遮挡" in str(exc) or "全黑" in str(exc):
                    if not obstruction:
                        obstruction = now
                        self.log("等待画面恢复，已松开战斗按键")
                    if now - obstruction < 6:
                        self.delay(0.23)
                        continue
                raise
            if tutor and not rotation.held and now >= next_exit_check:
                next_exit_check = now + 0.95
                if (
                    frame.match("pause", (0, 0, 153, 116), 0.79)
                    and (end_notice(frame) or interaction(frame))
                    and not blocked(frame)
                    and not login_state(frame)
                ):
                    rotation.interrupt(self.controls)
                    return self.leave_classroom(rotation.moves)
            if tutor and white_panel(frame):
                rotation.interrupt(self.controls)
                if lesson_speech(frame) and not blocked(frame) and not login_state(frame):
                    last_live = now
                    if bubble_seen:
                        if lines >= 24:
                            raise Interrupted("教学提示过多，未继续")
                        self.controls.next_lesson_line()
                        lines += 1
                        self.log(f"按教学说明进入下一句 · {lines}")
                        self.delay(1.15)
                        bubble_seen = False
                    else:
                        bubble_seen = True
                        self.delay(0.18)
                    continue
            bubble_seen = False
            hud = reader.scan(
                frame,
                now,
                permit_ocr=not rotation.held and now > check_after,
                detect_role=mission.team.style == "识别角色",
            )
            if hud.live:
                result = ""
                confirmed = 0
                last_live = now
                if rotation.confirmed == 0 and login_state(frame):
                    rotation.interrupt(self.controls)
                    self.publish_scan(frame, private=True)
                    self.log("战斗中登录状态变化，请在游戏内重新登录", "login")
                    raise Interrupted("登录状态变化，已停止战斗，请核对进度")
                if rotation.confirmed == 0 and (
                    blocked(frame)
                    or frame.text("继续战斗|放弃战斗|战斗失败|选择刻印|战斗结算|最高连击数|^挑战成功$")
                ):
                    raise Interrupted("战斗界面上有弹窗或已经结算")
                if tutor and not rotation.held:
                    hint = tutor.read(frame, now)
                    if hint and hint != prev_hint:
                        prev_hint = hint
                        self.log("跟随教学提示 · " + hint)
                    hud = replace(hud, hint=hint)
                self.publish_scan(frame)
                beat = rotation.tick(hud, time.monotonic(), self.controls, self.conf.keys)
                if beat and beat.key and rotation.moves == 1:
                    self.log("战斗画面已连续确认，开始操作")
                if hud.role and hud.role != prev_role:
                    prev_role = hud.role
                    self.log("识别当前角色 · " + hud.role)
                if now - last_report > 5:
                    self.log(f"战斗中 · 已执行 {rotation.moves} 个动作")
                    last_report = now
                self.delay(0.021)
                continue
            rotation.interrupt(self.controls)
            if now >= check_after:
                check_after = now + 0.55
                if login_state(frame):
                    self.publish_scan(frame, private=True)
                    self.log("战斗中登录状态变化，请在游戏内重新登录", "login")
                    raise Interrupted("登录状态变化，已停止战斗，请核对进度")
                if blocked(frame):
                    raise Interrupted("遇到确认画面，已停止战斗")
                if frame.text(
                    "战斗失败|挑战失败|无法复活|是否复活|选择刻印|放弃战斗|继续战斗|是否退出|重新开始"
                ):
                    raise Interrupted("出现失败、暂停或需选择的画面，未重试")
                victory = frame.text(
                    "战斗胜利|战斗得分|^挑战成功$|最高连击数|通关成功|战斗结算|虚空秘藏|战斗结束|关卡完成|通关奖励|教学完成|教学成功|练习完成|教学通关"
                )
                if victory and rotation.moves:
                    confirmed += 1
                    result = "确认到战斗结算"
                    if confirmed >= 2:
                        return f"{result}，共执行 {rotation.moves} 个动作"
                else:
                    confirmed = 0
            self.publish_scan(frame)
            if now - last_live > (13 if rotation.moves else 62):
                raise Interrupted("未见可操作的战斗 HUD 或明确结算，未判作胜利")
            self.delay(0.065)

    def check_day(self):
        if self.day != period("daily"):
            raise Interrupted("已过北京时间 04:00，请重新开始并核对当天历练值")

    @property
    def reached(self):
        return self.activity is not None and self.activity >= ACTIVITY_GOAL

    def check_activity(self):
        """Use the actual counter, even on a manual rerun or if local history says done."""
        self.check_day()
        if self.reached:
            return f"每日历练值已达 {ACTIVITY_GOAL}，保留剩余作战任务"
        if self.activity_issue:
            return self.activity_issue
        check = Mission("daily", self.conf)
        check.allow_claims = self.code == "daily" or "daily" in self.conf.enabled
        check.minimum_points = self.activity
        note = self.drive(check)
        if check.hits["unconfirmed"] or check.points is None:
            self.activity_issue = note
        else:
            self.activity = check.points
        return note

    def run_mission(self):
        self.check_day()
        if self.code == "daily":
            note = self.check_activity()
            if self.activity_issue:
                self.skipped[self.code] = note
            elif not self.reached:
                self.partial[self.code] = note
            return note
        if self.code in ACTIVITY_TASKS or (self.code == "practice" and self.in_queue):
            return self.run_to_goal()
        mission = Mission(self.code, self.conf)
        note = self.drive(mission)
        if self.code == "activity" and mission.points is not None and mission.points >= ACTIVITY_GOAL:
            self.activity = mission.points
            self.activity_issue = ""
        if mission.hits["unconfirmed"]:
            self.skipped[self.code] = note
        elif mission.hits["partial"]:
            self.partial[self.code] = note
        return note

    def run_to_goal(self):
        """Never reuse a below-target reading across two resource-consuming actions."""
        start_note = self.check_activity()
        if self.reached:
            self.reserved[self.code] = start_note
            return start_note
        if self.activity_issue:
            self.skipped[self.code] = start_note
            return start_note
        limit = {"adventure": self.conf.adventure_limit, "mirage": self.conf.rounds, "arena_lite": 3}.get(
            self.code, 1
        )
        bosses = set()
        for turn in range(1, limit + 1):
            self.check_day()
            before = self.activity
            mission = Mission(self.code, self.conf)
            mission.hits.update(bosses)
            note = self.drive(mission)
            if mission.hits["unconfirmed"]:
                self.skipped[self.code] = note
                return note
            # Free training from a queue is terminal and leaves the player on its result page.
            if self.code == "practice":
                return note
            if self.code == "adventure" and not mission.hits["ow_reward"]:
                return note
            if self.code == "arena_lite":
                bosses.update(k for k in ("boss1", "boss2", "boss3") if mission.hits[k])
                if not mission.hits["checkpoint"]:
                    return note
            if self.code == "mirage":
                note = f"虚境已完成 {turn} 场结算"
            if self.code == "adventure":
                note = f"本轮已确认 {turn} 单冒险委托奖励"
            self.log(note + "，回作战任务复核历练值", "running")
            review = self.check_activity()
            if self.activity_issue:
                self.skipped[self.code] = note + "。" + review
                return self.skipped[self.code]
            if self.reached:
                if turn < limit:
                    self.reserved[self.code] = review
                return note + "。" + review
            if self.code == "arena_lite" and len(bosses) == 3:
                return "三个首领均已检查"
            if self.activity == before and self.code in {"adventure", "arena_lite", "mirage"}:
                self.activity_issue = "历练值未增加，暂停后续作战，保留剩余次数"
                self.skipped[self.code] = note + "。" + self.activity_issue
                return self.skipped[self.code]
            if turn == limit:
                if self.code == "adventure" and limit < 5:
                    self.partial[self.code] = note
                return note + "。" + review
        raise ValueError("无效的单轮次数")

    def drive(self, mission: Mission):
        if mission.code in ("realm", "realm_open"):
            from .realm_run import realm_loop

            return realm_loop(self, mission)
        gate = Gate(80 if mission.code == "commission" else 45)
        start = last_progress = time.monotonic()
        auth_start = None
        auth_reported = False
        auth_frames = 0
        auth_kind = ""
        wait_info = ""
        obscured = 0.0
        starting_game = mission.code == "login"
        idle_limit = 120 if starting_game else self.conf.wait_seconds
        black_limit = 120 if starting_game else 10
        while True:
            try:
                self.switches.check()
                now = time.monotonic()
                if auth_start is not None and now - auth_start > 600:
                    raise Interrupted("等待登录超过 10 分钟")
                if auth_start is None and (now - start > 300 or now - last_progress > idle_limit):
                    raise Interrupted("画面超时，最后状态为" + (wait_info or "等待验证"))
                try:
                    f = self.read_frame()
                    obscured = 0.0
                except NotReady as exc:
                    gate.previous = None
                    auth_frames = 0
                    if (auth_start is not None or starting_game) and any(
                        hint in str(exc) for hint in ("不在前台", "最小化", "遮挡", "全黑")
                    ):
                        if not obscured:
                            self.controls.release()
                            self.log("登录期间暂不可见，已停止输入。切回游戏后自动核对画面")
                        obscured = now or 0.01
                        self.delay(0.5)
                        continue
                    if "遮挡" in str(exc):
                        if not obscured:
                            obscured = now
                            self.log("有悬浮窗遮挡，暂停输入并等待移开", "waiting")
                        if now - obscured < 6:
                            self.delay(0.3)
                            continue
                    if "全黑" in str(exc) and time.monotonic() - last_progress < black_limit:
                        self.delay(0.35)
                        continue
                    raise
                d = mission.decide(f)
                if d.tag == "auth_pending" and now - last_progress >= 5:
                    d = Step("login", "登录入口仍未变化，请在游戏内核对并完成登录", tag="manual")
                self.publish_scan(f, d, private=auth_start is not None)
                if (
                    d.op == "wait"
                    and now - last_progress > min(12, self.conf.wait_seconds * 0.65)
                    and not mission.outcome
                    and mission.hits["entry"]
                    and not TASKS[mission.code].combat
                ):
                    # Recover only with a confirmed return-to-bridge icon on a known subpage.
                    # Never mark a timed-out task complete or press a modal confirmation.
                    page = identify(f)
                    known = page.startswith(("冒险委托 · ", "开放世界 · ")) or page in {
                        "邮件",
                        "家园",
                        "家园 · 打工",
                        "家园 · 远征",
                        "作战凭证",
                        "作战任务",
                        "舰团",
                        "材料远征",
                        "出击菜单",
                        "拓境战幕",
                        "超弦空间",
                        "记忆战场",
                        "每周答题",
                    }
                    if known and not bridge(f) and f.icon("home|home_alt", (0, 0, 415, 160), 0.87):
                        d = Step("return", "未能核实结果，返回舰桥后跳过此项", tag="unconfirmed")
                if d.op == "login":
                    if auth_start is None:
                        self.controls.release()
                        auth_start = now
                        self.switches.login_until = now + 600
                        auth_reported = False
                        auth_frames = 0
                    auth_frames = auth_frames + 1 if auth_kind == d.tag else 1
                    auth_kind = d.tag
                    gate.previous = None
                    # Allow a cached session to finish loading. Never interact with a login challenge.
                    if (
                        not auth_reported
                        and auth_frames >= 2
                        and (d.tag != "channel" or now - auth_start >= 3)
                    ):
                        self.log(d.note, "login")
                        auth_reported = True
                    self.delay(1.1 if auth_reported else 0.45)
                    continue
                if auth_start is not None:
                    auth_frames = 0
                    if d.op == "wait" and not f.text("加载中|正在加载|正在连接服务器|登录成功"):
                        gate.previous = None
                        self.delay(0.4)
                        continue
                    # A single clear frame could be a flickering dialog. Keep the same notification
                    # and deadline until a fresh pair of consistent decisions confirms the transition.
                    if d.op not in ("wait", "stop") and (
                        gate.previous is None or not gate.previous.corroborates(d)
                    ):
                        gate.previous = d
                        self.delay(0.15)
                        continue
                    start += now - auth_start
                    last_progress = now
                    auth_start = None
                    self.switches.login_until = 0.0
                    self.log("登录提示已消失，重新识别", "running")
                if d.op == "stop":
                    if d.tag == "relogin":
                        self.log("任务中的登录状态发生变化，请在游戏内完成验证", "login")
                    raise Interrupted(d.note)
                if not gate.consider(d):
                    if d.op == "wait":
                        detail = d.note + " · " + identify(f)
                        if detail != wait_info:
                            wait_info = detail
                            self.log(detail, "waiting")
                    self.delay(0.27 if d.op == "wait" else 0.13)
                    continue
                if d.op == "done":
                    return d.note
                if d.op == "battle":
                    try:
                        result = self.battle(mission)
                    finally:
                        self.controls.release()
                    mission.rounds += 1
                    if mission.code != "mirage":
                        return result
                    self.log(result)
                    mission.outcome = "已确认一场虚境结算"
                    start = last_progress = time.monotonic()
                    continue
                wait_info = ""
                if d.op == "click":
                    if time.monotonic() - now > 1.45:
                        self.log("画面识别耗时过长，舍弃过期目标")
                        continue
                    self.check_day()
                    self.perform(d)
                mission.commit(d)
                self.log(d.note, "running")
                last_progress = time.monotonic()
                self.delay(d.settle if d.op == "click" else 0.08)
            except Paused:
                before = time.monotonic()
                self.resume()
                self.check_day()
                start += time.monotonic() - before
                gate.previous = None
                last_progress = time.monotonic()

    def run(self, plan):
        self.conf.validate_plan(plan)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        monitor = None
        try:
            if not plan:
                self.log("本轮没有需要执行的任务", "empty")
                return True
            if not admin():
                raise Interrupted("当前没有管理员权限，请从开始菜单启动管理员版助手")
            check_party = plan == ["realm"] and self.conf.realm_mode == REALM_CHECK
            if self.realm_here and plan != ["realm"]:
                raise Interrupted("仅允许单独执行当前乐土挑战")
            if self.realm_here or check_party:
                self.conf = replace(self.conf, launch=False)
            if check_party:
                self.log("核对减负出战位 · 不登录、不换人、不开战", "starting")
            elif self.realm_here:
                self.log("仅运行当前乐土深层序列 · " + self.conf.realm_mode + " · 不登录、不重开", "starting")
            self.records = load_records(self.directory)
            monitor = threading.Thread(target=self.switches.monitor, daemon=True)
            monitor.start()
            self.log("正在连接崩坏3，至少 5 秒后操作。F7 悬浮显示，F8 暂停或继续，F9 停止", "starting")
            earliest = time.monotonic() + 5
            self.connect()
            if self.bound is not None:
                self.bound(self.window)
            engine()
            self.delay(max(0, earliest - time.monotonic()))
            with Camera(self.window, method=self.conf.capture) as cam:
                self.camera = cam
                self.controls = Controls(self.window, cam.bounds, self.switches.check)
                self.log(f"已绑定崩坏3 · {cam.w} × {cam.h} · {self.conf.layout}")
                if not check_party and not self.realm_here:
                    self.enter_if_needed(plan[0])
                self.in_queue = len(plan) > 1
                for self.code in plan:
                    self.log("开始", "running")
                    note = self.run_mission()
                    self.controls.release()
                    self.check_day()
                    if self.code in self.reserved:
                        self.log(note, "reserved")
                        continue
                    if self.code in self.partial:
                        self.log(note, "partial")
                        continue
                    if self.code in self.skipped:
                        self.log(note, "skipped")
                        continue
                    self.results[self.code] = note
                    if TASKS[self.code].interval != "always":
                        self.records[self.code] = period(self.code)
                        save_json(self.directory / "completed.json", self.records)
                    self.log(note, "done")
                self.code = ""
                self.log(
                    f"本轮结束，已核验 {len(self.results)} 项，达标留存 {len(self.reserved)} 项，"
                    f"可继续 {len(self.partial)} 项，跳过 {len(self.skipped)} 项。保留游戏登录状态",
                    "complete",
                )
                return not self.skipped
        except (Interrupted, Paused, ValueError, OSError) as exc:
            msg = str(exc) or "在启动或恢复过程中暂停，已安全停止"
            self.log(msg, "stopped" if isinstance(exc, (Paused, Stopped)) else "error")
            return False
        finally:
            self.switches.finished.set()
            if self.controls:
                self.controls.release()
            if monitor:
                monitor.join(timeout=0.25)
