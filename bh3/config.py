# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""OneDragon plan, team slots, settings and refresh-aware completion records."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .paths import DATA

HUD_MODES = ("状态球", "识别详情", "仅小球", "关闭")
ACTIVITY_GOAL = 600
# These are the only tasks that can spend a combat opportunity in the daily queue.
ACTIVITY_TASKS = frozenset({"materials", "exp_send", "quiz", "frontier", "arena_lite", "mirage", "adventure"})
ADVENTURE_WORLDS = ("沿用当前", "樱色轮回", "天命总部", "后崩坏书一", "后崩坏书二")
ADVENTURE_REWARDS = (
    "水晶",
    "逆熵·虚数核心",
    "天命·虚数核心",
    "高级技能材料",
    "空间透镜",
    "相转移镜面",
    "崩坏结晶",
)


@dataclass(frozen=True)
class Task:
    title: str
    section: str
    desc: str
    cost: str = ""
    interval: str = "daily"
    enabled: bool = False
    combat: bool = False


TASKS = {
    "login": Task(
        "登舰与签到", "日常", "沿用游戏登录状态，需验证时提醒。领取签到与已生效月卡的每日奖励。", enabled=True
    ),
    "mail": Task("邮件附件", "日常", "只领可领附件，不删除邮件。", enabled=True),
    "coins": Task("家园金币", "家园", "识别金币与满溢图标，领取后复核。", enabled=True),
    "stamina": Task("家园储备体力", "家园", "从家园取出储存体力，遇到补充或购买弹窗停止。", "取出储备体力"),
    "jobs": Task("家园打工", "家园", "收取打工奖励并使用游戏的一键打工。", "消耗饭团并派遣"),
    "exp_collect": Task("远征收取", "家园", "只收取已完成的家园远征，不发起新派遣。", enabled=True),
    "armada_pool": Task("舰团奖池", "舰团", "收取上次分配，不申请材料、不改奖池偏好。", enabled=True),
    "commission": Task(
        "委托回收",
        "舰团",
        "优先一键申请，无一键时可接首项。按游戏选择提交，最多 8 次，保留奖池偏好。",
        "消耗背包中已选材料",
    ),
    "armada_week": Task("舰团贡献", "舰团", "每天检查舰团周贡献进度，领取已解锁奖励。", enabled=True),
    "sim_reward": Task(
        "模拟作战奖励", "舰团", "检查模拟作战室积分奖励，只领取，不减负、不开战。", enabled=True
    ),
    "sim": Task("模拟作战减负", "舰团", "使用模拟作战室的一键减负并领取积分奖励。", "使用减负券或次数"),
    "materials": Task("材料远征", "日常", "出击 → 材料远征 → 一键减负。不补体、不买次数。", "消耗当前体力"),
    "exp_send": Task("一键远征", "家园", "按游戏内保存的远征方案收取、重新派遣。", "消耗当前体力"),
    "quiz": Task(
        "每周答题",
        "周常",
        "从作战任务中定位每周考题，使用游戏内的一键减负。",
        "使用休假券",
        interval="weekly",
    ),
    "frontier": Task(
        "拓境战幕", "周常", "进入拓境战幕，识别挑战之星和减负状态。", "使用休假券", interval="weekly"
    ),
    "arena_lite": Task(
        "记忆战场减负", "周常", "逐一核对三个首领的减负状态，不打正式锁定战。", "消耗战场挑战次数"
    ),
    "abyss_reward": Task(
        "超弦空间奖励", "周常", "前往深渊任务，仅领取已达成的奖励，不进入排名挑战。", interval="always"
    ),
    "mirage": Task(
        "万象虚境",
        "出击",
        "选择属性和层数，核对通行证关闭与挑战次数，再按所选编队作战。",
        "消耗虚境挑战书或首通机会",
        interval="always",
        combat=True,
    ),
    "adventure": Task(
        "冒险委托",
        "日常",
        "开放世界每次减负一单，复核每日历练值。达到 600 留下剩余委托。",
        "使用委托加速券，接新单会消耗当前体力",
    ),
    "daily": Task("作战任务", "日常", "逐项领取并复核每日历练值，达到 600 停止。", enabled=True),
    "activity": Task("历练值奖励", "日常", "逐个检查下方五档活跃宝箱。", enabled=True),
    "pass": Task("先锋凭证", "日常", "仅检查作战奖励中的免费先锋凭证。跳过进阶购买与付费轨道。"),
    "realm_reward": Task(
        "乐土周奖励", "周常", "从舰桥进入往世乐土，只检查已达成的周奖励，不开启挑战。", interval="always"
    ),
    "realm_open": Task(
        "打开乐土关卡",
        "出击",
        "从舰桥自动打开往世乐土深层序列，停在选关、准备页或已有进度界面，不开战。",
        interval="always",
    ),
    "realm": Task(
        "往世乐土",
        "出击",
        "自动进入深层序列，优先续打。新开局优先减负战斗，按设置选增益、选角、作战、找门、购买和升级刻印。",
        interval="always",
        combat=True,
    ),
    "prepare": Task(
        "仅选编队",
        "出击",
        "从准备页选择已有预设并核对选中标记，停在开战前。不会保存或覆盖队伍。",
        interval="always",
        combat=True,
    ),
    "practice": Task(
        "免费训练",
        "出击",
        "战术课堂的已通关基础教学 1。核对试用角色和 0 体力后训练，尝试跟随提示并到达蓝圈。",
        interval="always",
        combat=True,
    ),
    "sortie": Task(
        "指定编队出击",
        "出击",
        "手动停在战斗准备或编队页。自动选预设、确认并战斗，看到结算后停止。",
        "可能消耗当前关卡所需资源",
        interval="always",
        combat=True,
    ),
    "assist": Task(
        "战斗接管",
        "出击",
        "手动进入关卡并看到战斗 HUD 后接管角色。不会替你开战。",
        interval="always",
        combat=True,
    ),
}

DEFAULTS = [key for key, t in TASKS.items() if t.enabled]
ARMADA_FREE = ["armada_pool", "armada_week", "sim_reward"]
DAILY = [
    "login",
    "mail",
    "coins",
    "jobs",
    "exp_collect",
    "armada_pool",
    "commission",
    "armada_week",
    "sim_reward",
    "materials",
    "adventure",
    "daily",
    "activity",
    "pass",
]
PRESETS = {
    "推荐日常": DAILY,
    "仅免费领取": [*DEFAULTS, "pass"],
    "冒险委托与领奖": ["adventure", "daily", "activity"],
    "舰团日常": [*ARMADA_FREE, "commission"],
    "仅免费训练": ["practice"],
    "仅战斗接管": ["assist"],
    "往世乐土": ["realm"],
    "清空选择": [],
}
INDEPENDENT = {"sortie", "assist", "realm", "realm_open", "prepare"}
TERMINAL = INDEPENDENT | {"practice"}
REALM_AUTO = "自动挑战"
REALM_RESUME = "继续已有挑战"
REALM_NEW = "新开深层序列"
REALM_TAKEOVER = "仅关内接管"
REALM_CHECK = "核对出战位"
REALM_MODES = (REALM_AUTO, REALM_RESUME, REALM_NEW, REALM_TAKEOVER, REALM_CHECK)
REALM_DOORS = "真我 浮生 黄金 救世 螺旋 天慧 繁星 刹那 戒律 旭光 无限 空梦 鏖灭"
REALM_SIGNS = "全伤害提高 敌人受到的全伤害 元素穿透 物理穿透 元素伤害 物理伤害 回复能量 能量上限"
VITA_DOORS = "真我 浮生 黄金 螺旋 救世 天慧 繁星 戒律 刹那 无限 旭光 空梦 鏖灭"
VITA_EXCLUSIVE = "星环爆发 机甲 星之环 星尘 星环能级 武器技 必杀技 雷电元素伤害"
VITA_SIGNS = "元素穿透 雷电元素伤害 全伤害提高 受到的全伤害 元素伤害 武器技能 必杀技 回复能量 能量上限"
REALM_SAMPLE = {
    "孑遗千星 · 开环": VITA_SIGNS,
    "通用增伤": REALM_SIGNS,
    "元素输出": "元素穿透 元素伤害 全伤害提高 受到的全伤害 回复能量 必杀技",
    "物理输出": "物理穿透 物理伤害 全伤害提高 受到的全伤害 暴击伤害 回复能量",
    "武器流": "武器技能 武器技 全伤害提高 回复能量 物理穿透 元素穿透",
}


def priorities(value, *, doors=False):
    import re

    if not isinstance(value, str) or len(value) > 512:
        raise ValueError("乐土优先级内容过长")
    terms = [k for k in re.split(r"[\s,，、>＞→]+", value.strip()) if k]
    if len(terms) > 35 or len(set(terms)) != len(terms) or any(len(k) > 32 for k in terms):
        raise ValueError("乐土优先级请使用不重复的短词，最多 35 项")
    if doors and (not terms or set(terms) - set(REALM_DOORS.split())):
        raise ValueError("传送门请使用英桀刻印名，用空格隔开")
    return terms


TEAM_POS = ["沿用当前", "左上", "右上", "左下", "右下"]
TEAM_RECTS = [
    (0, 0, 0, 0),
    (369, 48, 305, 121),
    (843, 48, 357, 121),
    (372, 264, 302, 123),
    (813, 264, 381, 123),
]
TEAM_POINTS = [(0, 0), (438, 115), (897, 112), (421, 326), (895, 325)]
MIRAGE_TYPES = {"ice": "幽寒之槛", "fire": "煌然之地", "lightning": "轰鸣之殿", "physical": "千刃之冢"}
KEYS = {
    "纯键盘": {
        "attack": "J",
        "weapon": "E",
        "ultimate": "Q",
        "dodge": "K",
        "ring": "F",
        "first": "1",
        "second": "2",
        "forward": "W",
        "left": "A",
        "right": "D",
        "back": "S",
        "jump": "SPACE",
        "support": "T",
        "interact": "R",
    },
    "键鼠": {
        "attack": "J",
        "weapon": "E",
        "ultimate": "Q",
        "dodge": "SHIFT",
        "ring": "F",
        "first": "1",
        "second": "2",
        "forward": "W",
        "left": "A",
        "right": "D",
        "back": "S",
        "jump": "SPACE",
        "support": "T",
        "interact": "R",
    },
}
LABELS = {
    "attack": "普攻",
    "weapon": "武器技",
    "ultimate": "必杀",
    "dodge": "闪避",
    "ring": "星之环 / 人偶",
    "first": "换人 1",
    "second": "换人 2",
    "forward": "前进",
    "left": "左移",
    "right": "右移",
    "back": "后退",
    "jump": "跳跃",
    "support": "助战",
    "interact": "场景交互",
}
LESSONS = {
    "孑遗千星": r"^[孑子了]遗千星$",
    "嗨♪爱愿妖精": r"^嗨.?爱愿妖精.?$",
    "炽愿吉星": r"^.{0,3}炽愿吉星$",
    "次生银翼": r"^次生银翼$",
}
STYLES = ["均衡轮换", "单人持续", "蓄力爆发", "武器优先", "不开环", "识别角色", "自定义"]


@dataclass
class Team:
    name: str
    position: int
    style: str = "均衡轮换"
    expected: str = ""
    combo: str = "武器技 普攻*4 蓄力:500 必杀 普攻*3 闪避 切一 普攻*4 切二"
    approach: bool = True
    auto_dodge: bool = True

    def validate(self):
        from .battle import parse_combo

        if type(self.approach) is not bool or type(self.auto_dodge) is not bool:
            raise ValueError("战斗开关值错误")
        if type(self.position) is not int or self.position not in range(5) or self.style not in STYLES:
            raise ValueError("预设位置或策略不可用")
        if not self.name.strip() or len(self.name) > 28 or len(self.expected) > 24:
            raise ValueError("请检查方案名称和游戏内队名")
        if self.expected.strip() and not self.position:
            raise ValueError("游戏内队名校验需要选择一个预设位置")
        if self.style == "自定义":
            parse_combo(self.combo)


def default_teams():
    return [
        Team(name, i, "单人持续" if i == 0 else "均衡轮换")
        for i, name in enumerate(["当前队伍", "A 队", "B 队", "C 队", "D 队"])
    ]


@dataclass
class Config:
    order: list[str] = field(default_factory=lambda: list(TASKS))
    enabled: list[str] = field(default_factory=lambda: DEFAULTS.copy())
    teams: list[Team] = field(default_factory=default_teams)
    selection: dict[str, int] = field(
        default_factory=lambda: {
            "mirage": 0,
            "sortie": 0,
            "assist": 0,
            "practice": 0,
            "realm": 0,
            "prepare": 1,
        }
    )
    keys: dict[str, str] = field(default_factory=lambda: KEYS["纯键盘"].copy())
    layout: str = "纯键盘"
    capture: str = "screen"
    skip: bool = True
    realm_vita: bool = True
    realm_mode: str = REALM_AUTO
    realm_auto_buff: bool = True
    realm_doors: str = VITA_DOORS
    realm_signs: str = VITA_SIGNS
    realm_exclusive: str = VITA_EXCLUSIVE
    realm_fallback: bool = True
    realm_walk: bool = True
    realm_shop: bool = True
    realm_upgrade: bool = True
    realm_minutes: int = 35
    realm_expected: str = "孑遗千星"
    lesson: str = "孑遗千星"
    mirage_type: str = "ice"
    floor: int = 1
    rounds: int = 1
    battle_seconds: int = 300
    wait_seconds: int = 30
    first_commission: bool = False
    refill: bool = False
    refill_max: bool = False
    adventure_accept: bool = True
    adventure_world: str = "沿用当前"
    adventure_reward: str = "水晶"
    adventure_limit: int = 5
    launch: bool = True
    hud_mode: str = "状态球"
    login_notify: bool = True
    game_exe: str = ""

    def validate(self):
        if len(self.order) != len(TASKS) or set(self.order) != set(TASKS):
            raise ValueError("任务清单不完整或有重复项")
        if len(self.enabled) != len(set(self.enabled)) or set(self.enabled) - TASKS.keys():
            raise ValueError("任务选择包含未知项目")
        if self.hud_mode not in HUD_MODES:
            raise ValueError("悬浮显示模式无效")
        if self.layout not in KEYS or self.capture not in ("screen", "print"):
            raise ValueError("操作或截图方式无效")
        if (
            self.realm_mode not in REALM_MODES
            or type(self.realm_minutes) is not int
            or not 3 <= self.realm_minutes <= 90
        ):
            raise ValueError("乐土模式或时限无效")
        if not isinstance(self.realm_expected, str) or len(self.realm_expected) > 24:
            raise ValueError("请检查乐土角色名称")
        priorities(self.realm_doors, doors=True)
        priorities(self.realm_signs)
        priorities(self.realm_exclusive)
        if self.lesson not in LESSONS:
            raise ValueError("教学角色不可用")
        if self.adventure_world not in ADVENTURE_WORLDS or self.adventure_reward not in ADVENTURE_REWARDS:
            raise ValueError("冒险委托的地图或报酬无效")
        if type(self.adventure_limit) is not int or not 1 <= self.adventure_limit <= 5:
            raise ValueError("冒险委托单轮上限应在 1 到 5 单之间")
        if any(type(n) is not int for n in (self.floor, self.rounds, self.battle_seconds, self.wait_seconds)):
            raise ValueError("层数、轮次与时限需为整数")
        if (
            self.mirage_type not in MIRAGE_TYPES
            or self.floor not in range(1, 8)
            or self.rounds not in range(1, 11)
        ):
            raise ValueError("虚境属性、层数或次数越界")
        if not 30 <= self.battle_seconds <= 1200 or not 8 <= self.wait_seconds <= 120:
            raise ValueError("超时值越界")
        if len(self.teams) != 5:
            raise ValueError("请保留五个队伍方案")
        for team in self.teams:
            team.validate()
        for code, desc in TASKS.items():
            if desc.combat and (
                type(self.selection.get(code)) is not int
                or self.selection[code] not in range(len(self.teams))
            ):
                raise ValueError(f"未给{desc.title}指定战斗方案")
        for attr in (
            "skip",
            "launch",
            "login_notify",
            "first_commission",
            "refill",
            "refill_max",
            "adventure_accept",
            "realm_auto_buff",
            "realm_fallback",
            "realm_walk",
            "realm_shop",
            "realm_upgrade",
            "realm_vita",
        ):
            if type(getattr(self, attr)) is not bool:
                raise ValueError("开关值无效")
        if set(self.keys) != set(LABELS) or len(set(self.keys.values())) != len(self.keys):
            raise ValueError("按键缺失或有重复")
        for key in self.keys.values():
            if key not in ("SHIFT", "SPACE") and not (
                len(key) == 1 and key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
            ):
                raise ValueError("只可用 A–Z、0–9、Shift 或 Space")
        if self.realm_vita and self.realm_expected != "孑遗千星":
            raise ValueError("千星开环方案请使用孑遗千星角色")
        if not isinstance(self.game_exe, str):
            raise TypeError("游戏路径应为文本")
        if self.launch and self.game_exe:
            from .startup import client_path

            client_path(self.game_exe)

    def save(self, directory=DATA):
        self.validate()
        save_json(directory / "settings.json", asdict(self))

    @classmethod
    def load(cls, directory=DATA):
        path = directory / "settings.json"
        if not path.is_file():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("auto_admin", None)  # v0.5.1 preference superseded by the Windows executable manifest.
        # v0.6 and earlier defaulted to waiting in a room. The new explicit takeover
        # option has a distinct value so a freshly saved preference survives reloads.
        if data.get("realm_mode") == "关内接管":
            data["realm_mode"] = REALM_AUTO
            if data.get("realm_expected") == "":
                data["realm_expected"] = "孑遗千星"
        data["teams"] = [Team(**d) for d in data["teams"]]
        conf = cls(**data)
        conf.keys.setdefault("interact", "R")
        if "realm_open" not in conf.order and "realm" in conf.order:
            conf.order.insert(conf.order.index("realm"), "realm_open")
        if "adventure" not in conf.order and "daily" in conf.order:
            conf.order.insert(conf.order.index("daily"), "adventure")
        conf.order.extend(key for key in TASKS if key not in conf.order)
        for code, task in TASKS.items():
            if task.combat:
                conf.selection.setdefault(code, 1 if code == "prepare" else 0)
        conf.validate()
        return conf

    def vita_preset(self):
        self.realm_expected = "孑遗千星"
        self.realm_vita = True
        self.realm_exclusive = VITA_EXCLUSIVE
        self.realm_signs = VITA_SIGNS
        self.realm_doors = VITA_DOORS

    def describe_cost(self, code):
        if code == "adventure":
            mode = (
                "用当前体力接新单，优先" + self.adventure_reward
                if self.adventure_accept
                else "只处理已接委托"
            )
            return f"{self.adventure_world} · {mode}。每次只减负 1 单，可能使用加速券，本轮最多 {self.adventure_limit} 单"
        if code == "commission":
            detail = "按现有选择提交材料"
            if self.first_commission:
                detail += "，无一键时接首项"
            if self.refill and self.first_commission:
                detail += "。缺货时用游戏金币" + (
                    "购买最大数量（金币不限额，可能超过缺口）" if self.refill_max else "补足缺口"
                )
            return detail
        return TASKS[code].cost

    def validate_plan(self, plan):
        self.validate()
        if len(plan) != len(set(plan)) or any(k not in TASKS for k in plan):
            raise ValueError("任务队列无效")
        if any(k in TERMINAL for k in plan[:-1]):
            raise ValueError("请将免费训练放在最后，编队与接管类任务需单独运行。")
        if "prepare" in plan and not self.teams[self.selection["prepare"]].position:
            raise ValueError("仅选编队需要设置游戏预设位置")
        if (
            "realm" in plan
            and self.realm_mode in (REALM_AUTO, REALM_NEW, REALM_CHECK)
            and not self.realm_expected.strip()
        ):
            raise ValueError("自动开局需要核对出战位，请填写乐土角色名或套用孑遗千星方案")
        if len(plan) > 1 and any(k in plan for k in INDEPENDENT):
            raise ValueError("请单独运行乐土战斗、编队或战斗接管，也可点击任务右侧的三角。")
        if "commission" in plan and self.refill and not self.first_commission:
            raise ValueError("请在舰团设置中启用首项委托，或关闭首项金币补货。")

    def plan(self, records, now=None):
        return [
            k for k in self.order if k in self.enabled and not (self.skip and already_done(k, records, now))
        ]


def save_json(path: Path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


def period(code, now=None):
    tz = timezone(timedelta(hours=8))
    day = ((now or datetime.now(tz)).astimezone(tz) - timedelta(hours=4)).date()
    if TASKS[code].interval == "weekly":
        day -= timedelta(days=day.weekday())
    return str(day)


def already_done(code, records, now=None):
    return TASKS[code].interval != "always" and records.get(code) == period(code, now)


def load_records(directory=DATA):
    path = directory / "completed.json"
    if not path.exists():
        return {}
    result = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(result, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in result.items()
    ):
        raise ValueError("本地进度格式错误")
    return result
