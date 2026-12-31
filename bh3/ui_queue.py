# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Task ordering, filters and the session status panel."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QPlainTextEdit, QWidget

from .config import ACTIVITY_TASKS, PRESETS, REALM_CHECK, TASKS, already_done, period
from .ui_kit import (
    BLUE,
    Meter,
    TaskRow,
    button,
    card,
    checkbox,
    combo,
    layout,
    line,
    row,
    scroller,
    style,
    text,
    vector,
)

VERIFIED = {
    "login",
    "mail",
    "coins",
    "jobs",
    "exp_collect",
    "materials",
    "armada_pool",
    "commission",
    "armada_week",
    "activity",
    "pass",
}
PARTIAL = {"practice", "assist", "realm"}
STATUSES = {
    "done": ("已核验", "ok"),
    "reserved": ("达标留存", "ok"),
    "partial": ("可继续", "accent"),
    "paused": ("已暂停", "warn"),
    "skipped": ("已跳过", "warn"),
    "error": ("需检查", "bad"),
    "stopped": ("已停止", "warn"),
    "waiting": ("识别中", "accent"),
    "running": ("进行中", "accent"),
    "login": ("待登录", "warn"),
}


class Queue(QWidget):
    run_one = Signal(str)
    changed = Signal()
    go_history = Signal()

    def __init__(self, c, records):
        super().__init__()
        self.order = c.order.copy()
        self.records = records
        self.filter = "全部"
        self.states = {}
        self.active_plan = []
        self.busy = False
        self.items = {}
        main = layout(self, horizontal=True, gap=16)
        left, box = card(margin=(1, 15, 1, 10), gap=9)
        header = layout(margin=(15, 0, 14, 0), gap=10)
        self.count = text("", "pill")
        self.preset = combo(["快速选择方案", *PRESETS], width=155)
        self.preset.activated.connect(self.select_preset)
        header.addLayout(row(text("任务队列", "h2"), self.count, None, self.preset))
        self.filters = QButtonGroup(self)
        chips = layout(horizontal=True, gap=1)
        for label in ("全部", "日常", "家园", "舰团", "周常", "出击", "已选"):
            choice = button(label, kind="chip")
            choice.setCheckable(True)
            choice.setChecked(label == self.filter)
            choice.setFixedHeight(31)
            self.filters.addButton(choice)
            chips.addWidget(choice)
        self.filters.buttonClicked.connect(lambda b: self.set_filter(b.text()))
        chips.addStretch()
        header.addLayout(chips)
        box.addLayout(header)
        box.addWidget(line())
        self.scroll, self.tasks = scroller()
        self.tasks.setSpacing(0)
        self.tasks.setContentsMargins(0, 0, 0, 0)
        self.tasks.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setObjectName("tasks")
        for code in self.order:
            item = TaskRow(TASKS[code], code in c.enabled)
            self.items[code] = item
            self.tasks.addWidget(item)
            item.toggle.toggled.connect(self.toggled)
            item.up.clicked.connect(lambda checked=False, k=code: self.move(k, -1))
            item.down.clicked.connect(lambda checked=False, k=code: self.move(k, 1))
            item.play.clicked.connect(lambda checked=False, k=code: self.run_one.emit(k))
        self.empty = text("还没有选中任务。请回到「全部」或选择快捷方案。", "small", True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(110)
        self.tasks.addWidget(self.empty)
        box.addWidget(self.scroll, 1)
        foot = row(
            text("悬停查看说明，右侧三角可单独运行", "caption"), None, text(f"共 {len(TASKS)} 项", "caption")
        )
        foot.setContentsMargins(15, 0, 15, 0)
        box.addLayout(foot)
        main.addWidget(left, 1)
        self.left = left
        side = layout(gap=14)
        top, status = card(margin=17, gap=12)
        top.setFixedWidth(303)
        self.day = text("", "caption")
        status.addLayout(row(text("执行进度", "h2"), None, self.day))
        self.meter = Meter()
        self.progress = text("", "number")
        self.note = text("", "small", True)
        detail = layout(gap=4)
        detail.addWidget(self.progress)
        detail.addWidget(self.note)
        block = row(self.meter, detail, gap=15)
        block.setStretch(1, 1)
        status.addLayout(block)
        self.skip = checkbox("跳过本周期已核验的任务", c.skip)
        status.addWidget(self.skip)
        self.skip.toggled.connect(self.toggled)
        self.start = button("开始一条龙", "play", "primary")
        self.start.setMinimumHeight(44)
        status.addWidget(self.start)
        self.pause = button("暂停  F8", "pause")
        self.stop = button("停止  F9", "stop", "danger", "#b6333c")
        self.running_bar = QWidget()
        bar = layout(self.running_bar, horizontal=True)
        bar.addWidget(self.pause, 1)
        bar.addWidget(self.stop, 1)
        self.running_bar.hide()
        status.addWidget(self.running_bar)
        side.addWidget(top)
        recent, logs = card(margin=16, gap=11)
        recent.setFixedWidth(303)
        self.full = button("全部记录", "next", "link")
        self.full.clicked.connect(self.go_history.emit)
        logs.addLayout(row(text("运行动态", "h2"), None, self.full))
        logs.addWidget(line())
        self.tail = style(QPlainTextEdit(), "tail")
        self.tail.setMinimumHeight(44)
        self.tail.setReadOnly(True)
        self.tail.setMaximumBlockCount(80)
        logs.addWidget(self.tail, 1)
        side.addWidget(recent, 1)
        main.addLayout(side)
        self.load_hints(c)
        self.refresh()

    def load_hints(self, c):
        tip = "确认任务后自动连接或启动崩坏3。" if c.launch else "自动启动已关闭，请先打开崩坏3。"
        self.tail.setPlaceholderText(
            f"队列尚未启动。\n\n{tip}已有登录状态时自动进入，需要你登录时会暂停。\n\nF7 切换游戏内悬浮球。请保持游戏在前台且无遮挡。"
        )
        for code, item in self.items.items():
            t = TASKS[code]
            support = "已实测" if code in VERIFIED else "分段实测" if code in PARTIAL else "待实测"
            desc = c.describe_cost(code) if code == "commission" else t.desc
            if code in ACTIVITY_TASKS:
                desc = "600 即停 · " + desc
            if code == "realm":
                desc = (
                    "核对减负出战位，开战前停止。"
                    if c.realm_mode == REALM_CHECK
                    else c.realm_mode + " · 深层序列 · 新开局优先减负战斗。"
                )
            detail = f"{t.section} · {support}\n{desc}"
            if t.cost and code != "commission":
                detail += "\n" + c.describe_cost(code)
            if t.combat:
                team = c.teams[c.selection[code]]
                strategy = "孑遗千星专用循环" if code == "realm" and c.realm_vita else team.style
                detail += f"\n{team.name} · {strategy}"
            item.summary.setText(desc)
            item.summary.setToolTip(detail)
            item.title.setToolTip(detail)
            item.play.setToolTip("单独运行" + t.title + "，忽略本期记录\n" + detail)

    def selected(self):
        return [k for k in self.order if self.items[k].toggle.isChecked()]

    def visible_order(self):
        return [
            k
            for k in self.order
            if self.filter == "全部"
            or TASKS[k].section == self.filter
            or self.filter == "已选"
            and self.items[k].toggle.isChecked()
        ]

    def set_filter(self, label):
        self.filter = label
        for b in self.filters.buttons():
            b.setChecked(b.text() == label)
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def select_preset(self, index):
        name = self.preset.itemText(index)
        self.preset.setCurrentIndex(0)
        if name not in PRESETS:
            return
        selection = PRESETS[name]
        for code, item in self.items.items():
            item.toggle.blockSignals(True)
            item.toggle.setChecked(code in selection)
            item.toggle.blockSignals(False)
        self.set_filter("已选" if selection else "全部")
        self.changed.emit()

    def toggled(self):
        self.refresh()
        self.changed.emit()

    def move(self, code, offset):
        visible = self.visible_order()
        i = visible.index(code) + offset
        if not 0 <= i < len(visible):
            return
        a, b = self.order.index(code), self.order.index(visible[i])
        self.order[a], self.order[b] = self.order[b], self.order[a]
        for i, k in enumerate(self.order):
            self.tasks.insertWidget(i, self.items[k])
        self.toggled()
        self.scroll.ensureWidgetVisible(self.items[code], 0, 4)

    def refresh(self):
        selected = self.selected()
        visible = self.visible_order()
        self.empty.setVisible(not visible)
        self.count.setText(f"已选 {len(selected)}")
        for code, item in self.items.items():
            item.setVisible(code in visible)
            item.up.setEnabled(bool(visible) and code != visible[0])
            item.down.setEnabled(bool(visible) and code != visible[-1])
            if code in self.states:
                label, tone = STATUSES[self.states[code]]
            elif already_done(code, self.records):
                label, tone = "已核验", "ok"
            elif code == "practice" or code == "assist":
                label, tone = "分段实测", "accent"
            elif code not in VERIFIED:
                label, tone = "待实测", "warn"
            elif code in selected:
                label, tone = "待执行", "accent"
            else:
                label, tone = "未启用", "neutral"
            if item.badge.text() != label:
                item.status(label, tone)
        total = len(selected)
        checked = sum(already_done(k, self.records) for k in selected)
        pending = total - checked if self.skip.isChecked() else total
        self.day.setText(period("daily").replace("-", " / "))
        if self.busy:
            current = sum(
                self.states.get(k) in {"done", "reserved", "skipped", "partial"} for k in self.active_plan
            )
            self.meter.set(current, len(self.active_plan))
            self.progress.setText(f"{current} / {len(self.active_plan)}")
        else:
            self.meter.set(checked, total)
            self.progress.setText(f"{checked} / {total}")
            self.note.setText(f"本期已核验，待执行 {pending} 项" if total else "请先选择要执行的任务")
            saved = sum(self.states.get(k) == "reserved" for k in selected)
            if saved:
                self.note.setText(f"今日已达 600，留存 {saved} 项")
            self.start.setEnabled(pending > 0)
            self.start.setText(
                f"开始一条龙    ·    {pending} 项" if pending else "本期已核验" if total else "未选择任务"
            )
            if saved and pending == saved:
                self.start.setText("重新核对历练值")

    def set_busy(self, active, plan=None):
        self.busy = active
        self.left.setEnabled(not active)
        self.skip.setEnabled(not active)
        self.running_bar.setVisible(active)
        self.start.setVisible(not active)
        self.pause.setText("暂停  F8")
        self.pause.setIcon(vector("pause", BLUE))
        self.pause.setEnabled(True)
        self.stop.setEnabled(True)
        if active:
            self.active_plan = list(plan or [])
            self.states = {}
            self.note.setText("正在准备")
        self.refresh()

    def event_line(self, code, state, message):
        self.tail.appendPlainText(message)
        if not code and state == "login":
            self.note.setText("等待你扫码登录" if "扫码" in message else "等待你完成登录")
        if code and state in STATUSES:
            self.states[code] = state
            self.note.setText(f"{TASKS[code].title} · {STATUSES[state][0]}")
            self.refresh()
        if state in {"paused", "running"}:
            paused = state == "paused"
            self.pause.setText("继续  F8" if paused else "暂停  F8")
            self.pause.setIcon(vector("play" if paused else "pause", BLUE))

    def apply(self, c):
        c.order = self.order.copy()
        c.enabled = self.selected()
        c.skip = self.skip.isChecked()
