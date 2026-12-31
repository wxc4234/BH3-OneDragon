# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Elysian Realm entrance and preparation. Every transition needs fresh UI evidence."""

from __future__ import annotations

import re
from dataclasses import replace
from hashlib import sha256

from .config import REALM_AUTO, REALM_NEW, REALM_RESUME
from .flow import Step, click, is_signin, stop, wait
from .inspect import bridge, bridge_buttons, monthly
from .vision import normalize

CONTINUE = r"^[继繼][续續]挑[战戰]$"
QUICK = (976, 515, 304, 205)
NORMAL = (1010, 478, 270, 152)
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
BUFF_ROWS = (47, 125, 128, 409)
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


def hub(f):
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
            and not f.text("当前挑战进度|继续挑战|出战位|支援位|开始战斗|选择刻印|普通战斗")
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
    start = f.text(BATTLE_LABEL, NORMAL, 0.8) or f.match("er_normal", NORMAL, 0.93)
    return bool(controls or start) and bool(badge or header or (reached and controls and start))


def party_page(f, reached=False):
    role = f.text(r"^(?:出战位|支援位|当前挑战角色|出战角色|支援角色|助战角色|追忆之证)[12]?$")
    banner = f.match("er_party", (0, 37, 168, 162), 0.91)
    contextual = reached or f.text("深层序列") or (banner and f.text("追忆之证"))
    return bool(contextual and (role or (banner and f.text("开始战斗|^开战$", START))))


def picker_page(f):
    return bool(
        f.text(PICKER, (0, 0, 1280, 231), 0.77)
        or (f.text("角色详细|角色详情", (742, 543, 538, 177)) and f.text("^确定队伍$|^选用$|^出战$", START))
    )


def role_pattern(name):
    name = normalize(name)
    return r"^[孑子了]遗千星$" if name == "孑遗千星" else "^" + re.escape(name) + "$"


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


def buff_load(f):
    hit = f.text(r"(?<!\d)(?:[0-9]|[12][0-9]|30)/30(?!\d)", (684, 0, 596, 204), 0.8)
    if hit:
        return int(re.search(r"(\d+)/30", hit.label)[1])
    return None


def buff_rows(f):
    """Match only a labeled load row with a visible effect. Ignore the zero-cost enemy change."""
    rows = []
    for t in f.words:
        if t.inside(BUFF_ROWS) and t.score >= 0.82 and t.label in ("5", "10", "15"):
            rows.append((int(t.label), t.xy[1]))
    for cost in (5, 10, 15):
        if not any(k == cost for k, _ in rows) and (icon := f.match("er_buff_" + str(cost), BUFF_ROWS, 0.94)):
            rows.append((cost, icon.xy[1]))
    candidates = []
    for cost, y in rows:
        if not 136 <= y <= 513 or any(abs(y - yy) < 26 for other, yy in rows if other != cost):
            continue
        area = (172, y - 28, 936, 57)
        words = [w.label for w in f.words if w.inside(area) and w.score >= 0.72]
        effect = "".join(words)
        if not effect or re.search(r"更换|替换|降低自身|无法|禁止|锁定|未解锁|消耗水晶|购买", effect):
            continue
        best = next(
            (
                i
                for i, k in enumerate(
                    (
                        "星之环",
                        "星环",
                        "雷电",
                        "元素穿透",
                        "全伤害",
                        "元素伤害",
                        "武器技",
                        "必杀技",
                        "伤害提高",
                        "增伤",
                        "伤害提升",
                        "能量回复",
                        "提高",
                        "提升",
                    )
                )
                if k in effect
            ),
            None,
        )
        if best is None:
            continue
        token = sha256(effect.encode()).hexdigest()[:12]
        candidates.append((best, cost, y, token))
    return sorted(candidates)


class RealmEntry:
    def __init__(self, config, hits, *, collect=False, open_only=False):
        self.c = config
        self.hits = hits
        self.collect = collect
        self.open_only = open_only
        self.buff_pending = None
        self.last_roster = ""
        self.role_picked = False
        self.role_confirmed = False

    def commit(self, d):
        if d.tag == "er_buff":
            self.buff_pending = (d.point[1], int(d.proof.split("-", 1)[0]))
        elif d.tag == "er_role_pick":
            self.role_picked = True
        elif d.tag == "er_role_ok":
            self.role_confirmed = True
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
            self.hits[k] for k in ("entry", "er_open", "er_home", "er_quick", "er_deep", "er_normal")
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

    def navigate(self, f):
        if f.text(RISK, confidence=0.62):
            # Inspect every match. A high-confidence balance must never hide a second dialog.
            for hit in f.words:
                if hit.score >= 0.62 and re.search(RISK, hit.label) and not ticket_counter(f, hit):
                    return entry_stop(hit)
            # Never fall through to progress, buffs, party selection or combat on this exception.
            return self.sortie(f) or wait("等待出击菜单切换，不重复点击")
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
        picker = picker_page(f) and bool(
            self.hits["er_slot"] or self.hits["er_normal"] or f.text("深层序列|往世乐土")
        )
        party = party_page(f, bool(self.hits["er_normal"]))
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
        if self.hits["er_normal"]:
            return wait("已选择普通战斗，等待出战准备")
        if f.text("增益负荷超出|增益负荷已达上限") or f.match("er_buff_limit", (486, 300, 318, 113), 0.91):
            return stop("战前增益负荷超限，未继续操作")
        value = buff_load(f)
        empty = (
            f.text("未选择(?:任何)?增益|尚未选择增益")
            or (not value and f.text("请选择增益效果"))
            or f.match("er_no_buff", (460, 181, 202, 206), 0.94)
        )
        if self.buff_pending is not None:
            y, expected = self.buff_pending
            checked = f.match("er_buff_check", (1140, y - 32, 90, 64), 0.91)
            if empty or (value is not None and value != expected) or (value is None and not checked):
                return wait("等待已选择的乐土增益生效，不重复点选")
        elif empty or value == 0:
            if not self.c.realm_auto_buff:
                return stop("本轮增益为空，已关闭自动补选")
            if value not in (None, 0) or f.match("er_buff_check", (1140, 114, 90, 429), 0.92):
                return wait("增益勾选状态与负荷不一致，未改变已有设置")
            rows = buff_rows(f)
            if not rows:
                return wait("尚未读清可用的战前增益与负荷")
            _, cost, y, proof = rows[0]
            return replace(
                click(f"补选一项战前增益 · 负荷 {cost}", (1186, y), tag="er_buff", hold=108, settle=0.96),
                proof=f"{cost}-{proof}",
            )
        normal = f.text(BATTLE_LABEL, NORMAL, 0.84)
        if not normal and not f.text("减负|结算|消耗", NORMAL):
            normal = f.match("er_normal", NORMAL, 0.93)
        if normal and not f.match("er_lite", (max(0, normal.xy[0] - 111), normal.xy[1] - 48, 220, 96), 0.95):
            return click("打开乐土普通战斗准备", normal, tag="er_normal", settle=1.5)
        return wait("核对普通战斗入口，不点减负战斗")

    def prepare_party(self, f):
        expected = normalize(self.c.realm_expected)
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

    def pick_role(self, f):
        expected = normalize(self.c.realm_expected)
        if self.role_confirmed:
            return wait("等待返回出战准备页，复核指定角色")
        if f.text("确认消耗|确认替换|更换装备|购买|角色解锁|解锁装甲|使用体验|队伍预设|保存队伍|覆盖"):
            return stop("乐土选角出现额外确认，未修改装备或存档")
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
