# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Windows desktop panel. Worker threads own game I/O. The main thread owns Qt widgets."""

from __future__ import annotations

import os
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QStackedWidget,
    QWidget,
)

from . import VERSION
from .config import (
    ACTIVITY_GOAL,
    ACTIVITY_TASKS,
    MIRAGE_TYPES,
    REALM_AUTO,
    REALM_CHECK,
    REALM_NEW,
    REALM_TAKEOVER,
    TASKS,
    TEAM_POS,
    Config,
    load_records,
    period,
)
from .hud import GameHud, Preview
from .lock import single_instance
from .paths import DATA, RES
from .run import Runner, Switches
from .startup import admin, detect_game
from .ui_kit import button, layout, line, row, scroller, style, text, vector
from .ui_pages import AdventurePage, Combat, Guild, History, RealmPage, Settings
from .ui_queue import VERIFIED, Queue

NAV = [
    ("queue", "一条龙", "每日历练值达到 600 后停止作战，04:00 刷新"),
    ("ship", "舰团委托", "设置材料提交方式和游戏金币补货规则"),
    ("team", "编队与战斗", "为已有预设配置动作循环，再按玩法指定方案"),
    ("realm", "往世乐土", "从舰桥自动进入深层序列，优先继续已有挑战"),
    ("spark", "历练与委托", "设置开放世界冒险委托，达到每日目标就停"),
    ("options", "游戏设置", "配置自动登录、悬浮球、画面识别和战斗按键"),
    ("time", "运行记录", "查看每一步操作和未完成的原因"),
]


def question(parent, title, message, go="确定", back="取消"):
    box = QMessageBox(parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(title)
    box.setText(message)
    accept = box.addButton(go, QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton(back, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() is accept


def start_instructions(plan, config=None):
    if plan == ["realm_open"]:
        return "自动进入出击 → 挑战 → 往世乐土 → 深层序列。停在关卡、准备或已有进度界面，不继续挑战、不开战。"
    if plan == ["realm"]:
        if config is not None and config.realm_mode == REALM_CHECK:
            return "请保留乐土减负战斗准备或当前选角页。助手只核对现有出战位，不登录、不换人、不开战。"
        if config is not None and config.realm_mode == REALM_TAKEOVER:
            return "只接管已在进行的深层序列，按策略选刻印和战斗。"
        return "助手会从舰桥自动进入往世乐土的深层序列。已在关内时从当前层继续。结算时停止，不进入浅层序列。"
    if plan == ["assist"]:
        return "先手动进入战斗，确认可以控制角色。助手只接管关内按键。"
    if plan == ["sortie"]:
        return "请先选好关卡并停在战斗准备页。助手会按所选方案开战，结算后停止。"
    if plan == ["prepare"]:
        return "请先停在编队或战斗准备页。助手会选用已有预设，停在开战按钮前。"
    if plan == ["practice"]:
        return "从舰桥进入战术课堂，使用已通关的基础教学 1。仅在核实试用与 0 体力后开战。"
    return "已有登录状态时自动进入舰桥。需要扫码或验证时等待你登录，切回游戏后继续。"


def launch_summary(c):
    if not c.launch:
        return "已关闭自动启动，请先打开崩坏3并切到游戏。"
    if not c.game_exe:
        return "未检测到唯一客户端。请先打开游戏，或在「游戏设置」选择 BH3.exe。"
    return "优先连接已运行的崩坏3。未运行时将启动下方程序，请确认路径可信。\n" + c.game_exe


def plan_details(c, plan):
    costs = []
    if "daily" in plan or ACTIVITY_TASKS.intersection(plan):
        costs.append(
            f"每日历练值达到 {ACTIVITY_GOAL} 后停止作战、远征派遣和冒险委托。已选的家园打工、舰团和领奖照常。"
        )
        if "daily" not in c.enabled and "daily" not in plan:
            costs.append("未勾选作战任务。有待领奖励时将暂缓消耗。")
        elif ACTIVITY_TASKS.intersection(plan):
            costs.append("先逐项领作战奖励，每次减负或作战后复核历练值。")
    for code in plan:
        task = TASKS[code]
        if task.cost:
            costs.append(f"• {task.title}   {c.describe_cost(code)}")
        if code == "realm" and c.realm_mode == REALM_CHECK:
            costs.append("• 核对出战位 · " + c.realm_expected + "。仅确认匹配的 1 号位，回到减负准备页即停。")
            continue
        if task.combat:
            team = c.teams[c.selection[code]]
            pos = TEAM_POS[team.position]
            extra = pos + (" · " + team.expected if team.expected else "")
            if code == "realm":
                extra = (
                    c.realm_mode
                    + (" · " + c.realm_expected if c.realm_mode in (REALM_AUTO, REALM_NEW) else "")
                    + " · "
                    + str(c.realm_minutes)
                    + " 分钟"
                )
                if c.realm_shop:
                    shopping = "购买和升级刻印" if c.realm_upgrade else "购买刻印"
                    costs.append(f"关内商店会用本局银币{shopping}，逐笔核对余额。不使用水晶或账号金币。")
                if c.realm_mode in (REALM_AUTO, REALM_NEW):
                    saved = (
                        "优先续打，有进度时沿用原角色。"
                        if c.realm_mode == REALM_AUTO
                        else "遇到已有进度即停。"
                    )
                    buffs = (
                        "自动选择并保存 15 + 15 增益，取消冲突的 5 或 10。"
                        if c.realm_auto_buff
                        else "保留手动增益。"
                    )
                    costs.append(
                        saved
                        + "新开局会自动选择并核对出战角色，沿用当前难度和支援。"
                        + buffs
                        + "优先减负战斗，不可用时使用普通战斗。开战会改变正式挑战进度。"
                    )
            if code == "assist":
                extra = "已进场角色"
            if code == "practice":
                extra = "试用 " + c.lesson
            if code == "mirage":
                extra += f" · {MIRAGE_TYPES[c.mirage_type]}第 {c.floor} 层，最多 {c.rounds} 轮"
            style_name = "孑遗千星专用循环" if code == "realm" and c.realm_vita else team.style
            costs.append(f"• {task.title}   {team.name} · {extra} · {style_name}")
    if "commission" in plan and c.first_commission and c.refill and c.refill_max:
        costs.append("金币不限额。例：最大购买 99 个崩坏碎片会扣 693,000 游戏金币。")
    return "\n".join(costs)


class Confirm(QDialog):
    def __init__(self, parent, config, plan, single=False):
        super().__init__(parent)
        self.setWindowTitle("确认本轮任务")
        self.setMinimumWidth(516)
        self.resize(552, min(590, max(390, parent.height() - 45)))
        self.setStyleSheet("QDialog{background:white}")
        body = layout(self, margin=21, gap=14)
        body.addLayout(
            row(
                text("确认本轮任务", "h2"),
                text(f"{len(plan)} 项", "pill"),
                None,
                text("单项重跑" if single else "按队列执行", "caption"),
            )
        )
        view, info = scroller()
        body.addWidget(view, 1)
        if plan != ["realm"] or config.realm_mode != REALM_CHECK:
            info.addWidget(text(launch_summary(config), "body", True))
        info.addWidget(text(start_instructions(plan, config), "notice", True))
        info.addWidget(text("  →  ".join(TASKS[k].title for k in plan), "body", True))
        if single:
            info.addWidget(text("单项运行忽略今天的完成记录。", "small", True))
        if details := plan_details(config, plan):
            info.addWidget(text(details, "warning", True))
        if any(k not in VERIFIED for k in plan):
            info.addWidget(
                text("包含尚未完整实测的项目。看不清界面或遇到未知确认时，请检查运行记录。", "small", True)
            )
        info.addWidget(
            text(
                "第三方自动操作可能违反游戏规则，存在账号风险。请保持前台无遮挡，自动操作时请勿使用键鼠。F7 切换悬浮球，F8 暂停，F9 停止。",
                "small",
                True,
            )
        )
        info.addStretch()
        close = button("取消")
        self.go = button("确认并开始", "play", "primary")
        for control in (close, self.go):
            control.setAutoDefault(False)
        close.clicked.connect(self.reject)
        self.go.clicked.connect(self.accept)
        body.addWidget(line())
        body.addLayout(row(text("确认后连接游戏，至少 5 秒后操作", "caption"), None, close, self.go))


class Work(QThread):
    message = Signal(str, str, str)
    bound = Signal(object)
    scanned = Signal(object)

    def __init__(self, config, plan, directory, mode="run", parent=None):
        super().__init__(parent)
        self.config = deepcopy(config)
        self.plan = list(plan)
        self.directory = directory
        self.mode = mode
        self.flags = Switches()
        self.success = False
        self.problem = ""
        self.diagnostic = ""
        self.skipped = {}

    def run(self):
        try:
            with single_instance():
                if self.mode == "check":
                    from .selftest import check

                    self.diagnostic = check()
                    self.success = True
                    return
                if self.mode == "probe":
                    from .inspect import concise, probe

                    if not self.flags.stop.wait(4):
                        self.diagnostic = concise(
                            probe(self.config.capture, conf=self.config, records=load_records(self.directory))
                        )
                        self.success = True
                    return
                runner = Runner(self.config, self.flags, self.message.emit, directory=self.directory)
                runner.realm_here = self.mode == "realm_here"
                runner.bound = self.bound.emit
                runner.scanned = self.scanned.emit
                self.success = runner.run(self.plan)
                self.skipped = runner.skipped.copy()
        except Exception as e:  # noqa: BLE001 - propagate all worker failures to the main window
            self.problem = str(e) or type(e).__name__
            self.message.emit("", "error", "操作停止 · " + self.problem)
        finally:
            self.flags.finished.set()


class Window(QMainWindow):
    def __init__(self, c: Config, records: dict, *, directory=DATA, preview=False):
        super().__init__()
        self.folder = directory
        self.saved = deepcopy(c)
        self.preview = preview
        self.worker = None
        self.hud = None
        self.modified = False
        self.privileged = False if preview else admin()
        self.setWindowTitle("崩坏3一条龙")
        self.setWindowIcon(QIcon(str(RES / "mark.ico")))
        self.setMinimumSize(990, 590)
        self.resize(1180, 780)
        root = style(QWidget(), "root")
        self.setCentralWidget(root)
        frame = layout(root, horizontal=True, gap=0)
        rail = style(QFrame(), "rail")
        rail.setFixedWidth(187)
        nav = layout(rail, margin=(13, 20, 13, 16), gap=6)
        logo = text("")
        logo.setPixmap(self.windowIcon().pixmap(QSize(36, 36)))
        brand = layout(gap=0)
        brand.addWidget(text("崩坏3一条龙", "brand"))
        brand.addWidget(text(f"PC 版   /   v{VERSION}", "railSmall"))
        nav.addLayout(row(logo, brand, None, gap=8))
        nav.addSpacing(15)
        nav.addWidget(text("工作台", "railTitle"))
        self.nav = QButtonGroup(self)
        for i, (icon, label, _) in enumerate(NAV):
            if icon == "options":
                nav.addSpacing(15)
                nav.addWidget(text("工具", "railTitle"))
            b = button("  " + label, icon, "nav", "#c8d9f6")
            b.setIconSize(QSize(19, 19))
            b.setMinimumHeight(39)
            b.setCheckable(True)
            self.nav.addButton(b, i)
            nav.addWidget(b)
        nav.addStretch()
        caption = "离线预览" if preview else "管理权限已开启" if self.privileged else "普通权限 · 只读"
        privilege = button(caption, "shield", "admin", "#c2dcff")
        privilege.setEnabled(False)
        privilege.setCursor(Qt.CursorShape.ArrowCursor)
        nav.addWidget(privilege)
        nav.addSpacing(10)
        nav.addWidget(line())
        nav.addSpacing(6)
        for key, meaning in (("F7", "切换悬浮球"), ("F8", "暂停 / 继续"), ("F9", "停止运行")):
            shortcut = row(text(key, "key"), text(meaning, "railSmall"), None)
            shortcut.setContentsMargins(9, 0, 0, 0)
            nav.addLayout(shortcut)
        frame.addWidget(rail)
        content = layout(margin=(24, 20, 21, 20), gap=18)
        self.title = text("", "h1")
        self.subtitle = text("", "small")
        title = layout(gap=3)
        title.addWidget(self.title)
        title.addWidget(self.subtitle)
        self.flag = text("", "ok")
        self.detect = button("只读识别", "eye")
        self.save_btn = button("保存设置", "save")
        self.detect.clicked.connect(self.probe)
        self.save_btn.clicked.connect(self.save)
        content.addLayout(row(title, None, self.flag, self.detect, self.save_btn))
        self.stack = QStackedWidget()
        self.queue = Queue(c, records)
        self.guild = Guild(c)
        self.combat = Combat(c)
        self.realm = RealmPage(c)
        if not preview:
            self.realm.load_buff_record(self.folder)
        self.adventure = AdventurePage(c)
        self.adventure.run.clicked.connect(lambda: self.start_one("adventure"))
        self.adventure.check.clicked.connect(lambda: self.start_one("daily"))
        for i in range(self.combat.editors.count()):
            self.combat.editors.widget(i).name.textChanged.connect(
                lambda name, i=i: self.realm.scheme.setItemText(i, Combat.display_name(i, name))
            )
        self.realm.open_stage.clicked.connect(lambda: self.start_one("realm_open"))
        self.realm.run.clicked.connect(lambda: self.start_one("realm"))
        self.realm.claim.clicked.connect(lambda: self.start_one("realm_reward"))
        self.settings = Settings(c)
        self.history = History(directory)
        for page in (
            self.queue,
            self.guild,
            self.combat,
            self.realm,
            self.adventure,
            self.settings,
            self.history,
        ):
            self.stack.addWidget(page)
        content.addWidget(self.stack, 1)
        frame.addLayout(content, 1)
        self.nav.idClicked.connect(self.navigate)
        self.navigate(0)
        self.queue.go_history.connect(lambda: self.navigate(self.stack.indexOf(self.history)))
        self.queue.run_one.connect(self.start_one)
        self.queue.changed.connect(self.mark)
        self.queue.start.clicked.connect(lambda: self.begin())
        self.queue.pause.clicked.connect(self.pause)
        self.queue.stop.clicked.connect(self.stop)
        self.guild.run.clicked.connect(lambda: self.start_one("commission"))
        self.settings.diagnose.clicked.connect(self.probe)
        self.settings.verify.clicked.connect(self.offline_check)
        for page in [self.settings, self.combat, self.guild, self.realm, self.adventure]:
            for cls, sig in (
                (QCheckBox, "toggled"),
                (QComboBox, "currentIndexChanged"),
                (QLineEdit, "textChanged"),
                (QSpinBox, "valueChanged"),
                (QPlainTextEdit, "textChanged"),
            ):
                for child in page.findChildren(cls):
                    getattr(child, sig).connect(self.mark)
        for switch in (self.guild.first, self.guild.refill, self.guild.maximum):
            switch.toggled.connect(self.update_hints)
        for ctrl in (self.adventure.world, self.adventure.reward):
            ctrl.currentIndexChanged.connect(self.update_hints)
        self.adventure.accept.toggled.connect(self.update_hints)
        self.adventure.limit.valueChanged.connect(self.update_hints)
        self.last_period = period("daily")
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(30000)
        self.refresh_timer.timeout.connect(self.check_period)
        self.refresh_timer.start()

    def check_period(self):
        if self.worker or self.last_period == period("daily"):
            return
        self.last_period = period("daily")
        self.queue.states.clear()
        self.queue.refresh()

    def update_hints(self):
        c = deepcopy(self.saved)
        self.guild.apply(c)
        self.adventure.apply(c)
        self.queue.load_hints(c)

    def navigate(self, i):
        self.nav.button(i).setChecked(True)
        self.title.setText(NAV[i][1])
        self.subtitle.setText(NAV[i][2])
        self.stack.setCurrentIndex(i)
        for j, (name, _, _) in enumerate(NAV):
            self.nav.button(j).setIcon(vector(name, "#ffffff" if i == j else "#baceea", 19))
        if self.stack.currentWidget() == self.history:
            self.history.list_files()

    def mark(self):
        self.modified = True
        self.flag.setText("未保存")

    def value(self):
        c = deepcopy(self.saved)
        for page in (self.queue, self.guild, self.combat, self.realm, self.adventure, self.settings):
            page.apply(c)
        c.validate()
        return c

    def save(self):
        try:
            c = self.value()
            if not self.preview:
                c.save(self.folder)
            self.saved = c
            self.queue.load_hints(c)
            self.modified = False
            self.flag.setText("已保存")
            return True
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "请检查设置", str(e))
            return False

    def start_one(self, code):
        self.begin(code)

    def begin(self, only=None):
        if self.preview or self.worker:
            return
        try:
            c = self.value()
            self.queue.records = load_records(self.folder)
            plan = [only] if only else c.plan(self.queue.records)
            c.validate_plan(plan)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "请检查任务设置", str(e))
            return
        if not plan:
            self.queue.refresh()
            QMessageBox.information(
                self, "没有待执行项", "本周期已核验已选任务，或尚未选择任务。右侧三角可单独重跑一项。"
            )
            return
        if not self.privileged:
            QMessageBox.warning(self, "需要管理权限", "当前仅可设置和自检，请从开始菜单启动管理员版助手。")
            return
        if Confirm(self, c, plan, bool(only)).exec() != QDialog.DialogCode.Accepted:
            return
        if not self.save():
            return
        self.start_work(c, plan, "run")

    def probe(self):
        if self.preview or self.worker:
            return
        if not question(
            self,
            "只读识别",
            "点击后请切到崩坏3。4 秒后只读取游戏画面一次，不会发送操作或保存截图。",
            "开始识别",
        ):
            return
        c = deepcopy(self.saved)
        self.settings.apply(c)
        self.start_work(c, [], "probe")

    def offline_check(self):
        if not self.worker and not self.preview:
            self.start_work(self.saved, [], "check")

    def start_work(self, c, plan, mode):
        self.worker = Work(c, plan, self.folder, mode, self)
        self.worker.message.connect(self.report)
        self.worker.finished.connect(self.finish)
        self.controls_enabled(False)
        if mode == "run":
            self.hud = GameHud(self, c, plan, self.worker.flags)
            self.worker.bound.connect(self.hud.bind, Qt.ConnectionType.QueuedConnection)
            self.worker.scanned.connect(self.hud.scanned, Qt.ConnectionType.QueuedConnection)
            self.navigate(0)
            self.queue.set_filter("全部")
            self.queue.set_busy(True, plan)
            self.history.choices.setCurrentIndex(0)
        else:
            self.queue.start.setEnabled(False)
        if mode != "check":
            self.showMinimized()
        else:
            self.flag.setText("自检中")
        self.worker.start()

    def controls_enabled(self, value):
        for widget in (
            self.guild,
            self.combat,
            self.realm,
            self.adventure,
            self.settings,
            self.save_btn,
            self.detect,
        ):
            widget.setEnabled(value)

    def report(self, code, status, message):
        if self.hud is not None:
            self.hud.report(code, status, message)
        self.history.add(message)
        self.queue.event_line(code, status, message)

    def pause(self):
        if self.worker:
            self.worker.flags.toggle()
            if not self.worker.flags.pause.is_set():
                self.showMinimized()

    def stop(self):
        if self.worker:
            self.worker.flags.stop.set()
            self.queue.pause.setEnabled(False)
            self.queue.stop.setEnabled(False)
            self.queue.note.setText("正在释放按键")

    def finish(self):
        worker = self.worker
        if worker is None:
            return
        if self.hud is not None:
            self.hud.finish()
            self.hud = None
        self.worker = None
        self.controls_enabled(True)
        opened = (
            (
                worker.plan == ["realm_open"]
                or (worker.plan == ["realm"] and worker.config.realm_mode == REALM_CHECK)
            )
            and worker.success
            and not worker.problem
        )
        if opened:
            # The level screen is the requested result. Don't cover it with our control panel.
            self.navigate(self.stack.indexOf(self.realm))
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()
        if worker.mode in ("probe", "check"):
            self.queue.refresh()
            operation = "只读识别" if worker.mode == "probe" else "离线自检"
            self.flag.setText("未保存" if self.modified else "")
            if worker.diagnostic:
                self.report("", "", f"{datetime.now():%H:%M:%S}  {operation}  " + worker.diagnostic)
                QMessageBox.information(self, operation + "结果", worker.diagnostic)
        else:
            try:
                self.queue.records = load_records(self.folder)
            except (ValueError, OSError) as exc:
                worker.problem = str(exc)
            self.queue.set_busy(False)
            if "realm" in worker.plan:
                self.realm.load_buff_record(self.folder)
            self.history.list_files()
            if worker.success:
                self.flag.setText("已打开乐土" if opened else "本轮完成")
            else:
                self.flag.setText("有跳过项" if worker.skipped and not worker.problem else "已停止")
        if worker.problem:
            QMessageBox.warning(self, "操作停止", worker.problem)
        worker.deleteLater()

    def closeEvent(self, e):
        if self.worker:
            e.ignore()
            if question(
                self,
                "正在运行",
                "任务尚未结束。是否停止操作并释放按键？停止后可关闭面板。",
                "停止",
                "继续运行",
            ):
                self.stop()
            else:
                self.showMinimized()
            return
        if self.modified and not self.preview:
            box = QMessageBox(self)
            box.setWindowTitle("关闭面板")
            box.setText("有尚未保存的设置。")
            keep = box.addButton("保存并关闭", QMessageBox.ButtonRole.AcceptRole)
            discard = box.addButton("放弃更改", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton("返回", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is not discard and (clicked is not keep or not self.save()):
                e.ignore()
                return
        e.accept()


def setup_app():
    app = QApplication.instance() or QApplication(["崩坏3一条龙"])
    if app.platformName() == "offscreen":
        from PySide6.QtGui import QFontDatabase

        fonts = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Fonts"
        for file in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "seguisb.ttf"):
            if (fonts / file).exists():
                QFontDatabase.addApplicationFont(str(fonts / file))
    app.setOrganizationName("BH3OneDragon")
    app.setApplicationName("崩坏3一条龙")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet((RES / "theme.qss").read_text("utf8").replace("__RES__", RES.as_posix()))
    app.setWindowIcon(QIcon(str(RES / "mark.ico")))
    return app


def render(win, target):
    if target.suffix.lower() != ".png":
        raise ValueError("界面预览请指定 PNG 文件")
    target.parent.mkdir(parents=True, exist_ok=True)

    def save(widget, suffix=""):
        QApplication.processEvents()
        out = target.with_stem(target.stem + suffix)
        if not widget.grab().save(str(out)):
            raise OSError("界面预览保存失败")

    win.show()
    for i in range(len(NAV)):
        win.navigate(i)
        save(win, "" if i == 0 else f"-{i}")
    win.navigate(0)
    dialog = Confirm(win, win.saved, win.queue.selected())
    dialog.show()
    save(dialog, "-confirm")
    dialog.close()
    win.resize(1000, 610)
    save(win, "-compact")
    preview = Preview("识别详情", gallery=True)
    preview.resize(580, preview.height())
    save(preview, "-hud")
    preview.close()
    win.close()


def run_current_realm(*, takeover=False):
    """Explicit one-run command. No login, game launch, UI settings writes or automatic restart."""
    config = Config.load()
    config.launch = False
    config.realm_mode = REALM_TAKEOVER if takeover else REALM_NEW
    config.validate_plan(["realm"])
    app = setup_app()
    app.setQuitOnLastWindowClosed(False)
    owner = QWidget()
    worker = Work(config, ["realm"], DATA, "realm_here", owner)
    hud = GameHud(owner, config, worker.plan, worker.flags)
    worker.message.connect(hud.report, Qt.ConnectionType.QueuedConnection)
    worker.bound.connect(hud.bind, Qt.ConnectionType.QueuedConnection)
    worker.scanned.connect(hud.scanned, Qt.ConnectionType.QueuedConnection)
    worker.finished.connect(app.quit, Qt.ConnectionType.QueuedConnection)
    worker.start()
    try:
        app.exec()
    finally:
        worker.flags.stop.set()
        worker.wait()
        hud.finish()
    if worker.problem:
        raise RuntimeError(worker.problem)
    return 0 if worker.success else 2


def show(target: Path | None = None):
    if target:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    try:
        conf = Config.load()
        records = load_records()
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        if target:
            raise
        app = setup_app()
        QMessageBox.critical(
            None,
            "设置或进度读取失败",
            f"已保留原文件。请检查 {DATA} 下的 settings.json 和 completed.json。\n{exc}",
        )
        return 1
    if not target and conf.launch and not conf.game_exe:
        conf.game_exe = detect_game()
    app = setup_app()
    win = Window(conf, records, preview=bool(target))
    if target:
        render(win, target)
        return 0
    available = app.primaryScreen().availableGeometry()
    win.resize(min(win.width(), available.width() - 24), min(win.height(), available.height() - 48))
    win.show()
    return app.exec()
