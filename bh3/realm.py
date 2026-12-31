# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Elysian Realm. Read UI evidence, plan one action and commit only after successful input."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256

from .config import REALM_DOORS, priorities
from .doors import detect, steer, target
from .flow import Step, back, claim_button, click, reward, stop, wait
from .inspect import blocked, bridge, bridge_buttons, login_state
from .vision import normalize

FAMILIES = REALM_DOORS.split()
FAMILY_RE = "|".join(FAMILIES)
PICK = (985, 619, 295, 101)
FLOOR = (0, 0, 373, 118)
FORBIDDEN = r"直接结算确认|放弃并结算|确认放弃|是否退出|确认退出|确认购买|购买次数|消耗.{0,6}(水晶|体力|挑战书)|重新挑战本层|是否消耗|使用.{0,5}道具|确认重置|重置挑战|战斗失败|挑战失败|重新开始|放弃战斗|继续战斗|是否复活|锁定角色|确认支付|快捷购买"


def floor_number(f):
    hit = f.text(r"第\d{1,2}层|(?<!\d)\d{1,2}/(?:1[0-9]|2[0-2])(?!\d)", FLOOR, 0.76)
    if hit:
        match = re.search(r"第(\d{1,2})层|(\d{1,2})/(1[0-9]|2[0-2])", hit.label)
        n = int(match[1] or match[2])
        if 1 <= n <= int(match[3] or 22):
            return n
    return 0


def signet_panel(f):
    return bool(
        f.text("选择刻印|确定刻印|确认选择", PICK, 0.76)
        and (
            f.text(r"请选择英桀的刻印|请选择.*刻印|的刻印|核心刻印|专属刻印", (309, 32, 700, 162), 0.71)
            or f.icon("er_sign|er_exclusive", (738, 609, 176, 111), 0.9)
        )
    )


def reward_panel(f):
    return f.match("er_prizes", (386, 30, 395, 151), 0.88) or f.text(
        "乐土周常奖励|深层序列奖励|乐土周奖励|往世乐土奖励", (204, 25, 936, 201), 0.77
    )


def hub(f):
    return bool(
        f.text("命定的歧路|装甲强化|追忆之皿", (1048, 112, 232, 461), 0.73)
        or (f.text("往世乐土|深层序列") and f.text("快速出击", (926, 498, 354, 222)))
    )


def label(f):
    if signet_panel(f):
        return "往世乐土 · 刻印"
    if f.text("请选择下一层|选择传送锚点|请选择传送门"):
        return "往世乐土 · 传送门"
    if reward_panel(f):
        return "往世乐土 · 周奖励"
    if hub(f):
        return "往世乐土 · 大厅"
    if f.text("当前挑战进度") and f.text("继续挑战|直接结算"):
        return "往世乐土 · 已有进度"
    if f.match("er_deep", (113, 482, 381, 200), 0.88) or (
        f.text("深层序列") and f.text("普通战斗|减负战斗|选择增益")
    ):
        return "往世乐土 · 深层序列"
    if floor_number(f) and f.match("pause", (0, 0, 169, 136), 0.8):
        return "往世乐土 · 关内"
    return ""


def normalized_term(s):
    return re.sub(r"[\W_]+", "", normalize(s)).casefold()


@dataclass(frozen=True)
class Card:
    index: int
    summary: str
    center: tuple[int, int]

    @property
    def identity(self):
        return sha256(self.summary.encode()).hexdigest()[:16]


def cards(f):
    result = []
    for i, (top, bottom) in enumerate(((180, 324), (332, 477), (484, 628)), 1):
        words = [
            w
            for w in f.words
            if w.inside((622, top, 622, bottom - top))
            and w.score >= 0.70
            and w.xy[0] < 1184
            and len(normalized_term(w.label)) >= 2
        ]
        words.sort(key=lambda w: (w.xy[1] // 10, w.xy[0]))
        joined = "".join(normalized_term(w.label) for w in words)
        if len(joined) >= 3 and any(w.xy[1] <= top + 63 for w in words):
            result.append(Card(i, joined, (811, (top + bottom) // 2)))
    return result


def choose_card(options, terms, allow_first):
    if not options:
        return None
    for word in terms:
        term = normalized_term(word)
        if not term:
            continue
        for card in options:
            if term in card.summary:
                return card
    if allow_first and options[0].index == 1:
        return options[0]
    return None


def panel_door(f, order):
    options = []
    for word in f.words:
        if word.score < 0.74 or not word.inside((117, 131, 1058, 317)):
            continue
        family = next((k for k in order if k in word.label), None)
        if family:
            options.append((order.index(family), word.xy, family))
    return min(options, default=None)


class Realm:
    def __init__(self, c, *, collect=False):
        self.c = c
        self.collect = collect
        self.hits = Counter()
        self.floor = 0
        self.claimed = False
        self.ending = ""
        self.pending = None
        self.last_card = ""
        self.signets = 0
        self.in_stage = False
        self.moved = 0
        self.entered = False
        self.locked = ""
        self.door_order = priorities(c.realm_doors, doors=True)
        self.signs = priorities(c.realm_signs)
        self.exclusive = priorities(c.realm_exclusive)
        self.past_fight = False

    def commit(self, d):
        tag = d.tag
        if tag:
            self.hits[tag] += 1
        if d.op == "return":
            self.ending = d.note
        if tag.startswith("er_floor_"):
            self.floor = int(tag.rsplit("_", 1)[1])
            self.in_stage = True
            self.past_fight = self.entered = False
            self.pending = None
            self.last_card = ""
            self.moved = 0
            self.locked = ""
        elif tag.startswith("er_pick_"):
            self.pending = (int(tag.rsplit("_", 1)[1]), d.proof)
            self.in_stage = True
        elif tag == "er_confirm":
            self.last_card = d.proof
            self.pending = None
            self.signets += 1
            self.past_fight = True
        elif tag == "er_enter" or tag == "er_panel":
            self.entered = True
            self.locked = ""
        elif tag == "er_walk":
            self.moved += 1
            if d.proof in self.door_order or d.proof in ("首领", "强敌"):
                self.locked = d.proof
        elif tag == "er_start" or tag == "er_continue":
            self.in_stage = True
        elif tag == "er_collect":
            self.claimed = True

    def decide(self, f):
        if blocked(f) or login_state(f):
            return stop("遇到登录或安全确认，停止乐土操作")
        if f.text(FORBIDDEN) or f.match("er_failed", (981, 589, 299, 131), 0.91):
            return stop("乐土出现消耗、失败或退出提示，保留当前进度")
        if self.collect:
            return self.weekly(f)
        if f.text("确认|是否|直接结算|放弃|重置|购买|商店", (244, 72, 803, 504)) and not (
            f.text("当前挑战进度") or signet_panel(f) or f.text("请选择下一层|请选择传送门")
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
                return Step("done", f"已识别乐土结算 · 到达第 {self.floor} 层 · 已确认 {self.signets} 个刻印")
            return wait("等待明确的本局最终结算")
        if f.text("乐土商店|商店购买|购买刻印|升级刻印|商店等级|猫猫商店|刻印升级|已售罄"):
            return stop("进入乐土商店，未购物。离开商店后可使用关内接管")
        n = floor_number(f)
        pause = f.match("pause", (0, 0, 188, 152), 0.78)
        signet = signet_panel(f)
        panel = f.text("请选择下一层|选择传送锚点|请选择传送门")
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
            choice = panel_door(f, self.door_order)
            if not choice:
                return wait("当前没有优先级列表内的传送门")
            _, pos, family = choice
            return click("选择传送锚点 · " + family, pos, tag="er_panel", settle=1.8)
        if self.entered:
            return wait("已确认传送，等待读到下一层")
        if pause and self.floor and n == self.floor:
            return self.stage(f)
        if self.in_stage:
            if (
                f.match("er_dialog", (1078, 0, 202, 89), 0.9)
                and f.text("下一句|点击继续|点击屏幕继续")
                and self.hits["er_dialog"] < 18
            ):
                return Step("key", "继续乐土对话", tag="er_dialog", settle=1.1)
            return wait("等待乐土关内楼层、战斗或刻印页")
        if self.c.realm_mode == "关内接管":
            return wait("请先进入乐土关内或刻印选择页")
        return self.navigate(f)

    def select(self, f):
        if f.text("购买|重置确认|确认重置|是否选择|放弃|重新挑战|是否刷新|商品|消耗水晶"):
            return stop("刻印页出现额外确认，未执行")
        options = cards(f)
        if not options:
            return wait("乐土刻印候选未读清")
        family = f.text(FAMILY_RE, (354, 45, 614, 138), 0.7)
        family = next((k for k in FAMILIES if family and k in family.label), "")
        true = family == "真我" or any("祝福" in option.summary for option in options)
        if family and family not in self.door_order:
            return stop("当前刻印体系不在允许列表中 · " + family)
        chosen = choose_card(options, self.exclusive if true else self.signs, self.c.realm_fallback)
        if not chosen:
            return stop("没有符合优先级的刻印，已关闭首项兜底")
        proof = f"{family}-{chosen.index}-{chosen.identity}"
        if self.last_card == proof:
            return wait("等待已确认的刻印页关闭")
        if not self.pending:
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
            return wait("刻印内容已变化，取消确认并重新核对")
        confirm = f.text("^(选择刻印|确定刻印|确认选择)$", PICK, 0.8)
        if not confirm or not (
            f.color((1000, 628, 267, 84), (232, 174, 89), (255, 232, 166), 4250) or f.yellow(PICK, 4050)
        ):
            return wait("等待刻印确认按钮点亮")
        return replace(click("确认同一张刻印", confirm, tag="er_confirm", settle=1.17), proof=proof)

    def stage(self, f):
        if f.text("当前刻印|选择刻印|点击继续|对话中|是否|继续挑战|商店购买|放弃挑战|重试"):
            return wait("识别到乐土菜单，已松开战斗按键")
        prompt = f.text(r"^前往(下一层|传送锚点|下一关)?$", (620, 132, 660, 446), 0.78)
        evidence = f.text(
            "请前往|寻找传送|选择传送|已完成挑战|战斗结束|前往下一层|下一层.*(刻印|作战|战斗|挑战)|选择下一层|进入传送门"
        )
        hits = detect(f)
        enemy = any(h.kind == "敌方血条" for h in hits)
        doors = [h for h in hits if h.kind != "敌方血条"]
        if enemy and not prompt:
            return Step("battle", "乐土关内战斗")
        if prompt:
            left = f.text(FAMILY_RE + "|强敌|首领|商店", (0, 143, 515, 407), 0.73)
            family = next((k for k in [*FAMILIES, "首领", "强敌", "商店"] if left and k in left.label), "")
            if not family and self.locked == "首领" and f.text("下一层.*(挑战|作战)"):
                family = "首领"
            if family == "商店":
                return stop("识别到商店门，不进入商店")
            if (
                not family
                or family not in [*self.door_order, "首领", "强敌"]
                or (self.locked and family != self.locked)
            ):
                return wait("门前提示与目标不一致，不交互")
            if not self.c.realm_walk:
                return stop("已关闭自动进门，停在门前")
            return Step("key", "前往下一层 · " + family, tag="er_enter", settle=1.97, proof=family)
        if doors or evidence:
            if not self.c.realm_walk:
                return stop("已关闭自动找门，停在本层结束处")
            door = target(hits, self.door_order, self.locked)
            if not door:
                return wait("尚未看到允许进入的传送门，停止走位")
            if self.moved >= 22:
                return stop("本层找门达到移动上限，已停止")
            front, side = steer(door)
            return Step(
                "walk", "短步接近 · " + door.kind, (front, side), tag="er_walk", proof=door.kind, settle=0.1
            )
        if self.past_fight:
            if f.text("消灭|击败|歼灭|敌人剩余|剩余敌人|限时完成|目标敌人|击杀"):
                return Step("battle", "乐土关内战斗")
            return wait("等待出现传送锚点或新一轮战斗目标")
        return Step("battle", "乐土关内战斗")

    def navigate(self, f):
        if f.text("当前挑战进度"):
            if self.collect:
                return stop("有未完成挑战，未结算、未继续")
            if self.c.realm_mode != "继续已有挑战":
                return stop("已有乐土挑战进度，未覆盖。可改用「继续已有挑战」")
            if a := f.text("^继续挑战$", (812, 422, 421, 202), 0.84):
                return click("继续已有乐土挑战", a, tag="er_continue", settle=2.55)
            return wait("等待继续挑战按钮，不点直接结算")
        if not self.collect:
            party = f.match("er_party", (0, 37, 168, 162), 0.87)
            deep = f.match("er_deep", (103, 463, 424, 216), 0.87)
            if party or deep or (f.text("深层序列") and f.text("普通战斗|减负战斗|支援角色")):
                if self.c.realm_mode != "新开深层序列":
                    return stop("未发现已有乐土挑战，未新开")
                if f.text("消耗|挑战书|体力|是否|重置|解锁|购买|更换装备") or f.match(
                    "er_no_buff", (479, 202, 161, 165), 0.91
                ):
                    return stop("请先核对乐土增益和准备条件")
                if party or f.text("支援角色|助战角色|追忆之证"):
                    expected = normalize(self.c.realm_expected)
                    role_pattern = (
                        r"^[孑子了]遗千星$" if expected == "孑遗千星" else "^" + re.escape(expected) + "$"
                    )
                    if not expected or not f.text(role_pattern, (23, 54, 1181, 545), 0.8):
                        return wait("未核实指定的乐土角色，未开启挑战")
                    if a := f.text("^(出击|开始战斗|战斗开始|开始挑战|开战)$", (891, 578, 389, 142), 0.87):
                        return click("保留现有增益、难度和支援，开始深层序列", a, tag="er_start", settle=2.6)
                    return wait("核对深层序列出击按钮")
                if not self.hits["er_normal"] and (
                    a := f.text("^普通战斗$", (1000, 481, 280, 155), 0.82)
                    or f.match("er_normal", (1000, 481, 280, 155), 0.9)
                ):
                    return click("打开乐土普通战斗准备", a, tag="er_normal", settle=1.5)
                return wait("核对普通战斗与增益")
            if (
                (a := f.text("^深层序列$", (701, 28, 522, 250), 0.8))
                and not self.hits["er_deep"]
                and (hub(f) or self.hits["er_quick"] or f.text("浅层序列"))
            ):
                return click("进入深层序列", a, tag="er_deep", settle=1.52)
            if hub(f) and f.text("快速出击", (988, 522, 292, 198)) and not self.hits["er_quick"]:
                return Step("key", "打开乐土快速出击", tag="er_quick", settle=1.3)
        if bridge(f) and (a := bridge_buttons(f)["出击"]):
            return click("舰桥 → 出击", a, tag="entry", settle=1.15)
        if (f.text("^挑战$|^出击$|^活动$", (307, 12, 778, 198)) or self.hits["entry"]) and not self.hits[
            "er_open"
        ]:
            a = f.text("^往世乐土$", (4, 89, 1272, 599), 0.8) or f.match("er_entry", (0, 85, 1280, 621), 0.82)
            if a:
                return click("进入往世乐土", a, tag="er_open", settle=2.05)
            if not self.hits["er_tab"] and (tab := f.text("^挑战$", (510, 15, 442, 199), 0.78)):
                return click("选择挑战页签", tab, tag="er_tab", settle=1.15)
        return wait("等待往世乐土入口或对应关内画面")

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
