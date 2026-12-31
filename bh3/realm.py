# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Elysian Realm. Read UI evidence, plan one action and commit only after successful input."""

from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import replace

from .config import REALM_CHECK, REALM_DOORS, REALM_TAKEOVER, priorities
from .doors import clipped_side, detect, flanked, model, steer, target
from .flow import Step, back, claim_button, click, reward, stop, wait
from .inspect import blocked, bridge, login_state
from .realm_entry import (
    RealmEntry,
    deep_page,
    has_progress,
    hub,
    lite_party,
    party_page,
    picker_page,
    shallow_page,
)
from .realm_final import FINAL_MARKS, FINAL_MOVES, FINAL_TURNS, FinalRoute
from .realm_hud import F_KEY, key_badge, lite_field, pause_button, skill_lit, travel_hud
from .realm_shop import SHOP_KINDS, Shop, merchant_prompt, shop_greeting, shop_name, shop_page
from .realm_signets import PICK, BlessingList, cards, choose_card, signet_button
from .realm_view import MOVES, TURNS, Overview

FAMILIES = REALM_DOORS.split()
FAMILY_RE = "|".join(FAMILIES)
FLOOR = (0, 0, 373, 118)
FORBIDDEN = r"直接结算确认|放弃并结算|确认放弃|是否退出|确认退出|确认购买|购买次数|消耗.{0,6}(水晶|体力|挑战书)|重新挑战本层|是否消耗|使用.{0,5}道具|确认重置|重置挑战|战斗失败|挑战失败|重新开始|放弃战斗|继续战斗|是否复活|确认复活|锁定角色|确认支付|快捷购买"


def challenge_risk(f):
    """A boss time-limit instruction can mention failure while the timer is still running."""
    risk = f.text(FORBIDDEN)
    if not risk or "失败" not in risk.label:
        return risk
    for word in f.words:
        if word.score < 0.66 or not re.search(FORBIDDEN, word.label):
            continue
        if (
            word.inside((264, 414, 754, 133))
            and re.search(r"(?:超时|倒计时结束|时间耗尽|超过时限).{0,9}(?:战斗|挑战)失败", word.label)
            and len(re.findall(FORBIDDEN, word.label)) == 1
            and not re.search("确认|复活|放弃|退出|结算|重试|购买|重新挑战", word.label)
            and floor_number(f)
            and f.match("pause", (0, 0, 188, 152), 0.78)
            and f.text(r"^0[0-9]:[0-5][0-9]$", (495, 83, 245, 125), 0.72)
        ):
            continue
        return word
    return None


def isolated_failure_notice(f, risk):
    """A transformation can temporarily hide both floor and clock. Do not
    send input during a possible time-limit instruction, even for a single
    frame. A second warning or an actionable dialog still stops immediately.
    """
    return (
        risk.inside((451, 458, 376, 67))
        and bool(re.search(r"(?:战斗|挑战)失败", risk.label))
        and len(risk.label) > 4
        and not f.text(
            "确认|是否|继续战斗|复活|放弃|退出|结算|重试|购买|重新挑战|重置|消耗水晶", confidence=0.6
        )
        and sum(len(re.findall(FORBIDDEN, w.label)) for w in f.words if w.score >= 0.60) == 1
    )


def shop_controls(f):
    """Check for transaction controls before any Realm menu action, including weekly rewards."""
    return f.text(
        r"商店购买|购买刻印|商店等级|已售罄|商店刷新|刷新商店|^(?:升级刻印|刻印升级|出售商品|商品详情|确认支付|立即购买|购买|售罄)$",
        confidence=0.62,
    ) or f.match("er_shop", (1016, 612, 125, 108), 0.92)


def lite_shop_rule(word):
    """The static line can appear several frames before the rest of the party screen."""
    return bool(
        word.inside((760, 258, 228, 58))
        and word.rect[0] >= 594
        and re.search("减负层.{0,5}不会出现.{0,6}商店传送[锚描]点|减负.{5,13}商店传送.{1,3}$", word.label)
        and not re.search("购买|售价|支付|消耗|出售|兑换|升级|刷新|售罄", word.label)
    )


def shop_warning(f, *, lobby=False, field=False, panel=False):
    """Evaluate each hit so a rules line cannot hide an independent shop window."""
    preparation = lite_party(f)
    for word in f.words:
        if word.score < 0.62:
            continue
        is_shop = re.search("升级刻印|商店等级|猫猫商店|刻印升级|乐土商店", word.label)
        if not is_shop and not ("商店" in word.label and (preparation or word.inside((244, 72, 803, 504)))):
            continue
        if lite_shop_rule(word):
            continue
        if (
            not preparation
            and shop_name(word.label)
            and ((panel and word.inside((117, 131, 1058, 317))) or field)
        ):
            continue
        if lobby and word.label == "乐土商店":
            continue
        if (
            preparation
            and word.inside((620, 132, 646, 190))
            and word.rect[0] >= 600
            and all(term in word.label for term in ("商店", "减负", "传送"))
            and not re.search("购买|售价|支付|消耗|出售|兑换|升级刻印|刻印升级|刷新|售罄", word.label)
        ):
            continue
        return word
    return None


def floor_number(f):
    hit = f.text(r"第\d{1,2}层|(?<!\d)\d{1,2}/(?:1[0-9]|2[0-2])(?!\d)", FLOOR, 0.76)
    if hit:
        match = re.search(r"第(\d{1,2})层|(\d{1,2})/(1[0-9]|2[0-2])", hit.label)
        n = int(match[1] or match[2])
        if 1 <= n <= int(match[3] or 22):
            return n
    return 0


def boss_anchor(f):
    """The final boss exit fills the camera and can hide the model's emblem.
    The left panel wraps 战斗准备 after 战 on PC. Limit each cue to its own row.
    """
    area = (18, 279, 355, 165)
    return bool(
        f.text(r"启动传送[锚描錨]点", (22, 272, 346, 46), 0.76)
        and f.text(r"下一层将与首领敌人(?:决战|作战|战斗)", (22, 311, 346, 74), 0.82)
        and not f.text(r"刻印|获得|商店|强敌|选择|" + FAMILY_RE, area, 0.63)
    )


def signet_panel(f):
    return bool(
        f.text("选择刻印|确定刻印|确认选择", PICK, 0.76)
        and (
            f.text(r"请选择英桀的刻印|请选择.*刻印|的刻印|核心刻印|专属刻印", (309, 32, 700, 162), 0.71)
            or f.icon("er_sign|er_exclusive", (738, 609, 176, 111), 0.9)
        )
    )


def reward_panel(f):
    # The deep selector and reward panel share the clock beside the countdown.
    if deep_page(f):
        return None
    return f.match("er_prizes", (386, 30, 395, 151), 0.88) or f.text(
        "乐土周常奖励|深层序列奖励|乐土周奖励|往世乐土奖励", (204, 25, 936, 201), 0.77
    )


def label(f):
    if shop_page(f) or shop_greeting(f):
        return "往世乐土 · 关内商店"
    if signet_panel(f):
        return "往世乐土 · 刻印"
    if f.text("请选择下一层|选择传送锚点|请选择传送门"):
        return "往世乐土 · 传送门"
    if reward_panel(f):
        return "往世乐土 · 周奖励"
    if shallow_page(f):
        return "往世乐土 · 非深层序列"
    if has_progress(f):
        return "往世乐土 · 已有进度"
    if f.text("关卡效果变化|深层序列效果变化", (295, 15, 714, 201)):
        return "往世乐土 · 关卡效果"
    if f.text("^深层序列$", (701, 28, 522, 250)) and f.text("浅层序列"):
        return "往世乐土 · 序列选择"
    if picker_page(f) and f.text("深层序列|往世乐土"):
        return "往世乐土 · 出战选角"
    if party_page(f):
        return "往世乐土 · 出战准备"
    if deep_page(f):
        return "往世乐土 · 深层序列"
    if hub(f):
        return "往世乐土 · 大厅"
    if lite_field(f) or (floor_number(f) and f.match("pause", (0, 0, 169, 136), 0.8)):
        return "往世乐土 · 关内"
    return ""


def panel_door(f, order, *, shop=True):
    options = []
    for word in f.words:
        if word.score < 0.74 or not word.inside((117, 131, 1058, 317)):
            continue
        if re.search("刷新|消费|消耗|购买|更换|未开启|不可|不会|未解锁|已关闭", word.label):
            continue
        if shop_name(word.label):
            if shop:
                options.append((-1, word.xy, "商店"))
            continue
        families = [*order, "首领", "强敌"]
        family = next((k for k in families if k in word.label), None)
        if family:
            options.append((families.index(family), word.xy, family))
    return min(options, default=None)


class Realm:
    def __init__(self, c, *, collect=False, open_only=False):
        self.c = c
        self.collect = collect
        self.party_only = False
        self.start_paused = False
        self.check_party = not (open_only or collect) and c.realm_mode == REALM_CHECK
        self.hits = Counter()
        self.entry = RealmEntry(c, self.hits, collect=collect, open_only=open_only)
        self.open_only = open_only
        self.floor = 0
        self.claimed = False
        self.ending = ""
        self.pending = None
        self.last_card = ""
        self.blessings = BlessingList()
        self.signets = 0
        self.in_stage = False
        self.moved = self.retreats = self.turns = 0
        self.previous_side = 0
        self.special = False
        self.f_pressed = False
        self.entered = False
        self.entered_at = None
        self.rechecks = 0
        self.overview = Overview()
        self.final_route = FinalRoute()
        self.locked = ""
        self.door_order = priorities(c.realm_doors, doors=True)
        self.signs = priorities(c.realm_signs)
        self.exclusive = priorities(c.realm_exclusive)
        self.past_fight = False
        self.shop = Shop()
        self.purchases = self.upgrades = self.silver = 0

    @property
    def can_shop(self):
        return self.c.realm_shop and not (
            self.collect or self.open_only or self.check_party or (self.party_only and not self.in_stage)
        )

    def commit(self, d):
        self.entry.commit(d)
        tag = d.tag
        self.previous_side = d.point[1] if tag == "er_walk" and d.point and not d.point[0] else 0
        if tag:
            self.hits[tag] += 1
        if d.op == "return":
            self.ending = d.note
        if tag.startswith("er_floor_"):
            # A shop can be a separate floor or a room without its own floor counter.
            if self.floor or not self.shop.done:
                self.shop = Shop(arriving=self.shop.arriving and self.entered)
            self.floor = int(tag.rsplit("_", 1)[1])
            self.in_stage = True
            self.past_fight = self.entered = False
            self.entered_at = None
            self.rechecks = 0
            self.final_route = FinalRoute()
            self.overview = Overview()
            self.pending = None
            self.last_card = ""
            self.blessings = BlessingList()
            self.moved = self.retreats = self.turns = 0
            self.special = False
            self.locked = ""
        elif tag.startswith("er_shop_"):
            self.in_stage = True
            self.entered = self.special = False
            self.locked = ""
            if tag in {"er_shop_paid", "er_shop_upgraded"}:
                self.silver += int(d.proof.split(":")[1])
                if tag == "er_shop_upgraded":
                    self.upgrades += 1
                else:
                    self.purchases += 1
                    self.signets += 1
            self.shop.commit(d)
            if tag == "er_shop_back":
                self.past_fight = True
                self.overview = Overview()
                self.moved = self.retreats = self.turns = 0
        elif tag.startswith("er_bless_"):
            self.in_stage = True
            self.blessings.commit(d)
        elif tag.startswith("er_pick_"):
            self.pending = (int(tag.rsplit("_", 1)[1]), d.proof)
            self.in_stage = True
        elif tag == "er_confirm":
            self.blessings = BlessingList()
            self.last_card = d.proof
            self.pending = None
            self.signets += 1
            self.past_fight = True
        elif tag == "er_enter" or tag == "er_panel":
            self.in_stage = self.entered = True
            self.entered_at = time.monotonic() if tag == "er_enter" else None
            self.locked = ""
            if d.proof == "商店":
                self.special = False
                self.shop = Shop(arriving=True)
                self.overview = Overview()
                self.moved = self.retreats = self.turns = 0
        elif tag == "er_relocate":
            self.rechecks += 1
            self.entered_at = None
            self.entered = self.shop.arriving = False
            self.moved = self.turns = 0
            self.overview = Overview()
            self.final_route = FinalRoute()
            self.locked = "真我" if self.special else ""
        elif tag == "er_f":
            self.f_pressed = True
            if d.proof == "F:gate":
                self.special = True
                self.locked = "真我"
                self.moved = 0
        elif tag == "er_f_reset":
            self.f_pressed = False
        elif tag in FINAL_MARKS | FINAL_MOVES | FINAL_TURNS:
            self.past_fight = self.in_stage = True
            self.final_route.commit(d)
        elif tag in MOVES or tag in TURNS or tag in ("er_compare", "er_centered"):
            self.past_fight = self.in_stage = True
            self.overview.commit(d)
            if tag in MOVES:
                if tag != "er_orbit_step":
                    self.moved += 1
            elif tag in TURNS:
                if tag != "er_orbit_turn":
                    self.turns += 1
            elif tag == "er_compare":
                self.track(d.proof)
        elif tag in ("er_look_left", "er_look_right"):
            self.turns += 1
            self.past_fight = self.in_stage = True
            self.track(d.proof)
        elif tag == "er_retreat":
            self.moved += 1
            self.retreats += 1
            self.in_stage = True
        elif tag == "er_walk":
            self.moved += 1
            self.track(d.proof)
        elif tag in ("er_start", "er_continue", "er_unpause"):
            self.in_stage = True
        elif tag == "er_collect":
            self.claimed = True

    def track(self, kind):
        if kind in SHOP_KINDS:
            self.special = False
            self.locked = kind
            self.in_stage = True
        elif kind in self.door_order or kind == "首领":
            self.locked = kind

    def decide(self, f):
        if blocked(f) or login_state(f):
            return stop("遇到登录或安全确认，停止乐土操作")
        if (
            self.start_paused
            and self.c.realm_mode == REALM_TAKEOVER
            and not self.hits
            and not self.in_stage
            and not self.check_party
            and not self.collect
            and not self.open_only
            and not shop_controls(f)
            and (button := pause_button(f))
        ):
            return click("乐土战况报告 · 继续战斗", button, tag="er_unpause", settle=0.64)
        if risk := challenge_risk(f):
            if self.in_stage and self.floor and isolated_failure_notice(f, risk):
                return Step("wait", "疑似限时提示 · 暂停输入，等待战斗画面恢复", tag="er_timer_check")
            if f.text("继续战斗|放弃战斗", (498, 601, 782, 119)):
                return stop("乐土已暂停，已松开所有战斗键")
            reason = next(
                (
                    s
                    for s in ("失败", "退出", "放弃", "购买", "复活", "重置", "道具", "消耗", "战斗", "结算")
                    if s in risk.label
                ),
                "乐土确认",
            )
            return Step(
                "stop", f"检测到{reason}提示 {risk.xy} · OCR {risk.score:.0%}，保留当前进度", tag="er_warning"
            )
        if end := f.match("er_failed", (981, 589, 299, 131), 0.91):
            if f.yellow(end.rect, 2600) or not f.match("pause", (0, 0, 188, 152), 0.78):
                return stop("检测到乐土直接结算按钮，保留当前进度")
            return wait("结算模板与战斗画面冲突，重新识别")
        if (
            self.can_shop
            and self.shop.opened
            and self.shop.open_at
            and not self.shop.greeted
            and self.shop.wallet is None
            and not self.shop.selected
            and not self.shop.pending
            and time.monotonic() - self.shop.open_at >= 3
            and not shop_controls(f)
            and not shop_greeting(f)
            and travel_hud(f)
            and floor_number(f) == self.floor
            and not f.text("是否|确认|消耗|购买|充值")
        ):
            if self.shop.attempts >= 2:
                return stop("两次摊位交互后未进入商店，已停止")
            return Step(
                "mark", "摊位交互未打开商店，停稳后重新核对", tag="er_shop_realign", proof=str(self.floor)
            )
        if self.can_shop and (shop_page(f) or shop_greeting(f) or self.shop.opened):
            return self.shop.decide(f, self.signs, self.c.realm_fallback, self.c.realm_upgrade)
        if shop_controls(f):
            return stop("当前不是可操作的关内银币商店，未执行交易")
        loading_lite = any(lite_shop_rule(w) for w in f.words) and not lite_party(f)
        lobby = (
            not loading_lite
            and not self.in_stage
            and hub(f)
            and f.text("快速出击", (976, 515, 304, 205), 0.76)
        )
        n = floor_number(f)
        pause = f.match("pause", (0, 0, 188, 152), 0.78)
        panel = f.text("请选择下一层|选择传送锚点|请选择传送门")
        field = pause and (n or lite_field(f) or self.shop.arriving or self.shop.done or travel_hud(f))
        if hit := shop_warning(f, lobby=lobby, field=field, panel=panel):
            x, y = hit.xy
            return stop(f"未识别到关内商店或传送门（{x}, {y} · OCR {hit.score:.0%}），请核对当前页面")
        if loading_lite:
            return wait("减负说明正在加载，等待出战位和开始战斗按钮")
        if self.collect:
            return self.weekly(f)
        if shallow_page(f):
            return stop("当前为浅层序列，未开始挑战。仅支持深层序列")
        if self.open_only:
            if (
                signet_panel(f)
                or lite_field(f)
                or (floor_number(f) and f.match("pause", (0, 0, 188, 152), 0.8))
            ):
                return Step("done", "已在乐土关内，未操作当前进度")
            return self.navigate(f)
        if self.check_party or (self.party_only and not self.in_stage):
            return self.entry.check_current(f)
        if f.text("确认|是否|直接结算|放弃|重置|购买", (244, 72, 803, 504)) and not (
            has_progress(f)
            or signet_panel(f)
            or f.text("请选择下一层|请选择传送门")
            or f.text("关卡效果变化|关卡效果更新|深层序列效果变化", (295, 15, 714, 201))
        ):
            return stop("遇到未识别的乐土确认或商店，未继续")
        if f.text("挑战结束|挑战成功|通关结算|本次挑战已完成|深层序列结算", (226, 33, 868, 378)) and (
            f.match("er_end", (391, 66, 807, 204), 0.87)
            or f.match("er_clear", (662, 382, 266, 214), 0.86)
            or f.text(
                "最高分数|最终得分|挑战得分|挑战用时|本次得分|最终成绩|本次成绩|获得锈蚀之徽|本次通关层数"
            )
        ):
            if self.in_stage and not f.text("本层挑战|本层成绩|本层得分|前往下一层"):
                return Step(
                    "done",
                    f"已识别乐土结算 · 到达第 {self.floor} 层 · 已确认 {self.signets} 个刻印 · 升级 {self.upgrades} 次 · 花费 {self.silver} 本局银币",
                )
            return wait("等待明确的本局最终结算")
        signet = signet_panel(f)
        if n and n != self.floor and (pause or signet or panel):
            if self.floor and n != self.floor + 1:
                return wait("楼层数字跳变，正在重新核对")
            return Step("mark", f"已核对乐土第 {n} 层", tag=f"er_floor_{n}")
        if signet:
            return self.select(f)
        if self.pending:
            return wait("正在核对刻印选择页，请勿手动更换卡片")
        if panel:
            if not self.c.realm_walk:
                return stop("已关闭自动选门，停在传送锚点")
            if self.entered:
                return wait("等待传送门切换")
            choice = panel_door(f, self.door_order, shop=self.can_shop and not self.shop.done)
            if not choice:
                return wait("当前没有优先级列表内的传送门")
            _, pos, family = choice
            return replace(click("选择传送锚点 · " + family, pos, tag="er_panel", settle=1.8), proof=family)
        if (
            self.entered
            and self.entered_at is not None
            and time.monotonic() - self.entered_at >= 4
            and n
            and n == self.floor
            and pause
            and travel_hud(f)
            and not merchant_prompt(f)
            and (not self.shop.arriving or f.text("前往", (620, 132, 660, 446), 0.78))
        ):
            if self.rechecks >= 2:
                return stop("两次重新定位后仍在原层，已停止门前交互")
            return Step("mark", "传送后仍在原层，重新定位并核对门前提示", tag="er_relocate", proof=str(n))
        if pause and (self.shop.arriving or (self.shop.done and not self.entered)):
            return self.stage(f, travel_only=True)
        if self.entered:
            return wait("已确认传送，等待读到下一层")
        if pause and (lite_field(f) or (not n and travel_hud(f))):
            return self.stage(f, travel_only=True)
        if pause and self.floor and n == self.floor:
            return self.stage(f)
        if self.in_stage:
            if (
                f.match("er_dialog", (1078, 0, 202, 89), 0.9)
                and f.text("下一句|点击继续|点击屏幕继续|点击任意处继续|^历史$|对话记录")
                and self.hits["er_dialog"] < 18
            ):
                return Step("key", "继续乐土对话", tag="er_dialog", settle=1.1)
            return wait("等待乐土关内楼层、战斗或刻印页")
        if self.c.realm_mode == REALM_TAKEOVER:
            return wait("仅关内接管模式，等待乐土关内画面")
        return self.navigate(f)

    def select(self, f):
        if f.text("购买|重置确认|确认重置|是否选择|放弃|重新挑战|是否刷新|商品|消耗水晶"):
            return stop("刻印页出现额外确认，未执行")
        options = cards(f)
        family = f.text(FAMILY_RE, (354, 45, 614, 138), 0.7)
        family = next((k for k in FAMILIES if family and k in family.label), "")
        true = family == "真我" or any("祝福" in option.summary for option in options)
        if family and family not in self.door_order:
            return stop("当前刻印体系不在允许列表中 · " + family)
        if self.blessings.active or any(c.blessing for c in options):
            if family and family != "真我":
                return wait("专属刻印标题与当前体系不符，未继续")
            if not options or not all(c.blessing for c in options):
                return wait("等待专属祝福标题进入选择栏")
            if self.last_card and any(self.last_card.endswith("-" + c.identity) for c in options):
                return wait("等待已确认的刻印页关闭")
            if self.pending and not any(c.identity == self.blessings.choice for c in options):
                return wait("已选祝福不在当前可见范围，未确认")
            candidate = self.blessings.decide(f, options, self.exclusive, self.c.realm_fallback)
            if isinstance(candidate, Step):
                return candidate
            chosen = candidate
        elif not options:
            return wait("乐土刻印候选未读清")
        else:
            chosen = choose_card(options, self.exclusive if true else self.signs, self.c.realm_fallback)
        if not chosen:
            return stop("没有符合优先级的刻印，已关闭首项兜底")
        proof = f"{family}-{int(chosen.core)}-{chosen.index}-{chosen.identity}"
        lit = [c for c in options if c.highlighted]
        selected = (
            len(lit) == 1
            and lit[0].identity == chosen.identity
            and (chosen.blessing or lit[0].index == chosen.index)
        )
        confirm = signet_button(f)
        if chosen.core and (len(options) != 2 or not all(item.title for item in options)):
            return wait("等待两张核心刻印标题，未选择")
        if len(lit) > 1:
            return wait("刻印选中边框不唯一，未确认")
        if self.last_card == proof:
            return wait("等待已确认的刻印页关闭")
        if not self.pending:
            if selected and confirm and chosen.title:
                return Step(
                    "mark",
                    f"已选中{family or '乐土'}刻印 · 第 {chosen.index} 项，复核后确认",
                    tag=f"er_pick_{chosen.index}",
                    proof=proof,
                )
            return replace(
                click(
                    f"选择{family or '乐土'}刻印 · 第 {chosen.index} 项",
                    chosen.center,
                    tag=f"er_pick_{chosen.index}",
                    settle=0.57,
                ),
                proof=proof,
            )
        if self.pending != (chosen.index, proof):
            # The PC header can fade in later than the cards. Only fill a missing
            # family when the title, row, layout and unique gold outline still agree.
            before = self.pending[1]
            if not (
                before.startswith("-")
                and family
                and self.pending[0] == chosen.index
                and chosen.title
                and proof == family + before
                and selected
            ):
                return wait("刻印内容已变化，取消确认并重新核对")
        if (lit and not selected) or ((chosen.core or chosen.blessing) and not lit):
            return wait("等待目标刻印的金色选中边框")
        if not confirm:
            return wait("等待刻印确认按钮点亮")
        return replace(click("确认同一张刻印", confirm, tag="er_confirm", settle=1.17), proof=proof)

    def survey(self, f, doors, prompt):
        if (
            not self.c.realm_walk
            or self.shop.arriving
            or (any(d.kind == "商店摊位" for d in doors) and self.can_shop and not self.shop.done)
            or self.locked in SHOP_KINDS
            or (self.locked and not self.special)
            or model() is None
        ):
            return None
        if not prompt and not doors and (self.turns >= 2 or self.overview.orbit_steps):
            return self.overview.orbit(f)
        if not self.overview.compared and (self.turns >= 12 or self.moved >= 22):
            return stop("本层回中和观察次数已达上限，未选侧门")
        action = self.overview.plan(
            f, doors, self.door_order, prompt, self.special, shop=self.can_shop and not self.shop.done
        )
        if action and action.tag in MOVES | TURNS:
            # Retain only doors corroborated by a signet or merchant label,
            # never a phantom gate inferred from a glow or a frame fragment.
            seen = [d for d in doors if d.kind in FAMILIES or d.kind == "商店"]
            return replace(action, proof=str(len(seen)))
        return action

    def stage(self, f, *, travel_only=False):
        if f.text("当前刻印|选择刻印|点击继续|对话中|是否|继续挑战|商店购买|放弃挑战|重试"):
            return wait("识别到乐土菜单，已松开战斗按键")
        prompt = f.text(r"^(?:R|>|▶)?前往(下一层|传送锚点|下一关)?$", (620, 132, 660, 446), 0.78)
        evidence = f.text(
            "请前往|寻找传送|选择传送|已完成挑战|战斗结束|前往下一层|下一层.*(刻印|作战|战斗|挑战)|选择下一层|进入传送门"
        )
        hits = detect(f)
        cleared = travel_hud(f)
        travel_only = travel_only or cleared
        if not cleared and (self.overview.active or self.final_route.active) and not self.shop.arriving:
            # A frozen timer can stay on screen after a clear. Losing one HUD cue
            # must not switch back to attacking or skip the rest of the survey.
            return wait("战后界面暂时不完整，等待回中和传送门标识恢复")
        enemy = any(h.kind == "敌方血条" for h in hits) or bool(
            not travel_only and f.text(r"敌人波次|^0[0-9]:[0-5][0-9]$", (497, 84, 232, 130), 0.76)
        )
        doors = [h for h in hits if h.kind != "敌方血条"]
        lit = skill_lit(f)
        if lit and not self.f_pressed and key_badge(f, "F", F_KEY):
            # Recharging and the active scene decide what happens next, never whether to use F.
            at_gate = travel_only or (not enemy and (doors or prompt or self.past_fight))
            return Step(
                "key",
                "助战技能高亮 · 按 F",
                tag="er_f",
                proof="F:gate" if at_gate else "F:field",
                settle=0.56,
            )
        if self.f_pressed and not lit and key_badge(f, "F", F_KEY):
            return Step("mark", "F 技能高亮已熄灭", tag="er_f_reset")
        if enemy and not prompt:
            return (
                wait("减负层出现冲突目标，等待传送门")
                if travel_only
                else Step("battle", "乐土关内战斗", tag="er_enemy")
            )
        if (
            cleared
            and self.floor == 17
            and (self.final_route.active or f.text(r"(?<!\d)17/17(?!\d)", FLOOR, 0.76))
        ):
            if not self.c.realm_walk or "真我" not in self.door_order:
                return stop("终层找门或真我门已关闭，保留当前进度")
            if enemy or merchant_prompt(f) or self.shop.arriving or any(d.kind in SHOP_KINDS for d in doors):
                return wait("终层出现冲突目标，停止走位")
            if not prompt and model() is None:
                return wait("等待真我门前说明，自动找门需要乐土模型")
            return self.final_route.plan(f, doors, prompt)
        shopping = self.can_shop and not self.shop.done
        merchant = merchant_prompt(f)
        if (
            not shopping
            and cleared
            and self.c.realm_walk
            and not enemy
            and not prompt
            and not self.overview.compared
            and (around := self.overview.pass_stall(doors))
        ):
            return around
        # Every clear gets a new ground-position check, including when no gate is visible yet.
        if (
            cleared
            and self.c.realm_walk
            and not enemy
            and not merchant
            and not self.shop.arriving
            and self.locked not in SHOP_KINDS
            and (position := self.overview.centre(f, doors, prompt))
        ):
            count = sum(d.kind in FAMILIES or d.kind == "商店" for d in doors)
            return replace(position, proof=str(count)) if count in (2, 3, 4) else position
        if merchant and shopping:
            if not self.c.realm_walk:
                return stop("已关闭自动交互，停在商店摊位前")
            if enemy or prompt:
                return wait("商店交互提示与其他目标同时出现，等待提示稳定")
            if (
                self.shop.arriving
                or self.locked == "商店摊位"
                or merchant.label.startswith("R")
                or f.text("^R$", (670, 231, 121, 142), 0.72)
                or any(h.kind == "商店摊位" and h.score >= 0.55 for h in doors)
            ):
                return Step(
                    "key",
                    "打开菲莉丝的商店 · 核对本局银币",
                    tag="er_shop_open",
                    proof="商店摊位",
                    settle=1.05,
                )
        # Floor 16/17 has a single red boss exit behind the counter. At
        # interaction distance the glyph is clipped and the white caption
        # can look like another door. Require the independent OCR cues.
        if (
            cleared
            and prompt
            and not enemy
            and not merchant
            and not self.shop.arriving
            and not self.special
            and self.locked in ("", "首领")
            and (self.locked == "首领" or (self.floor == 16 and f.text(r"16/17(?!\d)", FLOOR, 0.8)))
            and all(d.kind == "首领" for d in doors)
            and boss_anchor(f)
        ):
            if not self.c.realm_walk:
                return stop("已关闭自动进门，停在首领门前")
            return Step("key", "已核对传送锚点 · 前往首领决战", tag="er_enter", settle=1.97, proof="首领")
        # A shop gate is a member of the row. Compare the entire row before
        # locking it, and survey the exits afresh after leaving the counter.
        if cleared and not enemy and (scan := self.survey(f, doors, prompt)):
            return scan
        if self.shop.arriving:
            # Do not press R twice while the previous gate is fading, even if the counter is unchanged.
            if self.entered and prompt:
                return wait("已进入商店门，等待摊位出现")
            doors = [d for d in doors if d.kind == "商店摊位"]
        elif not shopping:
            doors = [d for d in doors if d.kind not in SHOP_KINDS]
        visible_shop = shopping and any(
            d.kind in SHOP_KINDS and d.score >= 0.55 and not d.disputed for d in doors
        )
        families = []
        if prompt and not self.shop.arriving:
            # A single prompt may say both “与首领敌人作战” and “获得真我的刻印”.
            # Inspect the reward family first. Never use the boss subtitle to replace it.
            area = (0, 143, 515, 407)
            families = [name for name in FAMILIES if f.text(name, area, 0.73)]
            store_hint = any(w.score >= 0.71 and w.inside(area) and shop_name(w.label) for w in f.words)
            if store_hint:
                if not shopping or not self.c.realm_walk:
                    return stop("当前已关闭自动进店，停在商店门前")
                if families or enemy or f.text("下一层.*首领", area, 0.74):
                    return wait("商店与其他门前说明重叠，等待提示稳定")
                return Step("key", "前往菲莉丝的商店", tag="er_enter", settle=1.97, proof="商店")
            if (
                not families
                and shopping
                and self.locked in SHOP_KINDS
                and any(
                    h.kind == "商店"
                    and not h.disputed
                    and abs(h.x - 640) < 132
                    and h.h >= 95
                    and h.score >= 0.68
                    for h in doors
                )
            ):
                return Step("key", "前往菲莉丝的商店", tag="er_enter", settle=1.97, proof="商店")
        # Reconsider ordinary locks when a better option comes into view on approach.
        locked = self.locked
        if (
            locked in self.door_order
            and not self.special
            and any(d.kind in self.door_order[: self.door_order.index(locked)] for d in doors)
        ):
            locked = ""
        selected = target(doors, self.door_order, locked, shop=shopping)
        if not selected and self.special and doors and all(d.kind in ("未展开", "展开中") for d in doors):
            selected = target(doors, self.door_order, shop=False)
        ranks = [*self.door_order, "首领", "强敌"]
        better = (
            cleared
            and prompt
            and not self.shop.arriving
            and len(families) == 1
            and families[0] in ranks
            and selected
            and selected.kind in ranks
            and ranks.index(selected.kind) < ranks.index(families[0])
        )
        if prompt and not self.shop.arriving and not visible_shop and not better and locked == self.locked:
            if len(families) > 1:
                return wait("门前出现多个刻印名称，等待说明稳定")
            family = next(iter(families), "")
            if not family and not self.locked:
                family = next((name for name in ("首领", "强敌") if f.text("^" + name + "$", area, 0.8)), "")
            if not family and self.locked == "首领" and f.text("下一层.*(挑战|作战)"):
                family = "首领"
            if (
                not family
                and self.locked
                and any(
                    door.kind == self.locked
                    and not door.disputed
                    and abs(door.x - 640) < 142
                    and door.h >= 95
                    for door in doors
                )
            ):
                family = self.locked
            if (
                not family
                or family not in [*self.door_order, "首领", "强敌"]
                or (self.locked and family != self.locked)
            ):
                return wait("门前提示与目标不一致，不交互")
            if not self.c.realm_walk:
                return stop("已关闭自动进门，停在门前")
            return Step("key", "前往下一层 · " + family, tag="er_enter", settle=1.97, proof=family)
        if (
            self.c.realm_walk
            and (travel_only or self.past_fight or self.locked)
            and not any(288 <= d.x <= 992 for d in doors)
            and flanked(f)
        ):
            if self.retreats >= 3 or self.moved >= 22:
                return stop("传送门仍在两侧，已停止后退")
            return Step("walk", "两侧近门超出视野，后退重新定位", (-205, 0), tag="er_retreat", settle=0.15)
        if cleared and not self.c.realm_walk:
            return stop("已关闭自动找门，停在本层结束处")
        if cleared and not selected and not any(d.kind == "展开中" for d in doors):
            if model() is None:
                return wait("未安装乐土门检测模型，仅等待门前文字")
            if self.turns >= 12:
                return stop("多次转动镜头未定位到目标门，已停止")
            if (
                not prompt
                and not doors
                and not self.shop.arriving
                and (self.turns >= 3 or self.overview.orbit_steps)
            ):
                return self.overview.orbit(f)
            edge = clipped_side(f) if self.turns < 4 else 0
            return Step(
                "look",
                f"转动视角 · 搜索{self.locked or '传送'}门 · 第 {self.turns + 1} 次",
                (edge * 123 if edge else -210, 0),
                tag="er_look_right" if edge > 0 else "er_look_left",
                proof=self.locked,
                settle=0.14,
            )
        if self.special and not visible_shop and not selected and not any(d.kind == "真我" for d in doors):
            return wait("F 已按下，等待识别真我特殊门，不进入其他门")
        if doors or evidence:
            if (
                self.retreats
                and not self.shop.done
                and not visible_shop
                and not self.locked
                and travel_only
                and "真我" in self.door_order
                and not any(d.kind == "真我" for d in doors)
            ):
                return wait("减负层已后退，等待重新读清真我特殊门")
            if not self.c.realm_walk:
                return stop("已关闭自动找门，停在本层结束处")
            door = selected
            if not door:
                return wait("尚未看到允许进入的传送门，停止走位")
            if self.moved >= 22:
                return stop("本层找门达到移动上限，已停止")
            offset = door.x - 635
            visible = "、".join(dict.fromkeys(d.kind for d in sorted(doors, key=lambda d: d.x)))
            reason = "商店优先" if door.kind in SHOP_KINDS else "真我特殊门" if self.special else "按优先级"
            choice = f"可见门 {visible} · {reason}选{door.kind}" if len(doors) > 1 else ""
            if cleared and door.h < 83 and abs(offset) >= 125 and self.turns < 12:
                return Step(
                    "look",
                    "转动视角 · " + (choice or "对准" + door.kind + "门"),
                    (max(-125, min(125, round(offset * 0.28))), 0),
                    tag="er_look_left" if offset < 0 else "er_look_right",
                    proof=door.kind,
                    settle=0.13,
                )
            front, side = steer(door, self.previous_side if door.kind == self.locked else 0)
            return Step(
                "walk",
                choice or ("短步接近特殊门 · " if door.kind == "真我" else "短步接近 · ") + door.kind,
                (front, side),
                tag="er_walk",
                proof=door.kind,
                settle=0.30 if door.h >= 100 else 0.1,
            )
        if self.shop.arriving:
            return wait("等待识别菲莉丝的商店摊位和交互提示")
        if self.shop.done:
            return wait("商店已访问，等待出口传送门")
        if travel_only:
            return wait("减负层 · 等待刻印或已展开的传送门，不使用战斗技能")
        if f.text("消灭|击败|歼灭|敌人剩余|剩余敌人|限时完成|目标敌人|击杀|首领血量"):
            return Step("battle", "乐土关内战斗", tag="er_enemy")
        if self.past_fight:
            return wait("等待出现传送锚点或新一轮战斗目标")
        return Step("battle", "乐土关内战斗")

    def navigate(self, f):
        return self.entry.navigate(f)

    def weekly(self, f):
        if f.text("当前挑战进度|直接结算|继续挑战|选择刻印|选择传送锚点"):
            return stop("检测到乐土挑战进度，未开战或结算")
        if self.claimed and (d := reward(f)):
            return d
        if f.match("er_preview", (494, 103, 337, 193), 0.89) or f.text("奖励预览", (336, 92, 633, 213)):
            if a := f.text("^(确定|知道了|关闭)$", (335, 371, 639, 291)):
                return click("关闭乐土奖励预览", a, tag="er_preview")
            return wait("等待关闭奖励预览")
        if self.ending:
            if bridge(f):
                return Step("done", self.ending)
            return back(f)
        if reward_panel(f):
            if self.hits["er_preview"]:
                return Step("return", "已检查乐土奖励，当前为预览", tag="finish")
            bar = (77, 550, 1164, 170)
            a = claim_button(f, bar, r"^(领取|领取奖励|一键领取|全部领取)$") or f.match(
                "er_collect", (71, 601, 1007, 119), 0.925
            )
            if a:
                return click("领取已达成的乐土周奖励", a, tag="er_collect", settle=1.18)
            if f.text("已全部领取|未达成|已领取|暂无可领取") or f.match(
                "er_taken", (937, 613, 208, 107), 0.89
            ):
                return Step("return", "已检查乐土周奖励", tag="finish")
            return wait("未核实乐土周奖励领取状态")
        if hub(f):
            if self.hits["er_week"]:
                return wait("等待周奖励页面，不进入挑战")
            a = f.text("^(周奖励|周常奖励|挑战奖励|每周奖励)$", (838, 0, 442, 246), 0.81) or f.match(
                "er_week", (1112, 0, 168, 147), 0.91
            )
            if a:
                return click("查看乐土周奖励", a, tag="er_week", settle=1.32)
            return wait("乐土大厅未找到奖励入口")
        return self.navigate(f)
