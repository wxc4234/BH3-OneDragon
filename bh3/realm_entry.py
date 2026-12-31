# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Elysian Realm entrance and preparation. Every transition needs fresh UI evidence."""

from __future__ import annotations

import re
import time
from dataclasses import replace
from hashlib import sha256

from .config import REALM_AUTO, REALM_CHECK, REALM_NEW, REALM_RESUME
from .flow import Step, click, is_signin, stop, wait
from .inspect import bridge, bridge_buttons, monthly
from .realm_buffs import PAIR, BuffPlan
from .realm_party import CAPTION, DETAILS, back_arrow, portrait_picker, ready_confirm, role_pattern, slot_one
from .vision import normalize

CONTINUE = r"^[继繼][续續]挑[战戰]$"
QUICK = (976, 515, 304, 205)
LITE = (779, 510, 256, 118)
NORMAL = (1035, 510, 245, 118)
START = (897, 591, 383, 129)
SLOT = (22, 66, 275, 154)
PICKER = (
    r"选择出战(?:角色|女武神|装甲)|选择女武神|女武神选择|选择装甲|装甲选择|角色选择|选择角色|更换出战角色"
)
RISK_ACTION = (
    r"是否|确认放弃|直接结算确认|确认(?:直接)?结算|放弃挑战|重置|清除进度|替换进度|覆盖|确认退出|"
    r"购买|支付|需要消耗|消耗体力|消耗.{0,6}水晶|解锁确认|使用道具|确认更换装备"
)
RISK = RISK_ACTION + r"|挑战书"
# The other challenge cards remain visible when navigating to the Realm. Their ticket
# balance is not a payment request. Only the two sortie navigation actions may ignore it.
CHALLENGE_TAB = (510, 15, 442, 199)
TICKET_AREA = (938, 566, 342, 130)
MENU_PROMPT = (
    r"确认|确定|取消|消耗|扣除|使用挑战书|使用虚境挑战书|不足|购买|支付|放弃|重置|直接结算|继续挑战|"
    r"当前挑战进度|开始战斗|选择刻印|前往兑换|^提示$|^返回游戏$"
)
ROLE_GUARD = r"未解锁|尚未拥有|无法出战|无法使用|不可出战|尚未获得|解锁角色|体验卡|试用卡"
LITE_LABEL = r"^减负(?:战斗|出击)$"
LITE_LOCKED = r"减负(?:战斗|模式|次数)?(?:不可用|未开启|未解锁|已用尽|已耗尽|已用完|次数不足|暂不可用)"
# A cropped 开始 is also used in other menus. It is only meaningful with a verified deep screen.
BATTLE_LABEL = r"^(?:普通战斗|开始战斗|普通出击)$"


def ticket_counter(f, hit):
    """Require the neighboring mode's counter, its position and the PC sortie tabs."""
    if not hit.inside(TICKET_AREA) or "挑战书" not in hit.label:
        return False
    if not f.text("^挑战$", CHALLENGE_TAB, 0.78) or not (
        f.text("^(出击|活动)$", (375, 35, 660, 148), 0.78)
        or f.text("^(万象虚境|记忆战场)$", (0, 554, 1050, 146), 0.78)
    ):
        return False
    if re.search(RISK_ACTION, hit.label) or re.search(
        "使用|花费|需要|兑换|补充|扣减|消耗|付费|不足|确认", hit.label
    ):
        return False
    if re.search(r"\d+/\d+", hit.label):
        return True
    # The detector can split the balance into a second box on the same baseline.
    x, _, width, _ = hit.rect
    return any(
        w.score >= 0.72
        and w.inside(TICKET_AREA)
        and abs(w.xy[1] - hit.xy[1]) <= 14
        and -12 <= w.rect[0] - (x + width) <= 48
        and re.fullmatch(r"[:(]?\d+/\d+\)?", w.label)
        for w in f.words
    )


def entry_stop(hit):
    # Log a known category and normalized location only. Never copy arbitrary OCR text.
    reason = next(
        (
            s
            for s in (
                "购买",
                "支付",
                "消耗",
                "放弃",
                "重置",
                "覆盖",
                "结算",
                "退出",
                "挑战书",
                "取消",
                "确定",
            )
            if s in hit.label
        ),
        "额外确认",
    )
    x, y = hit.xy
    return stop(f"乐土入口检测到「{reason}」提示（{x}, {y} · OCR {hit.score:.0%}），保留当前位置")


def lite_party(f):
    """The PC lite party screen includes a permanent rules column on the right."""
    return bool(
        f.text(r"^.{0,2}减负战斗说明$", (565, 51, 555, 98), 0.78)
        and f.text(r"^[>›》»▶]?出战位$", SLOT, 0.80)
        and f.text("^支援位[12]?$", (235, 89, 375, 153), 0.78)
        and f.text("^开始战斗$", START, 0.84)
    )


def hub(f):
    if lite_party(f):
        return False
    return bool(
        f.text("命定的歧路|装甲强化|追忆之皿", (1048, 112, 232, 461), 0.73)
        or (f.text("往世乐土|深层序列") and f.text("快速出击", QUICK))
    )


def shallow_page(f):
    # The sequence menu may show both names. Only its Deep Sequence card is actionable.
    shallow = f.text("浅层序列|序列[:：](?:安全|普通|危险)")
    return bool(
        shallow
        and not (
            f.text("^深层序列$", (701, 28, 522, 250), 0.8)
            and not f.text("当前挑战进度|继续挑战|出战位|支援位|开始战斗|选择刻印|普通战斗|减负战斗")
        )
    )


def has_progress(f):
    return bool(
        f.text("当前挑战进度|已有未完成的挑战|未完成的乐土挑战|当前序列进度")
        or (f.text(CONTINUE, (791, 396, 482, 260), 0.77) and f.text("直接结算", (364, 390, 505, 270)))
    )


def deep_page(f, reached=False):
    badge = f.match("er_deep", (103, 463, 424, 216), 0.89)
    header = f.text("深层序列")
    if not (badge or header or reached):
        return False
    controls = f.text("普通战斗|减负战斗|选择增益|增益负荷|增益效果|未选择增益")
    start = (
        f.text(LITE_LABEL, LITE, 0.8)
        or f.text(BATTLE_LABEL, NORMAL, 0.8)
        or f.match("er_lite", LITE, 0.94)
        or f.match("er_normal", NORMAL, 0.93)
    )
    return bool(controls or start) and bool(badge or header or (reached and controls and start))


def party_page(f, reached=False):
    role = f.text(r"^(?:出战位|支援位|当前挑战角色|出战角色|支援角色|助战角色|追忆之证)[12]?$")
    banner = f.match("er_party", (0, 37, 168, 162), 0.91)
    contextual = reached or f.text("深层序列") or (banner and f.text("追忆之证")) or lite_party(f)
    return bool(contextual and (role or (banner and f.text("开始战斗|^开战$", START))))


def picker_page(f):
    return bool(
        f.text(PICKER, (0, 0, 1280, 231), 0.77)
        or (f.text("角色详细|角色详情", (742, 543, 538, 177)) and f.text("^确定队伍$|^选用$|^出战$", START))
    )


def close_entrance_notice(f):
    """Dismiss only an identified informational page. Never claim a pending reward."""
    if f.text("是否|购买|放弃|重置|消耗|支付|退出|直接结算"):
        return None
    if (f.text("游戏公告|活动公告|登录公告|公告详情", (0, 0, 1192, 234)) or is_signin(f) or monthly(f)) and (
        x := f.match("close", (804, 0, 476, 234), 0.90)
    ):
        return click("关闭登舰提示，保留待领奖励", x, tag="er_notice", settle=1.1)
    if f.text("关卡效果变化|关卡效果更新|深层序列效果变化", (295, 15, 714, 201), 0.78):
        button = f.text(
            "^(?:知道了|确定|确认|关闭|我知道了|点击(?:任意处|空白处|任意位置)(?:关闭|继续))$",
            (343, 375, 616, 336),
            0.82,
        )
        if button:
            return click("关闭乐土关卡效果说明", button, tag="er_update", settle=1.25)
        return wait("等待乐土关卡效果说明的关闭按钮")
    return None


def battle_entry(f):
    """Prefer the left lite button, without treating a cropped or disabled label as available."""
    lite = f.text(LITE_LABEL, LITE, 0.82) or f.match("er_lite", LITE, 0.94)
    locked = f.text(LITE_LOCKED) or f.text("未解锁|已用尽|暂不可用|未开启|次数不足", LITE)
    if not lite and not locked:
        lite = f.local_text(LITE_LABEL, LITE, confidence=0.83)
    if lite and not locked:
        x, y = lite.xy
        # The available button is gold, the locked variant has a grey background.
        locked = f.grey((x - 53, y - 19, 106, 38), 1750)
        if not locked:
            return click("打开乐土减负战斗准备", lite, tag="er_lite", settle=1.5)
    if not locked and (f.text("减负", (756, 492, 524, 158), 0.55) or f.match("er_lite", LITE, 0.79)):
        return wait("减负战斗按钮未读清，暂不选择普通战斗")
    normal = f.text(BATTLE_LABEL, NORMAL, 0.84)
    if not normal and not f.text("减负|结算|消耗", NORMAL):
        normal = f.match("er_normal", NORMAL, 0.93)
    if normal and not f.grey((normal.xy[0] - 53, normal.xy[1] - 19, 106, 38), 1750):
        return click("未发现可用减负入口，打开普通战斗准备", normal, tag="er_normal", settle=1.5)
    return wait("等待可用的减负战斗或普通战斗入口")


class RealmEntry:
    def __init__(self, config, hits, *, collect=False, open_only=False):
        self.c = config
        self.hits = hits
        self.collect = collect
        self.open_only = open_only
        self.buffs = BuffPlan()
        self.last_roster = ""
        self.role_picked = False
        self.role_confirmed = False
        self.pc_slot = ""
        self.pc_confirmed = ""
        self.confirmed_at = 0.0

    @property
    def slot_proof(self):
        return "lite:1:" + normalize(self.c.realm_expected)

    def commit(self, d):
        self.buffs.commit(d)
        if d.tag == "er_slot":
            self.pc_slot = d.proof if d.proof == self.slot_proof else ""
            self.pc_confirmed = ""
        elif d.tag == "er_role_pick":
            self.role_picked = True
        elif d.tag == "er_role_ok":
            self.role_confirmed = True
            if self.pc_slot and d.proof == self.pc_slot:
                self.pc_confirmed = d.proof
                self.confirmed_at = time.monotonic()
        elif d.tag == "er_role_scroll":
            self.last_roster = d.proof

    def menu(self, f):
        """Common navigation shared by challenge, open-only, and weekly rewards."""
        if bridge(f):
            if self.hits["entry"]:
                return wait("等待出击菜单，不重复点击")
            if a := bridge_buttons(f)["出击"]:
                return click("舰桥 → 出击", a, tag="entry", settle=1.15)
        if target := self.sortie(f):
            return target
        if not any(
            self.hits[k]
            for k in ("entry", "er_open", "er_home", "er_quick", "er_deep", "er_lite", "er_normal")
        ) and (
            f.text("家园小队|家园商店|邮件数|快捷删除|舰团贡献|舰团奖池|作战任务|每日历练值|先锋凭证")
            and not f.text("领取奖励|确认|确定|提交|出战|选择刻印")
            and (home := f.icon("home|home_alt", (0, 0, 375, 150), 0.90))
        ):
            return click("返回舰桥，准备进入往世乐土", home, tag="er_home", settle=1.35)
        return wait("等待往世乐土入口或对应关内画面")

    def sortie(self, f):
        if self.hits["er_open"] or not (
            f.text("^挑战$|^出击$|^活动$|^主线$", (307, 12, 778, 198)) or self.hits["entry"]
        ):
            return None
        a = f.text("^往世乐土$", (4, 89, 1272, 599), 0.8) or f.match("er_entry", (0, 85, 1280, 621), 0.85)
        tab = not self.hits["er_tab"] and f.text("^挑战$", CHALLENGE_TAB, 0.78)
        if a or tab:
            if modal := f.text(MENU_PROMPT, confidence=0.62):
                return entry_stop(modal)
            if a:
                return click("进入往世乐土", a, tag="er_open", settle=2.05)
            return click("选择挑战页签", tab, tag="er_tab", settle=1.15)
        return None

    def check_current(self, f):
        """Limit preparation checks to the PC lite party and its portrait selector."""
        if not normalize(self.c.realm_expected):
            return stop("未指定出战角色，已停止核对")
        if f.text(
            RISK + "|继续挑战|直接结算|消耗体力|选择刻印|放弃|^取消$|^确认$|^确定$|^提示$", confidence=0.62
        ):
            return stop("出战位核对期间发现额外提示，保留当前位置")
        if portrait_picker(f):
            return self.pick_role(f)
        if lite_party(f):
            return self.prepare_party(f)
        return wait("等待减负战斗准备或出战选角页，未操作其他界面")

    def navigate(self, f):
        if f.text(RISK, confidence=0.62):
            # Inspect every match. A high-confidence balance must never hide a second dialog.
            for hit in f.words:
                if hit.score >= 0.62 and re.search(RISK, hit.label) and not ticket_counter(f, hit):
                    return entry_stop(hit)
            # Never fall through to progress, buffs, party selection or combat on this exception.
            return self.sortie(f) or wait("等待出击菜单切换，不重复点击")
        # A restart in the shared PC selector must recover its parent before confirming anything.
        if (
            not self.collect
            and not self.open_only
            and self.c.realm_mode in (REALM_AUTO, REALM_NEW)
            and (self.pc_slot or self.hits["er_picker_back"] or portrait_picker(f) or lite_party(f))
        ):
            return self.check_current(f)
        if notice := close_entrance_notice(f):
            return notice
        if self.collect:
            return self.menu(f)
        if has_progress(f):
            if self.open_only:
                return Step("done", "已打开乐土挑战进度，未继续或结算")
            if self.c.realm_mode not in (REALM_AUTO, REALM_RESUME):
                return stop("已有乐土挑战进度，未覆盖。可改用「自动挑战」或「继续已有挑战」")
            if f.text("^(?:确定|确认|取消|重新挑战)$", (255, 206, 796, 405), 0.77):
                return stop("已有挑战上出现其他确认框，未继续或结算")
            if a := f.text(CONTINUE, (812, 422, 421, 202), 0.84):
                return click("继续已有乐土挑战", a, tag="er_continue", settle=2.55)
            return wait("等待继续挑战按钮，不点直接结算")
        if f.text("直接结算|继续挑战|结束本次挑战|放弃当前进度"):
            return wait("等待核实已有进度，保留当前挑战")
        battle_selected = bool(self.hits["er_lite"] or self.hits["er_normal"])
        picker = picker_page(f) and bool(
            self.hits["er_slot"] or battle_selected or f.text("深层序列|往世乐土")
        )
        party = party_page(f, battle_selected)
        deep = deep_page(f, bool(self.hits["er_deep"]))
        if picker or party or deep:
            if self.open_only:
                page = "出战准备" if party or picker else "深层序列"
                return Step("done", "已打开往世乐土 · " + page + "，未开战")
            if self.c.realm_mode not in (REALM_AUTO, REALM_NEW):
                return stop("未发现已有乐土挑战，未新开")
            if f.text("确认消耗|^消耗$|将消耗|挑战书|体力|是否|重置|购买|支付|直接结算|放弃挑战"):
                return stop("乐土准备界面出现消耗或进度提示，未开战")
            if not normalize(self.c.realm_expected):
                return stop("没有指定乐土出战角色，未开战")
            if picker:
                return self.pick_role(f)
            if party:
                return self.prepare_party(f)
            return self.prepare_deep(f)
        if (a := f.text("^深层序列$", (701, 28, 522, 250), 0.8)) and (
            hub(f) or self.hits["er_quick"] or f.text("浅层序列")
        ):
            if self.hits["er_deep"]:
                return wait("等待深层序列关卡页面")
            return click("进入深层序列", a, tag="er_deep", settle=1.52)
        if hub(f) and f.text("快速出击", QUICK, 0.76):
            if self.hits["er_quick"]:
                return wait("等待快速出击菜单")
            return Step("key", "打开乐土快速出击", tag="er_quick", settle=1.3)
        return self.menu(f)

    def prepare_deep(self, f):
        if self.hits["er_lite"] or self.hits["er_normal"]:
            mode = "减负" if self.hits["er_lite"] else "普通"
            return wait(f"已选择{mode}战斗，等待出战准备")
        if f.text("增益负荷超出"):
            return stop("战前增益负荷超限，未继续操作")
        if f.text("增益负荷已达上限") or f.match("er_buff_limit", (486, 300, 318, 113), 0.91):
            return wait("已到增益上限，等待提示消失后复核勾选")
        if f.text("^(?:确认|确定|取消|知道了|使用|重试)$", (245, 132, 821, 518), 0.72):
            return stop("战前增益页出现其他确认框，未开战")
        result = self.buffs.decide(f, self.c.realm_auto_buff)
        if isinstance(result, Step):
            return result
        action = battle_entry(f)
        if result and action.op == "click":
            return replace(action, proof=PAIR, note="增益 15 + 15 已核实 · " + action.note)
        return action

    def prepare_lite_slot(self, f, expected):
        # Only the player card is at the far left. No names are printed on the PC party cards.
        slot = f.text(r"^[>›》»▶]?出战位$", (57, 108, 148, 101), 0.82)
        start = f.text("^开始战斗$", START, 0.87)
        if not (
            slot
            and start
            and (
                f.match("er_party", (0, 37, 168, 162), 0.91) or f.text("^追忆之证$", (0, 509, 272, 128), 0.79)
            )
        ):
            return wait("等待完整的减负出战位、追忆之证和开战按钮")
        if f.text(ROLE_GUARD + "|未选择|请选择|更换角色|选择角色", (6, 176, 214, 363), 0.7):
            return stop("出战位为空或角色不可用，未开战")
        if self.pc_confirmed:
            if (
                self.pc_confirmed != self.slot_proof
                or self.pc_slot != self.pc_confirmed
                or time.monotonic() - self.confirmed_at > 12
            ):
                return stop("出战角色已变化或核对已过期，未开战")
            if not f.color(START, (225, 134, 28), (255, 251, 167), 2700):
                return wait("已核实 1 号位，等待开始战斗按钮点亮")
            if self.c.realm_mode == REALM_CHECK:
                return Step(
                    "done",
                    f"已核实减负出战位 · 1 号位 {expected} · 停在开战前",
                    tag="er_checked",
                    proof=self.slot_proof,
                )
            return replace(
                click(
                    f"已复核减负出战位 · 1 号位 {expected}，开始深层序列", start, tag="er_start", settle=2.6
                ),
                proof=self.slot_proof,
            )
        if self.hits["er_slot"] or self.role_confirmed:
            return wait("等待切换至选角页，未重复点击出战位")
        return replace(
            click(
                "打开减负战斗出战位，核对" + expected,
                (slot.xy[0], slot.xy[1] + 236),
                tag="er_slot",
                settle=1.15,
            ),
            proof=self.slot_proof,
        )

    def prepare_party(self, f):
        expected = normalize(self.c.realm_expected)
        if lite_party(f):
            return self.prepare_lite_slot(f, expected)
        if f.text("未选择出战女武神|请先选择出战角色|未选择出战角色", (289, 163, 728, 294)):
            if self.hits["er_no_role"]:
                return wait("等待缺少出战角色提示关闭")
            if a := f.text("^(?:确定|知道了|去选择)$", (376, 372, 535, 243), 0.86):
                return click("打开乐土出战角色选择", a, tag="er_no_role", settle=0.9)
            return wait("等待出战角色提示")
        slot = f.text(r"^出战位$|^当前挑战角色$|^出战角色$", SLOT, 0.80)
        support = f.text("^支援位$|^支援角色$|^助战角色$", (235, 70, 955, 230), 0.80)
        right = min(376, support.xy[0] - 76 if support else 376)
        role_box = (12, 158, right - 12, 460)
        role = f.text(role_pattern(expected), role_box, 0.82)
        if role:
            if f.text(ROLE_GUARD, role_box):
                return stop("出战位角色不可用，未解锁或使用道具")
            if self.role_picked and not self.role_confirmed and (ok := f.text("^确定队伍$", START, 0.86)):
                return replace(
                    click("确认乐土出战位 · " + expected, ok, tag="er_role_ok", settle=1.15), proof=expected
                )
            if a := f.text("^(?:出击|开始战斗|战斗开始|开始挑战|开战)$", START, 0.87):
                return replace(
                    click("已核实乐土出战位 · " + expected + "，开始深层序列", a, tag="er_start", settle=2.6),
                    proof=expected,
                )
            return wait("已核实出战位，等待深层序列开战按钮")
        if self.hits["er_slot"] or self.role_picked:
            return wait("正在复核乐土出战位，未重复选角或开战")
        change = f.text(
            "^(?:更换角色|选择角色|更换装甲|更换女武神|选择女武神|选择出战角色)$", (0, 184, 349, 441), 0.85
        )
        if change or slot:
            point = change.xy if change else (slot.xy[0], slot.xy[1] + 236)
            return click("打开乐土出战位，查找" + expected, point, tag="er_slot", settle=1.15)
        return wait("未核实指定的乐土角色，未开启挑战")

    def pick_portrait(self, f, expected):
        if f.text(ROLE_GUARD + "|支援角色选择|选择支援|队伍预设|确定更换|保存编队|预设队伍", confidence=0.67):
            return stop("选角页存在锁定、支援或预设提示，未确认队伍")
        if not slot_one(f, expected):
            return wait("等待核实当前 1 号位 · " + expected + "，不按头像顺序猜测角色")
        button = ready_confirm(f)
        if not button:
            return wait("等待确定队伍按钮点亮")
        if not self.pc_slot:
            if self.hits["er_picker_back"] or self.hits["er_slot"]:
                return wait("等待返回乐土减负准备，未确认其他模式的队伍")
            if arrow := back_arrow(f):
                return replace(
                    click("从选角页返回，核对是否为乐土减负战斗", arrow, tag="er_picker_back", settle=1.2),
                    proof="back:1:" + expected,
                )
            return wait("已识别 1 号位，等待选角页的返回箭头")
        if self.pc_slot != self.slot_proof:
            return stop("指定角色发生变化，未确认队伍")
        return replace(
            click(f"已核实 1 号位 · {expected}，确定队伍", button, tag="er_role_ok", settle=1.25),
            proof=self.slot_proof,
        )

    def pick_role(self, f):
        expected = normalize(self.c.realm_expected)
        if self.role_confirmed:
            return wait("等待返回出战准备页，复核指定角色")
        if f.text("确认消耗|确认替换|更换装备|购买|角色解锁|解锁装甲|使用体验|队伍预设|保存队伍|覆盖"):
            return stop("乐土选角出现额外确认，未修改装备或存档")
        if portrait_picker(f):
            return self.pick_portrait(f, expected)
        if (
            self.pc_slot
            or f.text("角色详情|角色详细", DETAILS)
            or f.text(role_pattern(expected, numbered=True), CAPTION)
        ):
            return wait("等待选角页完整加载，未点击角色名")
        pattern = role_pattern(expected)
        names = [
            w
            for w in f.words
            if w.inside((6, 75, 1265, 535)) and w.score >= 0.81 and re.fullmatch(pattern, w.label)
        ]
        if self.role_picked:
            if not names:
                return wait("未在选角页复核目标角色，未确认")
            x, y = names[0].xy
            selected = f.text("已选中|当前出战|当前选择", (max(0, x - 135), max(0, y - 89), 270, 192), 0.80)
            if not selected and len(names) == 1 and names[0].inside((737, 152, 543, 452)):
                selected = f.text("角色详情|角色详细", (742, 543, 538, 177), 0.81)
            confirm = f.text("^(?:确定队伍|确定选择|确认选择|选用|使用|出战)$", START, 0.86)
            if selected and confirm and not f.text(ROLE_GUARD, (745, 84, 535, 608)):
                return replace(
                    click("确认乐土出战位 · " + expected, confirm, tag="er_role_ok", settle=1.15),
                    proof=expected,
                )
            return wait("等待选中标志和出战位确认按钮")
        if len(names) > 1:
            return wait("乐土角色列表有多个相同名称，未选择")
        if names:
            hit = names[0]
            x, y = hit.xy
            if f.text(ROLE_GUARD, (max(0, x - 84), max(70, y - 62), 168, 183)):
                return stop("指定的出战角色未解锁或不可用")
            return replace(
                click("选择乐土出战角色 · " + expected, hit, tag="er_role_pick", settle=0.95), proof=expected
            )
        labels = [
            w
            for w in f.words
            if w.inside((8, 88, 1264, 119))
            and w.score >= 0.78
            and 3 <= len(w.label) <= 16
            and not re.search(PICKER, w.label)
        ]
        if len(labels) >= 3 and self.hits["er_role_scroll"] < 8:
            proof = sha256("|".join(w.label for w in labels).encode()).hexdigest()[:12]
            if proof != self.last_roster:
                n = self.hits["er_role_scroll"] + 1
                return replace(
                    click(
                        f"查找乐土角色 · 第 {n} 页",
                        (1001, 441),
                        end=(323, 441),
                        hold=460,
                        tag="er_role_scroll",
                        settle=0.92,
                    ),
                    proof=proof,
                )
        return wait("未读到指定的乐土角色，保留出战位")
