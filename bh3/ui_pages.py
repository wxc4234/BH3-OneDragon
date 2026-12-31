# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Configuration forms. The widgets only edit a draft until the user saves or starts."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QGridLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QStackedWidget,
    QWidget,
)

from .battle import BEATS, ROLES, ROTATIONS, parse_combo
from .config import HUD_MODES, KEYS, LABELS, LESSONS, MIRAGE_TYPES, STYLES, TASKS, TEAM_POS, Config, Team
from .hud import Preview
from .startup import detect_game
from .ui_kit import Switch, button, card, checkbox, combo, field, layout, line, number, row, scroller, text


def option(title, description, control):
    labels = layout(gap=3)
    labels.addWidget(text(title, "item"))
    labels.addWidget(text(description, "small", True))
    bar = row(labels, control, gap=18)
    bar.setStretch(0, 1)
    return bar


class Page(QWidget):
    def __init__(self):
        super().__init__()
        self.view, self.body = scroller()
        layout(self).addWidget(self.view)


class AdventurePage(Page):
    def __init__(self, c: Config):
        from .config import ACTIVITY_GOAL, ADVENTURE_REWARDS, ADVENTURE_WORLDS

        super().__init__()
        panel, box = card()
        self.check = button("领取作战奖励", "play")
        box.addLayout(row(text("每日历练值", "h2"), text(f"{ACTIVITY_GOAL} 即停", "pill"), None, self.check))
        box.addWidget(
            text(
                "先逐项领取作战奖励。每单冒险委托、每场虚境、每位战场首领结束后都复核历练值。达到 600 后停止作战、远征派遣和冒险委托。家园打工、舰团与宝箱领取照常。",
                "small",
                True,
            )
        )
        box.addWidget(
            text(
                "读数不清或只能批量领取时，保留作战次数。在作战任务页用「只读识别」可核对当前历练值。",
                "notice",
                True,
            )
        )
        self.body.addWidget(panel)
        panel, box = card()
        self.run = button("运行冒险委托", "play", "primary")
        box.addLayout(row(text("开放世界 · 冒险委托", "h2"), text("待实测", "pill"), None, self.run))
        box.addWidget(
            text(
                "优先处理已接委托。只剩一单时用游戏的一键减负，多单时只尝试单项加速。无法确认只有一单就停。",
                "small",
                True,
            )
        )
        self.world = combo(ADVENTURE_WORLDS, c.adventure_world, width=184)
        self.accept = Switch("没有待办时接一单", c.adventure_accept)
        self.reward = combo(ADVENTURE_REWARDS, c.adventure_reward, width=184)
        self.limit = number(1, 5, c.adventure_limit, " 单")
        box.addLayout(
            option("地图核对", "只在当前地图处理。指定地图不符时跳过，不切换或激活权限。", self.world)
        )
        box.addWidget(line())
        box.addLayout(option("没有待办时接一单", "只用现有体力。关闭后仅处理已接委托。", self.accept))
        box.addLayout(option("优先报酬", "优先识别所选材料，未匹配时按候选报酬选择，不刷新。", self.reward))
        box.addLayout(option("每轮最多处理", "上限包含已接委托。历练值达标后提前结束。", self.limit))
        box.addWidget(
            text(
                "可能消耗委托加速券。接取新单会消耗体力，不买券或使用体力药。舰团交材料请到「舰团委托」设置。",
                "warning",
                True,
            )
        )
        self.body.addWidget(panel)
        self.body.addStretch()
        self.accept.toggled.connect(self.reward.setEnabled)
        self.reward.setEnabled(c.adventure_accept)

    def apply(self, c):
        c.adventure_world = self.world.currentText()
        c.adventure_accept = self.accept.isChecked()
        c.adventure_reward = self.reward.currentText()
        c.adventure_limit = self.limit.value()


class Guild(Page):
    def __init__(self, c: Config):
        super().__init__()
        panel, box = card()
        self.run = button("单独运行委托", "play")
        box.addLayout(row(text("委托回收", "h2"), text("每日最多 8 次", "pill"), None, self.run))
        box.addWidget(
            text(
                "优先使用游戏已有的一键申请设置。只提交游戏中已选的材料，奖励放入舰团奖池，保留原来的分配偏好。",
                "small",
                True,
            )
        )
        box.addWidget(line())
        self.first = Switch("没有一键申请时接受首项", c.first_commission)
        self.refill = Switch("允许用游戏金币补货", c.refill)
        self.maximum = Switch("点击最大", c.refill_max)
        box.addLayout(
            option(
                "没有一键申请时接受首项",
                "核对申请次数为 0/1，接受列表第一项。关闭后遇到逐项申请就跳过。",
                self.first,
            )
        )
        box.addWidget(line())
        box.addLayout(
            option(
                "缺货时用游戏金币补货",
                "仅限首项缺货时的快捷购买。核对材料、数量、金币图标和金额。",
                self.refill,
            )
        )
        box.addWidget(line())
        box.addLayout(
            option("购买数量直接选「最大」", "关闭后仅按缺口购买。开启后会买入超出缺口的库存。", self.maximum)
        )
        self.warning = text("", "warning", True)
        box.addWidget(self.warning)
        self.body.addWidget(panel)
        more, box = card("其他舰团任务")
        for code in ("armada_pool", "armada_week", "sim_reward", "sim"):
            t = TASKS[code]
            box.addLayout(option(t.title, t.desc, text("可选 · 有消耗" if t.cost else "免费检查", "pill")))
        box.addWidget(
            text(
                "在「一条龙」中筛选「舰团」即可设置队列。看不到模拟作战室时会跳过，保留未核验状态。",
                "notice",
                True,
            )
        )
        self.body.addWidget(more)
        self.body.addStretch()
        for switch in (self.first, self.refill, self.maximum):
            switch.toggled.connect(self.sync)
        self.sync()

    def sync(self):
        first = self.first.isChecked()
        enabled = first and self.refill.isChecked()
        self.refill.setEnabled(first)
        self.maximum.setEnabled(enabled)
        if enabled and self.maximum.isChecked():
            message = "金币不限额。实测崩坏碎片缺 2 个时，点「最大」会买 99 个，合计 693,000 金币。货币不明或出现水晶、星石等提示时停止。"
        elif enabled:
            message = "只补缺口。例如缺 2 个崩坏碎片时，核实 2 个、14,000 游戏金币后购买。不会使用水晶。"
        else:
            message = "缺货时不购买。委托仍会扣除背包中已选的材料。"
        self.warning.setText(message)

    def apply(self, c):
        c.first_commission = self.first.isChecked()
        c.refill = c.first_commission and self.refill.isChecked()
        c.refill_max = c.refill and self.maximum.isChecked()


class Profile(QWidget):
    def __init__(self, team: Team):
        super().__init__()
        body = layout(self, gap=11)
        self.name = QLineEdit(team.name)
        self.name.setMaxLength(28)
        self.expected = QLineEdit(team.expected)
        self.expected.setMaxLength(24)
        self.expected.setPlaceholderText("选填，需与游戏显示一致")
        self.pos = combo(TEAM_POS, TEAM_POS[team.position])
        self.style_pick = combo(STYLES, team.style)
        bar = row(
            field("方案名称", self.name),
            field("游戏预设位置", self.pos),
            field("校验游戏队名", self.expected),
            field("战斗策略", self.style_pick),
            gap=15,
        )
        for i, factor in enumerate((5, 4, 7, 4)):
            bar.setStretch(i, factor)
        body.addLayout(bar)
        self.approach = checkbox("开场短步靠近", team.approach)
        self.dodge = checkbox("检测预警并尝试闪避", team.auto_dodge)
        self.info = text("", "accent")
        body.addLayout(row(self.approach, self.dodge, None, self.info, gap=20))
        self.chain = QPlainTextEdit(team.combo)
        self.chain.setAcceptDrops(False)
        self.chain.setFixedHeight(69)
        self.chain.setPlaceholderText("武器技 普攻*4 蓄力:500 等待:200 必杀")
        self.custom = team.combo
        self.is_custom = team.style == "自定义"
        body.addWidget(self.chain)
        self.explanation = text("", "small", True)
        body.addWidget(self.explanation)
        self.pos.currentIndexChanged.connect(self.sync_pos)
        self.style_pick.currentTextChanged.connect(self.sync_combo)
        self.chain.textChanged.connect(self.check_combo)
        self.sync_pos()
        self.sync_combo()

    def sync_pos(self):
        self.expected.setEnabled(self.pos.currentIndex() > 0)

    def sync_combo(self):
        mode = self.style_pick.currentText()
        if self.is_custom:
            self.custom = self.chain.toPlainText()
        self.is_custom = mode == "自定义"
        self.chain.setReadOnly(not self.is_custom)
        self.chain.setPlainText(self.custom if self.is_custom else ROTATIONS[mode])
        self.check_combo()

    def check_combo(self):
        try:
            beats = parse_combo(self.chain.toPlainText())
        except ValueError as error:
            self.info.setText("请检查动作")
            self.explanation.setText(str(error))
            return
        self.info.setText(("自定义" if self.is_custom else "基础循环") + f"  ·  {len(beats)} 个动作")
        if self.is_custom:
            self.explanation.setText(
                "用空格分隔。普攻*4 表示重复四次，蓄力:600 表示按住 600 毫秒。可用动作包括"
                + "、".join(BEATS)
                + "。"
            )
        elif self.style_pick.currentText() == "识别角色":
            self.explanation.setText(
                "识别到" + "、".join(ROLES.values()) + "时切到对应循环。未识别到角色时使用上面的基础循环。"
            )
        else:
            self.explanation.setText(
                "技能图标和课堂提示会影响出招顺序。可切换到「自定义」编辑循环。乐土还会检测生命下降和近身蓝白冲击。闪避由画面估算。"
            )

    def value(self):
        return Team(
            self.name.text().strip(),
            self.pos.currentIndex(),
            self.style_pick.currentText(),
            self.expected.text().strip() if self.pos.currentIndex() else "",
            self.chain.toPlainText() if self.is_custom else self.custom,
            self.approach.isChecked(),
            self.dodge.isChecked(),
        )


class Combat(Page):
    def __init__(self, c: Config):
        super().__init__()
        panel, box = card()
        self.tabs = QButtonGroup(self)
        self.editors = QStackedWidget()
        bar = row(text("编队方案", "h2"), None, gap=5)
        for i, t in enumerate(c.teams):
            label = ("默认", "方案 A", "方案 B", "方案 C", "方案 D")[i]
            tab = button(label, kind="chip")
            tab.setCheckable(True)
            tab.setChecked(i == 0)
            self.tabs.addButton(tab, i)
            bar.addWidget(tab)
            editor = Profile(t)
            self.editors.addWidget(editor)
            editor.name.textChanged.connect(lambda s, i=i: self.rename(i, s))
        self.tabs.idClicked.connect(self.editors.setCurrentIndex)
        box.addLayout(bar)
        box.addWidget(line())
        box.addWidget(self.editors)
        self.body.addWidget(panel)
        mapping, box = card("不同玩法使用的方案")
        self.assign = {}
        bar = layout(horizontal=True, gap=14)
        for code, index in c.selection.items():
            if code == "realm" or code not in TASKS or not TASKS[code].combat:
                continue
            pick = combo([self.display_name(i, t.name) for i, t in enumerate(c.teams)])
            pick.setMinimumWidth(0)
            pick.setCurrentIndex(index)
            self.assign[code] = pick
            bar.addLayout(field(TASKS[code].title, pick), 1)
        box.addLayout(bar)
        box.addWidget(
            text(
                "指定编队出击与万象虚境可选游戏已有预设，不覆盖存档。免费训练使用固定试用角色，战斗接管沿用关内阵容，两者只读取方案中的战斗策略。",
                "notice",
                True,
            )
        )
        self.body.addWidget(mapping)
        levels, box = card("训练与关卡")
        self.lesson = combo(LESSONS, c.lesson)
        self.element = combo(MIRAGE_TYPES.values(), MIRAGE_TYPES[c.mirage_type])
        self.floor = number(1, 7, c.floor, " 层")
        self.rounds = number(1, 10, c.rounds, " 次")
        self.limit = number(30, 1200, c.battle_seconds, " 秒")
        bar = row(
            field("课堂试用角色", self.lesson),
            field("万象虚境", self.element),
            field("目标层数", self.floor),
            field("挑战轮数", self.rounds),
            field("单场时限", self.limit),
            gap=16,
        )
        bar.setStretch(0, 1)
        bar.setStretch(1, 1)
        box.addLayout(bar)
        box.addWidget(
            text(
                "已实测「孑遗千星」基础战斗教学 1。其他课堂、虚境和预设编队尚待实机验证。虚境可能消耗挑战书，每轮只选单次，关闭时序通行证。",
                "warning",
                True,
            )
        )
        self.body.addWidget(levels)
        self.body.addStretch()

    @staticmethod
    def display_name(i, name):
        short = name.strip() or "未命名"
        return ("默认", "A", "B", "C", "D")[i] + " · " + (short if len(short) <= 8 else short[:7] + "…")

    def rename(self, i, name):
        for pick in self.assign.values():
            pick.setItemText(i, self.display_name(i, name))

    def apply(self, c):
        c.teams = [self.editors.widget(i).value() for i in range(self.editors.count())]
        for i, t in enumerate(c.teams):
            try:
                t.validate()
            except ValueError as e:
                raise ValueError(f"{self.tabs.button(i).text()} · {e}") from e
        c.selection = {code: pick.currentIndex() for code, pick in self.assign.items()}
        c.lesson = self.lesson.currentText()
        c.mirage_type = list(MIRAGE_TYPES)[self.element.currentIndex()]
        c.floor = self.floor.value()
        c.rounds = self.rounds.value()
        c.battle_seconds = self.limit.value()


class Settings(Page):
    def __init__(self, c: Config):
        super().__init__()
        panel, box = card("游戏与登录")
        self.launch = Switch("开始任务时自动启动游戏", c.launch)
        box.addLayout(
            option(
                "开始任务时自动启动游戏",
                "确认任务后优先连接已有窗口，未运行时启动下方客户端。任务结束保留登录状态。",
                self.launch,
            )
        )
        self.exe = QLineEdit(c.game_exe)
        self.exe.setPlaceholderText("选择游戏安装目录中的 BH3.exe")
        self.exe.setAccessibleName("崩坏3游戏路径")
        self.discover = button("自动检测", "reload")
        self.discover.clicked.connect(self.find_game)
        choose = button("浏览", "folder")
        choose.clicked.connect(self.browse)
        box.addLayout(row(self.exe, self.discover, choose))
        box.addWidget(
            text(
                "已有登录状态时自动进入舰桥。若小米渠道服要求扫码或验证，助手会停止输入，最多等你 10 分钟。登录后切回游戏即可继续。",
                "notice",
                True,
            )
        )
        box.addWidget(line())
        self.notify = Switch("登录提醒", c.login_notify)
        box.addLayout(
            option(
                "登录提醒",
                "需要你操作时发送 Windows 通知。不会保存或转发二维码、账号或登录凭据。",
                self.notify,
            )
        )
        self.body.addWidget(panel)
        overlay, box = card()
        self.hud_mode = combo(HUD_MODES, c.hud_mode, 144)
        self.hud_mode.setAccessibleName("游戏内悬浮显示")
        box.addLayout(
            row(
                text("游戏内悬浮球", "h2"),
                text("效果预览", "pill"),
                None,
                text("默认显示", "small"),
                self.hud_mode,
            )
        )
        self.hud_preview = Preview(c.hud_mode)
        self.hud_mode.currentTextChanged.connect(self.hud_preview.set_mode)
        box.addWidget(self.hud_preview)
        box.addWidget(
            text(
                "运行时按 F7 切换显示。状态球显示任务进度和 OCR 耗时，识别详情会标出文字、图标和点击位置。切出游戏后自动隐藏。",
                "small",
                True,
            )
        )
        self.body.addWidget(overlay)
        controls, box = card()
        self.mode = combo(KEYS, c.layout, 127)
        reset = button("套用默认键位", "reload")
        reset.clicked.connect(self.reset_keys)
        box.addLayout(row(text("战斗按键", "h2"), None, text("键位模板", "small"), self.mode, reset))
        self.keys = {}
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(15)
        grid.setVerticalSpacing(10)
        for i, (key, desc) in enumerate(LABELS.items()):
            pick = combo([*"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "SHIFT", "SPACE"], c.keys[key])
            pick.setAccessibleName(desc)
            grid.addLayout(field(desc, pick), i // 7, i % 7)
            self.keys[key] = pick
        box.addLayout(grid)
        box.addWidget(
            text(
                "请对照游戏内设置，建议开启底部菜单提示。纯键盘模式用键盘出招，乐土找门时按住鼠标左键转动视角。教学对话使用 Enter。",
                "small",
                True,
            )
        )
        self.body.addWidget(controls)
        capture, box = card("画面识别")
        self.method = combo(["前台窗口", "PrintWindow（实验）"])
        self.method.setCurrentIndex(int(c.capture == "print"))
        self.timeout = number(8, 120, c.wait_seconds, " 秒")
        self.diagnose = button("只读识别", "eye")
        self.verify = button("离线自检", "check")
        box.addLayout(
            row(
                field("截图方式", self.method),
                field("无进展超时", self.timeout),
                None,
                self.verify,
                self.diagnose,
                gap=13,
            )
        )
        box.addWidget(
            text(
                "推荐使用 16∶9 前台窗口。本机校准分辨率为 2560 × 1440。请移开其他悬浮窗和桌宠。执行任务时切走焦点或移动窗口可能使任务停止。",
                "small",
                True,
            )
        )
        self.body.addWidget(capture)
        self.body.addStretch()

    def reset_keys(self):
        for key, value in KEYS[self.mode.currentText()].items():
            self.keys[key].setCurrentText(value)

    def browse(self):
        file, _ = QFileDialog.getOpenFileName(self, "选择崩坏3客户端", self.exe.text(), "崩坏3 (BH3.exe)")
        if file:
            self.exe.setText(file)

    def find_game(self):
        path = detect_game()
        if path:
            self.exe.setText(path)
        else:
            QMessageBox.information(
                self, "未找到唯一客户端", "已保留原路径。请点击「浏览」选择游戏安装目录中的 BH3.exe。"
            )

    def apply(self, c):
        c.layout = self.mode.currentText()
        c.keys = {key: pick.currentText() for key, pick in self.keys.items()}
        c.launch = self.launch.isChecked()
        c.hud_mode = self.hud_mode.currentText()
        c.login_notify = self.notify.isChecked()
        c.game_exe = self.exe.text().strip().strip('"')
        c.capture = ["screen", "print"][self.method.currentIndex()]
        c.wait_seconds = self.timeout.value()


class History(QWidget):
    def __init__(self, directory):
        super().__init__()
        self.folder = directory / "logs"
        frame, box = card()
        self.choices = combo(["当前会话"])
        self.choices.setMinimumWidth(248)
        self.refresh = button("刷新", "reload")
        self.refresh.clicked.connect(self.list_files)
        self.copy = button("复制记录")
        self.copy.clicked.connect(self.copy_all)
        box.addLayout(row(text("执行日志", "h2"), None, self.choices, self.refresh, self.copy))
        self.view = QPlainTextEdit()
        self.view.setObjectName("log")
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(3500)
        self.view.setPlaceholderText(
            "开始任务后，这里会显示识别结果、执行的动作和停止原因。可从右上角选择历史日志。"
        )
        self.current = []
        self.choices.currentIndexChanged.connect(self.read)
        self.list_files()
        box.addWidget(self.view, 1)
        box.addWidget(text("仅在本机保存文字日志。请在分享前检查内容。下拉框显示最近 100 份记录。", "small"))
        layout(self).addWidget(frame)

    def list_files(self):
        current = self.choices.currentData()
        self.choices.blockSignals(True)
        self.choices.clear()
        self.choices.addItem("当前会话")
        for path in sorted(self.folder.glob("*.log"), reverse=True)[:100]:
            self.choices.addItem(path.name, str(path))
        index = self.choices.findData(current) if current else 0
        self.choices.setCurrentIndex(max(index, 0))
        self.choices.blockSignals(False)
        self.read()

    def read(self):
        from pathlib import Path

        from PySide6.QtGui import QTextCursor

        source = self.choices.currentData()
        try:
            if not source:
                content = "\n".join(self.current)
            else:
                path = Path(source)
                if path.resolve().parent != self.folder.resolve() or path.suffix != ".log":
                    raise ValueError("日志路径无效")
                with path.open("rb") as stream:
                    stream.seek(max(0, path.stat().st_size - 512000))
                    content = stream.read(512000).decode("utf8", "replace")
        except (ValueError, OSError) as exc:
            content = f"无法读取日志。{exc}"
        self.view.setPlainText(content)
        self.view.moveCursor(QTextCursor.MoveOperation.End)

    def add(self, message):
        self.current.append(message)
        self.current = self.current[-3500:]
        if not self.choices.currentIndex():
            self.view.appendPlainText(message)

    def copy_all(self):
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.view.toPlainText())


class RealmPage(Page):
    def __init__(self, c):
        super().__init__()
        from .config import REALM_DOORS, REALM_MODES, REALM_SAMPLE
        from .doors import WEIGHTS

        panel, box = card()
        self.run = button("自动挑战", "play", "primary")
        self.open_stage = button("只打开关卡", "next")
        self.open_stage.setToolTip("自动进入深层序列，停在关卡或已有进度界面，不会开战")
        self.claim = button("只领周奖励", "spark")
        box.addLayout(
            row(text("深层序列", "h2"), text("减负优先", "pill"), None, self.claim, self.open_stage, self.run)
        )
        self.enter = combo(REALM_MODES, c.realm_mode)
        self.role = QLineEdit(c.realm_expected)
        self.role.setMaxLength(24)
        self.role.setPlaceholderText("输入出战角色名")
        self.timeout = number(3, 90, c.realm_minutes, " 分钟")
        self.scheme = combo([Combat.display_name(i, t.name) for i, t in enumerate(c.teams)])
        self.scheme.setCurrentIndex(c.selection["realm"])
        bar = row(
            field("启动方式", self.enter),
            field("新开局出战角色", self.role),
            field("战斗方案", self.scheme),
            field("整局时限", self.timeout),
            gap=14,
        )
        for i, stretch in enumerate([5, 8, 6, 3]):
            bar.setStretch(i, stretch)
        box.addLayout(bar)
        self.vita = checkbox("孑遗千星专用循环", c.realm_vita)
        self.vita.setToolTip(
            "F 高亮即按。开环前调用两位支援，按 L 开环后连续点按 J，常规按键恢复后使用武器技与必杀。"
        )
        self.vita.toggled.connect(self.sync)
        use_vita = button("套用孑遗千星", "spark")
        use_vita.setToolTip("填入角色名、战斗循环和刻印、传送门优先级，保留启动方式")
        use_vita.clicked.connect(self.vita_preset)
        self.auto_buff = checkbox("自动选择增益 15 + 15", c.realm_auto_buff)
        self.auto_buff.setToolTip(
            "新开局逐项核实两个 15，保留已选的 15，取消与目标冲突的 5 或 10。确认合计 30 后自动记录。"
        )
        self.buff_record = text("", "small")
        box.addLayout(row(self.vita, self.auto_buff, None, use_vita, gap=17))
        self.buff_record.hide()
        box.addWidget(self.buff_record)
        self.help = text("", "notice", True)
        self.enter.currentIndexChanged.connect(self.sync)
        self.sync()
        box.addWidget(self.help)
        self.body.addWidget(panel)
        choices, box = card()
        presets = combo(["套用刻印方案", *REALM_SAMPLE], width=157)
        box.addLayout(row(text("刻印优先级", "h2"), None, presets))
        self.special = QLineEdit(c.realm_exclusive)
        self.special.setPlaceholderText("按优先顺序输入专属祝福关键词，例如 银鹰")
        self.signs = QLineEdit(c.realm_signs)
        self.signs.setMaxLength(512)
        self.special.setMaxLength(512)

        def use_preset(i):
            if i:
                self.signs.setText(REALM_SAMPLE[presets.itemText(i)])
                presets.setCurrentIndex(0)

        presets.activated.connect(use_preset)
        box.addLayout(field("真我专属 · 滚动比较祝福名称和效果，关键词用空格分隔", self.special))
        box.addLayout(field("普通、核心与增幅 · 从左到右匹配卡片名称或描述", self.signs))
        self.fallback = checkbox("没有匹配项时，选择已识别的第一张卡片", c.realm_fallback)
        box.addWidget(self.fallback)
        self.body.addWidget(choices)
        gates, box = card()
        self.walk = Switch("自动找门和交互", c.realm_walk)
        box.addLayout(
            row(
                text("传送门", "h2"),
                text("本地模型已安装" if WEIGHTS.exists() else "仅文字识别", "pill"),
                None,
                text("自动找门和交互", "small"),
                self.walk,
            )
        )
        self.doors = QLineEdit(c.realm_doors)
        self.doors.setMaxLength(512)
        default = button("还原", "reload")
        default.clicked.connect(lambda: self.doors.setText(REALM_DOORS))
        box.addLayout(row(self.doors, default))
        self.shop = checkbox("优先进菲莉丝的商店，用本局银币购买刻印", c.realm_shop)
        box.addWidget(self.shop)
        self.upgrade = checkbox("没有合适的可购刻印时，用剩余银币升级已有刻印", c.realm_upgrade)
        self.upgrade.setEnabled(self.shop.isChecked())
        self.shop.toggled.connect(self.upgrade.setEnabled)
        box.addWidget(self.upgrade)
        box.addWidget(
            text(
                "战后尝试回中，找不到门时分段绕场。17/17 首领战后只进真我门。开启购物后商店优先，滚动比较商品，逐笔核对本局银币。不刷新，不使用水晶或账号金币。",
                "small",
                True,
            )
        )
        self.body.addWidget(gates)
        self.body.addStretch()

    def load_buff_record(self, folder):
        import json

        self.buff_record.hide()
        try:
            data = json.loads((folder / "realm_buffs.json").read_text("utf8"))
        except (OSError, ValueError):
            return
        if (
            isinstance(data, dict)
            and data.get("负荷") == [15, 15]
            and data.get("合计") == 30
            and data.get("入口") in ("减负战斗", "普通战斗")
        ):
            self.buff_record.setText(
                "上次核实并保存 · 15 + 15 = 30 · " + data["入口"] + " 　每次新开局重新识别"
            )
            self.buff_record.show()

    def vita_preset(self):
        preset = Config()
        preset.vita_preset()
        self.vita.setChecked(True)
        self.auto_buff.setChecked(True)
        self.role.setText(preset.realm_expected)
        self.special.setText(preset.realm_exclusive)
        self.signs.setText(preset.realm_signs)
        self.doors.setText(preset.realm_doors)
        self.sync()

    def sync(self):
        from .config import REALM_AUTO, REALM_CHECK, REALM_NEW, REALM_RESUME, REALM_TAKEOVER

        mode = self.enter.currentText()
        may_start = mode in (REALM_AUTO, REALM_NEW)
        checking = mode == REALM_CHECK
        self.role.setEnabled((may_start or checking) and not self.vita.isChecked())
        self.timeout.setEnabled(not checking)
        self.scheme.setEnabled(not checking)
        self.auto_buff.setEnabled(may_start)
        if self.vita.isChecked():
            self.role.setText("孑遗千星")
        self.run.setText(
            {
                REALM_AUTO: "自动挑战",
                REALM_NEW: "新开挑战",
                REALM_RESUME: "继续挑战",
                REALM_TAKEOVER: "接管战斗",
                REALM_CHECK: "核对出战位",
            }[mode]
        )
        self.help.setText(
            {
                REALM_AUTO: "从舰桥自动进入深层序列，优先续打。新开局优先减负战斗，不可用时选普通战斗，核对出战角色并沿用当前难度与支援。",
                REALM_RESUME: "自动进入深层序列，只继续已有进度。没有可继续的进度时停止。",
                REALM_NEW: "自动进入深层序列。优先减负战斗，不可用时选普通战斗。核对出战位，沿用当前难度与支援。已有进度时停止。",
                REALM_TAKEOVER: "只接管已在进行的深层序列，从当前楼层或刻印选择页继续。",
                REALM_CHECK: "从减负战斗准备页或当前选角页核对 1 号位。只确认已匹配的角色，返回准备页后停止，不换人、不开战。",
            }[mode]
            + (
                " 专用循环会优先开环和机甲普攻，沿用所选方案的靠近和闪避开关。"
                if self.vita.isChecked() and not checking
                else ""
            )
        )

    def apply(self, c):
        c.realm_vita = self.vita.isChecked()
        c.realm_mode = self.enter.currentText()
        c.realm_auto_buff = self.auto_buff.isChecked()
        c.realm_expected = self.role.text().strip()
        c.realm_doors = self.doors.text().strip()
        c.realm_signs = self.signs.text().strip()
        c.realm_exclusive = self.special.text().strip()
        c.realm_minutes = self.timeout.value()
        c.realm_walk = self.walk.isChecked()
        c.realm_shop = self.shop.isChecked()
        c.realm_upgrade = self.upgrade.isChecked()
        c.realm_fallback = self.fallback.isChecked()
        c.selection["realm"] = self.scheme.currentIndex()
