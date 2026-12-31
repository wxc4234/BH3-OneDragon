# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Open-world adventure tasks. One transaction ends at the bridge for a fresh BP check."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

import cv2
import numpy as np

from .config import ADVENTURE_REWARDS, ADVENTURE_WORLDS, Config
from .flow import Step, back, click, finish, stop, wait
from .inspect import bridge, bridge_buttons
from .vision import Frame, Hit, normalize, template

WORLDS = dict(zip(("sakura", "hq", "apho", "apho2"), ADVENTURE_WORLDS[1:], strict=True))
ITEMS = dict(
    zip(ADVENTURE_REWARDS, ("crystal", "ae", "core", "skill", "lens", "phase", "shard"), strict=True)
)
BOARD = (0, 545, 195, 175)
LITE = (1004, 505, 276, 119)
DETAIL = (309, 68, 670, 537)
CONFIRM = (432, 490, 435, 145)
SLOTS = (8, 122, 1263, 485)
UNSAFE = (
    r"快捷购买|充值|购买|补充体力|体力药|支付|兑换|星石|花费.{0,7}水晶|水晶不足|"
    r"补足|不足请|使用.{0,8}(?:水晶|金币|代币)|(?:券|次数|体力)不足|没有足够|"
    r"放弃委托|放弃任务|重置委托|刷新确认|权限激活确认|激活权限|解锁地图|更换地图"
)
TITLE = r"^(?:一键减负|冒险委托(?:一键减负|减负|加速)?|委托减负|加速完成)$"
CANDIDATES = r"接取冒险委托|从(?:下面三个候选|以下委托)中选择一个"
BOARD_TEXT = r"^选择(?:委托)?$"
LITE_TEXT = r"^一键减负(?:[（(]?[0-5][)）]?)?$"
BATCH = (
    r"全部|所有|批量|全选|[二两三四五六七八九十](?:个|项|份|单|条|张)|"
    r"[×xX*][2-9]|(?:消耗|使用|需要).{0,4}[2-9](?:张|个|份|次|加速|委托|冒险|休假)|"
    r"[2-9](?:个|项|份|单|条|张)(?:任务|委托|加速|休假|冒险)"
)


def board_world(f: Frame) -> str:
    matches = [(hit.score, k) for k in WORLDS if (hit := f.match("ow_board_" + k, BOARD, 0.82))]
    return max(matches)[1] if matches else ""


def menu_world(f: Frame) -> str:
    if f.text("冒险委托", (124, 53, 318, 185)):
        if f.match("ow_menu_hq", (343, 0, 856, 389), 0.8):
            return "hq"
        if f.icon("ow_menu_sakura|ow_menu_sakura2", (395, 51, 468, 440), 0.83):
            return "sakura"
    if f.match("ow_menu_apho", (140, 401, 678, 319), 0.82):
        return "apho"
    if f.match("ow_menu_apho2", (124, 0, 100, 87), 0.85) and f.text("月之环|查看委托|委托室"):
        return "apho2"
    return ""


def label(f: Frame):
    if f.text(CANDIDATES, (0, 50, 482, 143)):
        return "冒险委托 · 接取"
    if f.text(TITLE, (396, 55, 488, 141)) and f.text("减负|加速|委托任务奖励", DETAIL):
        return "冒险委托 · 减负"
    if world := board_world(f):
        return "冒险委托 · " + WORLDS[world]
    if world := menu_world(f):
        return "开放世界 · " + WORLDS[world]
    if f.match("ow_map_select", (1045, 310, 235, 330), 0.85):
        return "开放世界 · 地图选择"
    return ""


def _arrows(f, world):
    # The yellow double arrows on individual cards are distinct from the bulk action.
    image, _ = template("ow_full_" + world)
    heat = cv2.matchTemplate(f.crop(SLOTS), image, cv2.TM_CCOEFF_NORMED)
    points = []
    h, w = image.shape[:2]
    for _ in range(6):
        _, score, _, (x, y) = cv2.minMaxLoc(heat)
        if not np.isfinite(score) or score < 0.89:
            break
        points.append(Hit("单项加速", (SLOTS[0] + x, SLOTS[1] + y, w, h), score))
        heat[max(0, y - h) : y + h, max(0, x - w) : x + w] = -1
    return sorted(points, key=lambda p: (p.xy[0], p.xy[1]))


def _counts(f, roi):
    result = set()
    for h in f.words:
        if h.score < 0.82 or not h.inside(roi):
            continue
        s = normalize(h.label)
        for expr in (
            r"(?:待完成|未完成|可减负|待减负|已接取|本次减负|减负数量|一键减负)(?:的?冒险)?(?:委托)?(?:数量)?[:(×x]?([0-9]+)(?!\d)",
            r"([0-9]+)(?:个|项|份|单|条)(?:未完成的?|已接取的?)?(?:冒险)?委托",
            r"(?:完成|减负|加速)(?:共计?|所有)?([0-9]+)(?:个|项|份|单|条)",
            r"(?:使用|消耗)?(?:冒险委托|委托)?(?:休假|加速|减负)券[:×x*]([0-9]+)",
            r"(?:使用|消耗)([0-9]+)(?:张|个)?(?:冒险委托|委托)?(?:加速|休假|减负)券",
        ):
            result.update(int(n) for n in re.findall(expr, s, re.IGNORECASE))
    return result


def _lit(f, h, minimum=800):
    x, y = h.xy
    area = (max(0, x - 75), max(0, y - 26), 150, 52)
    return f.yellow(area, minimum) or f.color(area, (0, 156, 211), (97, 240, 255), minimum)


def _skip(note):
    return Step("return", note, tag="unconfirmed")


def _pick(f, world, preferred):
    buttons = [
        h
        for h in f.words
        if h.inside((50, 600, 1180, 105))
        and re.fullmatch("接取(?:委托)?|接受", h.label)
        and h.score >= 0.81
        and _lit(f, h)
    ]
    if not buttons or len(buttons) > 3:
        return None
    buttons.sort(key=lambda h: h.xy[0])
    for name in dict.fromkeys([preferred, *ITEMS]):
        if world == "sakura" and ITEMS[name] == "crystal":
            continue
        if icon := f.match(f"ow_{world}_{ITEMS[name]}", (20, 510, 1240, 110), 0.84):
            aligned = [b for b in buttons if abs(b.xy[0] - icon.xy[0]) < 174]
            if len(aligned) == 1:
                return aligned[0], name
    return buttons[0], "首个可接选项"


class Adventure:
    def __init__(self, config: Config):
        self.conf = config
        self.hits = Counter()
        self.world = ""
        self.proof = ""
        self.one_on_board = False

    def commit(self, step: Step):
        self.hits[step.tag] += 1
        if step.tag == "ow_world":
            self.world = step.proof
        if step.tag in {"ow_lite", "ow_one"}:
            self.proof = step.proof
            self.one_on_board = step.tag == "ow_lite" and self.proof.endswith("|single")

    def decide(self, f: Frame, outcome: str):
        if f.text(UNSAFE, confidence=0.62):
            return stop("冒险委托出现补充、购买或权限提示，未继续")
        if outcome:
            if bridge(f):
                return Step("done", outcome)
            if f.text(r"是否|确定要|^确认$|^确定$", DETAIL):
                return stop("返回时遇到额外确认，请手动处理")
            return back(f)
        if f.text("委托回收|舰团奖池|委托申请次数|模拟作战室|材料远征减负|挑战之星|战场减负"):
            return stop("不在开放世界，未执行减负")
        if self.hits["ow_reward"]:
            if bridge(f) or board_world(f) or menu_world(f):
                return finish("已核对 1 单冒险委托奖励")
            return wait("等待单项奖励窗口关闭")
        if self.hits["ow_confirm"]:
            if f.text("是否|消耗|减负确认|使用.{0,7}券", DETAIL):
                return stop("已经确认过一单，不重复消耗")
            if f.text("委托任务奖励|冒险委托奖励|减负成功|^获得奖励$|^领取成功$", (313, 52, 646, 450)):
                if ok := f.text("^(确定|确认|领取|知道了|收下)$", CONFIRM, 0.82):
                    return click("收取本单冒险委托奖励", ok, tag="ow_reward", settle=1.2)
                if f.text("点击(任意|空白)", (92, 370, 1120, 335)):
                    return click("收起本单委托奖励", (112, 432), tag="ow_reward")
            return wait("等待本单冒险委托奖励，不重复减负")
        if self.hits["ow_lite"] or self.hits["ow_one"]:
            return self.confirm_lite(f)
        if f.text("接取该冒险委托|确认接取该委托", (280, 183, 716, 263)):
            if not self.hits["ow_pick"] or not self.conf.adventure_accept or self.hits["ow_accept"]:
                return stop("未能核实本次接取来源，未扣体力")
            if f.text("水晶|星石|代币|金币|加速券|休假券", (280, 183, 716, 263)):
                return stop("接取费用不是单独的体力，已停止")
            ok = f.text("^(确定|确认|接取|确认接取)$", (658, 424, 325, 142), 0.83)
            if ok and _lit(f, ok) and f.text("体力", (261, 194, 757, 249), 0.8):
                return click("仅用当前体力接取一单", ok, tag="ow_accept", settle=1.7)
            return wait("等待核对单项接取和体力提示")
        if f.text(r"是否|确定要|提示信息|消耗体力|消耗.{0,8}券|本次消耗", (267, 105, 731, 409)):
            return stop("未识别的冒险委托确认，未继续")
        if f.text("^(周结算奖励|轮次结算奖励|轮次结算)$", (302, 55, 691, 261)):
            if self.hits["ow_enter"] and (ok := f.text("^(确定|确认|领取)$", (428, 435, 421, 208), 0.84)):
                return click("确认上一轮开放世界结算", ok, tag="ow_previous", settle=1.2)
            return wait("等待上轮结算奖励")
        if f.text(CANDIDATES, (0, 50, 482, 143)):
            if not self.hits["ow_choose"] or not self.conf.adventure_accept:
                return stop("请先回到委托列表，不接来源不明的委托")
            if self.hits["ow_pick"]:
                return wait("等待接取结果，不重复接单")
            if picked := _pick(f, self.world, self.conf.adventure_reward):
                btn, name = picked
                return click("选择 1 单冒险委托 · " + name, btn, tag="ow_pick", settle=1.3)
            return wait("未识别可接取按钮，不刷新报酬")
        if f.match("ow_map_select", (1045, 310, 235, 330), 0.85):
            return _skip("请在游戏中选好本周地图，不更换开放世界")
        world = board_world(f)
        menu = "" if world else menu_world(f)
        if key := world or menu:
            if self.conf.adventure_world not in ("沿用当前", WORLDS[key]):
                return _skip(f"当前为{WORLDS[key]}，不切换至其他地图")
            if self.world and key != self.world:
                return stop("委托地图发生变化，已停止")
            if not self.world:
                return Step("mark", f"核对地图 · {WORLDS[key]}", tag="ow_world", proof=key)
        if world:
            return self.board(f)
        if menu and not self.hits["ow_board"]:
            if menu == "apho2":
                target = f.text("^查看委托$", (676, 283, 403, 215), 0.81)
            elif menu == "apho":
                target = f.text(r"^(冒险)?委托(?:QUEST)?$|^QUEST$", (692, 589, 227, 131), 0.8)
            else:
                target = (254, 264) if menu == "hq" else (267, 367)
            if target:
                return click("打开" + WORLDS[menu] + "冒险委托", target, tag="ow_board", settle=1.6)
            return wait("等待本世界的委托入口，未进入战斗")
        if bridge(f):
            if self.hits["entry"]:
                return wait("等待出击菜单")
            if hit := bridge_buttons(f).get("出击"):
                return click("舰桥 → 出击", hit, tag="entry", settle=1.15)
        if not self.hits["ow_enter"] and (self.hits["entry"] or f.text("^出击$", (369, 35, 412, 133))):
            if hit := f.text("^开放世界$", (16, 306, 303, 206), 0.83):
                return click("进入开放世界", (hit.xy[0], hit.xy[1] - 45), tag="ow_enter", settle=2.7)
            if not self.hits["ow_tab"] and (hit := f.text("^出击$", (395, 34, 316, 136), 0.82)):
                return click("选择出击页签", hit, tag="ow_tab", settle=1.1)
        return wait("等待开放世界或冒险委托列表")

    def board(self, f: Frame):
        if f.text("本轮委托已完成|本轮委托全部完成|委托已全部完成|本轮已完成|暂无可接取的委托|下轮开启"):
            return finish("本轮没有待处理的冒险委托")
        if f.match("ow_activate_" + self.world, (318, 136, 651, 205), 0.86):
            if self.hits["ow_open"] or not self.conf.adventure_accept:
                return _skip("本轮委托尚未开启，保留现有地图")
            if (ok := f.text("^(点击)?开启(委托|冒险委托)?$", (414, 293, 457, 133), 0.8)) and _lit(f, ok):
                return click("开启当前地图本轮委托", ok, tag="ow_open", settle=1.5)
            return _skip("未核实本轮开启按钮，不变更地图权限")
        arrows = _arrows(f, self.world)
        counts = _counts(f, (102, 54, 1178, 572))
        lite = f.text(LITE_TEXT, LITE, 0.83) or f.local_text(LITE_TEXT, LITE, confidence=0.85)
        choices = sorted(
            (h for h in f.words if h.inside(SLOTS) and h.score >= 0.81 and re.fullmatch(BOARD_TEXT, h.label)),
            key=lambda h: h.xy[0],
        )
        if len(counts) > 1 or (counts and next(iter(counts)) < len(arrows)):
            return _skip("委托数量与卡片不一致，保留剩余委托")
        if len(arrows) > 5 or any(n > 5 for n in counts):
            return _skip("无法核对本轮委托数量")
        if lite and _lit(f, lite) and (counts == {1} or (not counts and len(arrows) == 1)):
            verified = counts == {1} or len(choices) == 4
            proof = f"{self.world}|{len(arrows)}|{sorted(counts)}|" + ("single" if verified else "verify")
            return replace(click("一键减负 · 只处理 1 单", lite, tag="ow_lite", settle=1.45), proof=proof)
        if arrows:
            # If several are pending, never press the button that could finish the whole board.
            proof = f"{self.world}|{len(arrows)}|{sorted(counts)}"
            return replace(
                click("只查看首张委托的单项加速", arrows[0], tag="ow_one", settle=1.2), proof=proof
            )
        if self.hits["ow_pick"]:
            return wait("已选一单，等待单项减负入口，不再接取")
        if (counts and counts != {0}) or (lite and _lit(f, lite) and not counts):
            return _skip("不能确认只减负一单，未点批量按钮")
        if not self.conf.adventure_accept:
            return _skip("没有能单独减负的已接委托，未接新单")
        if choices and not self.hits["ow_choose"]:
            return click("查看一份冒险委托候选", choices[0], tag="ow_choose", settle=1.35)
        return wait("等待可接取或可单独减负的委托")

    def confirm_lite(self, f: Frame):
        if not f.text(TITLE, (396, 55, 488, 141), 0.82):
            return wait("等待冒险委托的单项减负确认")
        if f.text("水晶|金币|体力|代币|购买|付费|钻石|" + BATCH, DETAIL, 0.63):
            return stop("出现批量减负或额外消耗，未确认")
        counts = _counts(f, DETAIL)
        if counts and counts != {1}:
            return stop("无法核实只减负 1 单，未确认")
        if not self.one_on_board and counts != {1}:
            return stop("没有明确显示只处理 1 单，未确认")
        ok = f.text(r"^(确认|确定|确认减负|减负|一键减负|加速完成|确定减负)$", CONFIRM, 0.84)
        if not ok or not _lit(f, ok) or not f.text("减负|加速|休假券", DETAIL, 0.78):
            return wait("等待核验减负方式和确认按钮")
        return replace(
            click("确认本次只减负 1 单", ok, tag="ow_confirm", settle=1.7),
            proof=f"{self.proof}|{sorted(counts)}|{ok.label}",
        )
