# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Phyllis's in-run signet shop. Only a confirmed debit completes an order."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, replace
from hashlib import sha256

import cv2
import numpy as np

from .config import save_json
from .flow import Step, click, stop, wait
from .realm_signets import effect_rank, normalized_term

BUY_TAB = (0, 60, 230, 77)
UPGRADE_TAB = (0, 138, 230, 84)
BUY = (1000, 630, 280, 90)
BACK = (0, 0, 210, 90)
WALLET = (1120, 0, 160, 75)
LIST = (350, 80, 750, 552)
PRICES = (1100, 80, 180, 552)
PROMPT = (675, 233, 350, 132)
GRADE = r"^(普通|核心|增幅)$"
SOLD = r"已购买|已售出|已售罄|已售完|已购入|售罄|已拥有|不可购买|已获取|已获得"
UNRELATED = (
    r"水晶|金币|人民币|虹彩|礼包|充值|补给卡|代币|兑换|支付|价格确认|购买数量|快捷购买|"
    r"挑战书|体力药|秘银|乐土商店|作战商店|舰团商店|家园商店|周常奖励|周奖励|快速出击|"
    r"出战位|开始战斗|支援位|选择刻印|重置挑战|直接结算|放弃|复活|是否|^确定$|^确认$|^取消$|[¥￥$]"
)
MAXED = r"已满级|已达上限|已升满|满级|等级上限|不可升级|无法升级|^MAX$"
NO_UPGRADES = r"(?:暂无|没有|无可)(?:可供|可以|可)?升级(?:的)?刻印|所有刻印已满级"
SHOP_KINDS = ("商店", "商店摊位")


def shop_name(label):
    return bool(
        re.search("菲莉[丝斯]|帕朵菲莉[丝斯]|商店", label)
        and not re.search(r"不会|未开启|不可|减负|不出现|购买|升级|刷新|消耗|兑换|乐土商店|周常|支付", label)
    )


def merchant_prompt(f):
    return f.text(r"^(?:R|>|▶)?(?:进入|打开)?(?:菲莉[丝斯]的|猫猫)?商店$", PROMPT, 0.76)


def shop_greeting(f):
    return bool(
        f.text(r"欢迎来到菲莉[丝斯]的商店", (132, 515, 1011, 156), 0.78)
        and f.text("历史|隐藏", (0, 0, 337, 93), 0.75)
        and f.text("自动|跳过", (962, 0, 318, 95), 0.75)
        and f.text(r"下一句|下一步", (429, 682, 544, 38), 0.70)
        and not f.text("支付|确定|是否|水晶|购买|消耗|结算|取消|退出", (0, 58, 1280, 621), 0.66)
    )


def upgrade_tab(f):
    return f.text(r"^(?:升级刻印|刻印升级)$", UPGRADE_TAB, 0.77)


def upgrade_page(f):
    return bool(
        upgrade_tab(f)
        and f.text("^购买刻印$", BUY_TAB, 0.77)
        and f.text("返回$", BACK, 0.75)
        and not f.text("^购买刻印$", BUY, 0.72)
        and (
            f.text("^升级刻印$|^升级$|^刻印升级$", BUY, 0.76)
            or f.color((5, 139, 199, 56), (217, 217, 217), (255, 255, 255), 4500)
        )
    )


def shop_page(f):
    """Identify the PC signet shop independently of any one occurrence of 商店."""
    return upgrade_page(f) or bool(
        f.text(r"^购买刻印$", BUY_TAB, 0.77)
        and f.text(r"返回$", BACK, 0.75)
        and (
            f.text(r"^(?:升级刻印|刻印升级)$", (0, 135, 240, 300), 0.74)
            or f.match("er_shop", (1016, 612, 125, 108), 0.91)
            or f.text("银币", (1050, 0, 230, 80), 0.78)
        )
        and (
            f.text(r"^购买刻印$", BUY, 0.77)
            or f.text(GRADE, PRICES, 0.77)
            or f.text(SOLD, (360, 80, 920, 554), 0.77)
        )
    )


def number(words):
    # No partial numbers, decimal amounts, ratios or ambiguous duplicate readings.
    values = [w for w in words if re.fullmatch(r"[0-9]{1,5}|[0-9]{1,2},[0-9]{3}", w.label)]
    if len(values) != 1 or values[0].score < 0.86:
        return None
    return int(values[0].label.replace(",", ""))


def balance(f):
    return number(w for w in f.words if w.inside(WALLET))


def field_coins(f):
    # The field HUD can join the currency icon and the quantity with a multiplication sign.
    hits = [
        w
        for w in f.words
        if w.inside((1208, 0, 72, 56)) and w.score >= 0.82 and re.fullmatch(r"[xX×*]?\d{1,5}", w.label)
    ]
    return int(hits[0].label.lstrip("xX×*")) if len(hits) == 1 else None


def remember_visit(folder, pid, floor, coins):
    if pid and floor and coins is not None:
        save_json(
            folder / "realm_shop_visit.json",
            {"pid": pid, "floor": floor, "coins": coins, "time": int(time.time())},
        )


def recent_visit(folder, pid, floor, coins):
    """A short-lived exit marker can only suppress re-entry, never authorize a purchase."""
    if not pid or not floor or coins is None:
        return False
    try:
        record = json.loads((folder / "realm_shop_visit.json").read_text("utf8"))
        return (
            isinstance(record, dict)
            and record.get("pid") == pid
            and record.get("floor") == floor
            and record.get("coins") == coins
            and type(record.get("time")) is int
            and 0 <= time.time() - record["time"] < 900
        )
    except (OSError, ValueError):
        return False


def selected_border(f, y, price_y):
    """The top and bottom edges must span the same wide card, away from prices and icons."""
    top = max(69, y - 46)
    bottom = min(632, price_y + 56)
    patch = f.crop((456, top, 563, bottom - top))
    gold = cv2.inRange(patch, (49, 141, 194), (193, 242, 255))
    edges = np.flatnonzero((gold > 0).sum(axis=1) >= 300) + top
    if np.any(edges <= y - 7) and np.any(edges >= price_y + 6):
        return True
    # In the live PC shop a selected item has a thin WHITE frame. The
    # bottom edge can be behind the list footer. Its two rails remain visible.
    white = cv2.inRange(patch, (192, 192, 192), (255, 255, 255))
    lines = np.flatnonzero((white > 0).sum(axis=1) >= 340) + top
    if not np.any((lines >= y - 38) & (lines <= y - 14)):
        return False
    if np.any((lines >= price_y + 12) & (lines <= price_y + 39)):
        return True
    return all(
        f.color((x, y, 9, price_y - y), (180, 180, 180), (255, 255, 255), max(32, int((price_y - y) * 0.61)))
        for x in (225, 1237)
    )


@dataclass(frozen=True)
class Offer:
    index: int
    summary: str
    identity: str
    y: int
    price: int
    selected: bool

    def proof(self, coins):
        return f"{self.identity}:{self.price}:{coins}"


def price_label(f, words, y):
    """Reject ambiguous prices. A white ornamental corner can read as a tiny digit."""
    candidates = [w for w in words if re.fullmatch(r"[0-9]{1,5}|[0-9]{1,2},[0-9]{3}", w.label)]
    if len(candidates) > 1:
        full = [w for w in candidates if w.rect[3] >= 18]
        if len(full) != 1 or not 12 <= full[0].xy[1] - y <= 160 or not selected_border(f, y, full[0].xy[1]):
            return None
        # The selected frame's curl is at the extreme right, below the price.
        for w in candidates:
            if w is full[0]:
                continue
            if not (
                len(w.label) == 1
                and w.rect[2] <= 16
                and w.rect[3] <= 16
                and w.inside((1227, full[0].xy[1] + 18, 20, 21))
            ):
                return None
        candidates = full
    price = number(candidates)
    if price is None and len(candidates) == 1:
        hit = candidates[0]
        # The PC coin icon and selected frame can reduce the confidence of
        # the full-page OCR. Require a high-confidence independent crop
        # with exactly the same digits. Never accept an ambiguous amount.
        if (
            0.72 <= hit.score < 0.86
            and hit.rect[3] >= 20
            and 1180 <= hit.xy[0] <= 1228
            and 22 <= hit.xy[1] - y <= 150
            and re.fullmatch(r"\d{2,3}", hit.label)
        ):
            width = 49 if len(hit.label) == 3 else 36
            crop = (1235 - width, hit.xy[1] - 17, width, 34)
            local = f.local_words(crop, single=True)
            if len(local) == 1 and local[0].score >= 0.92 and local[0].label == hit.label:
                price = int(hit.label)
    if not price or candidates[0].rect[3] < 17:
        return None
    return price, candidates[0].xy[1]


def offers(f):
    """Use the grade badges to partition a scrolling list, including partly clipped rows."""
    badges = sorted(
        (w for w in f.words if w.inside(PRICES) and re.fullmatch(GRADE, w.label)), key=lambda w: w.xy[1]
    )
    result = []
    for index, badge in enumerate(badges):
        y = badge.xy[1]
        bottom = badges[index + 1].xy[1] - 18 if index + 1 < len(badges) else 631
        if badge.score < 0.77 or bottom - y < 37 or y > 580:
            continue
        row = [w for w in f.words if y - 18 <= w.xy[1] < bottom and (w.inside(LIST) or w.inside(PRICES))]
        if any(re.search(SOLD + "|" + MAXED, w.label, re.IGNORECASE) for w in row):
            continue
        digits = [w for w in row if w.inside(PRICES) and w is not badge]
        reading = price_label(f, digits, y)
        if reading is None:
            continue
        price, price_y = reading
        if price_y - y < 12 or price_y - y > 160:
            continue
        lines = sorted(
            (w for w in row if w.inside(LIST) and w.score >= 0.70 and not re.search("已选", w.label)),
            key=lambda w: (w.xy[1] // 10, w.xy[0]),
        )
        if not lines or abs(lines[0].xy[1] - y) > 19 or lines[0].score < 0.80:
            continue
        title = normalized_term(re.sub(r"\+\d+$", "", lines[0].label))
        if len(title) < 2 or not re.search(r"[\u3400-\u9fff]", title):
            continue
        summary = "".join(normalized_term(w.label) for w in lines)
        identity = sha256((badge.label + title).encode()).hexdigest()[:16]
        selected = any(re.fullmatch("已选[择中]?", w.label) and w.score >= 0.8 for w in row)
        result.append(
            Offer(index + 1, summary, identity, y, price, selected or selected_border(f, y, price_y))
        )
    return result


def trade_button(f, upgrading):
    expr = r"^(升级刻印|刻印升级|升级)$" if upgrading else r"^购买刻印$"
    button = f.text(expr, BUY, 0.80)
    if button and (f.yellow(BUY, 3400) or f.color(BUY, (227, 166, 72), (255, 240, 170), 3900)):
        return button
    return None


def page_stamp(f):
    # Sold-out and capped rows still move. Include them when detecting the
    # ends of the list, without saving any of the game's text or images.
    rows = sorted(
        (w.xy[1] // 12, normalized_term(w.label))
        for w in f.words
        if (w.inside(LIST) or w.inside(PRICES))
        and w.score >= 0.77
        and re.search(r"[\u3400-\u9fff]{2}", w.label)
        and "已选" not in w.label
    )
    return sha256(repr(rows).encode()).hexdigest()[:12]


def info(f):
    if shop_greeting(f):
        return ["已识别商店欢迎对话"]
    goods = offers(f)
    coins = balance(f)
    upgrading = upgrade_page(f)
    mode = "升级" if upgrading else "购买"
    return [
        f"{mode}刻印 · 关内商店",
        f"关内银币 {coins}" if coins is not None else "银币余额未读清",
        *(f"第 {g.index} 行 · {g.price} 银币 · {'已选中' if g.selected else '未选中'}" for g in goods),
        f"可核对价格的刻印 {len(goods)} 件 · 已选中 {sum(g.selected for g in goods)} 件",
        f"{mode}按钮已亮" if trade_button(f, upgrading) else f"{mode}按钮未点亮",
    ]


@dataclass
class Shop:
    # Per visit. No OCR strings, screenshots or account data are persisted.
    arriving: bool = False
    opened: bool = False
    open_at: float = 0.0
    attempts: int = 0
    greeted: bool = False
    done: bool = False
    selected: str = ""
    pending: str = ""
    bought: set[str] = field(default_factory=set)
    home: int = 0
    scrolls: int = 0
    seeks: int = 0
    previous_page: str = ""
    wallet: int | None = None
    catalog: dict[str, tuple[int, int]] = field(default_factory=dict)
    ready: bool = False
    seeking_down: bool = False
    reversed_once: bool = False
    missed: set[str] = field(default_factory=set)
    upgrading: bool = False
    spent: int = 0
    upgrades: int = 0
    sold_seen: bool = False

    def clear_list(self):
        self.catalog.clear()
        self.missed.clear()
        self.home = self.scrolls = self.seeks = 0
        self.ready = self.seeking_down = self.reversed_once = False
        self.previous_page = ""

    def commit(self, d):
        if d.tag == "er_shop_open":
            self.opened = True
            self.open_at = time.monotonic()
            self.attempts += 1
        elif d.tag == "er_shop_realign":
            self.opened = False
            self.arriving = True
        elif d.tag == "er_shop_greet":
            self.opened = self.greeted = True
        elif d.tag == "er_shop_select":
            self.opened = True
            self.selected = d.proof
        elif d.tag in {"er_shop_buy", "er_shop_upgrade"}:
            self.pending = d.proof
            self.selected = ""
        elif d.tag in {"er_shop_paid", "er_shop_upgraded"}:
            identity, cost, before = self.pending.split(":")
            self.spent += int(cost)
            self.wallet = int(before) - int(cost)
            self.seeks = 0
            self.reversed_once = False
            self.previous_page = ""
            self.pending = ""
            if d.tag == "er_shop_paid":
                self.bought.add(identity)
            else:
                self.upgrades += 1
                # A level-up can change the price, remove a maxed row or
                # reorder the list. Discard all previous offers.
                self.clear_list()
        elif d.tag in {"er_shop_top", "er_shop_scroll", "er_shop_rank", "er_shop_find"}:
            self.opened = True
            if d.tag == "er_shop_find" and self.seeks and d.proof == self.previous_page:
                self.reversed_once = True
            self.previous_page = d.proof
            amount, stamp, rows = d.proof.split("|")
            self.sold_seen |= stamp.startswith("sold:")
            self.wallet = int(amount)
            if d.tag == "er_shop_top":
                self.home += 1
            elif d.tag == "er_shop_find":
                self.seeks += 1
                self.seeking_down = d.point[1] > d.end[1]
            else:
                self.scrolls += 1
                for row in rows.split(","):
                    if not row:
                        continue
                    uid, price, rank, _ = row.split(":")
                    self.catalog[uid] = (int(price), min(int(rank), self.catalog.get(uid, (0, 100))[1]))
                self.ready = d.tag == "er_shop_rank"
        elif d.tag == "er_shop_missed":
            self.missed.add(d.proof)
            self.seeks = 0
            self.reversed_once = False
            self.previous_page = ""
        elif d.tag in {"er_shop_upgrades", "er_shop_resume"}:
            self.clear_list()
            self.upgrading = self.opened = True
            self.wallet = int(d.proof)
        elif d.tag == "er_shop_back":
            self.wallet = int(d.proof.rsplit(":", 1)[1])
            self.done = True
            self.opened = self.arriving = False

    def decide(self, f, terms, fallback, upgrade_enabled=True):
        if self.done:
            return wait("已操作返回，等待离开关内商店")
        if f.text(UNRELATED, confidence=0.60):
            return stop("商店出现其他货币或额外确认，未继续交易")
        if shop_greeting(f):
            if self.greeted or self.selected or self.pending:
                return wait("等待菲莉丝的欢迎对话结束")
            # In PC keyboard mode Enter can produce a mouse-down event while
            # the dialogue advances. Click inside the verified greeting only.
            return Step(
                "click",
                "菲莉丝的商店 · 继续欢迎对话",
                (592, 591),
                tag="er_shop_greet",
                proof="welcome",
                settle=0.96,
            )
        if not shop_page(f):
            return wait("等待菲莉丝的刻印商店和银币余额")
        coins = balance(f)
        if coins is None:
            return wait("商店银币余额未读清，等待复核")
        upgrade = upgrade_page(f)
        if upgrade and not upgrade_enabled:
            return stop("已关闭自动升级，未使用银币")
        if upgrade != self.upgrading:
            if self.pending or self.selected or self.wallet is not None:
                return wait("等待升级刻印页显示" if self.upgrading else "交易页面发生变化，未执行其他扣款")
            if upgrade:
                return Step(
                    "mark", "已识别升级刻印页，重新核对本局银币和列表", tag="er_shop_resume", proof=str(coins)
                )
            return wait("等待升级刻印页显示")
        mode = "升级" if upgrade else "购买"
        if self.pending:
            _, price, before = self.pending.split(":")
            if coins == int(before):
                return wait(f"已点{mode}，等待银币扣款，不重复{mode}")
            if coins != int(before) - int(price):
                return stop("银币变化与刻印标价不符，已停止后续交易")
            return Step(
                "mark",
                f"已{'升级' if upgrade else '购入'}刻印 · 关内银币 {before} → {coins}",
                tag="er_shop_upgraded" if upgrade else "er_shop_paid",
                proof=self.pending,
            )
        goods = offers(f)
        if self.selected:
            matches = [g for g in goods if g.proof(coins) == self.selected]
            if len(matches) != 1:
                return wait(f"选中刻印、价格或余额有变化，未点击{mode}")
            item = matches[0]
            if [g for g in goods if g.selected] != [item]:
                return wait("等待所选商店刻印的选中标记")
            button = trade_button(f, upgrade)
            if not button or item.price > coins:
                return wait(f"等待同一刻印的{mode}按钮点亮")
            if upgrade and effect_rank(item, terms) != self.catalog[item.identity][1]:
                return wait("选中的升级效果与目录不符，未升级")
            return replace(
                click(
                    f"{mode}刻印 · {item.price} 本局银币",
                    button,
                    tag="er_shop_upgrade" if upgrade else "er_shop_buy",
                    settle=0.94,
                ),
                proof=self.selected,
            )
        if self.wallet is not None and coins != self.wallet:
            return wait("商店浏览期间银币变化，未执行交易")
        if len({g.identity for g in goods}) != len(goods):
            return wait("同名商品不唯一，等待列表稳定")
        rows = (228, 78, 1036, 560)
        sold = bool(f.text(SOLD, rows, 0.76))
        empty = upgrade and f.text(NO_UPGRADES, rows, 0.8)
        if (
            not goods
            and coins
            and not empty
            and not (f.text(MAXED, rows, 0.75) if upgrade else sold or self.bought)
        ):
            return wait(f"{mode}列表名称或银币价格未读清，正在重新核对")
        stamp = ("sold:" if sold else "") + page_stamp(f)
        page = f"{coins}|{stamp}|" + ",".join(
            f"{g.identity}:{g.price}:{effect_rank(g, terms)}:{(g.y + 5) // 10}" for g in goods
        )
        same = page == self.previous_page

        def drag(tag, note, down):
            start, end = (563, 281) if down else (244, 526)
            return replace(
                click(note, (1024, start), end=(1024, end), hold=460, settle=0.61, tag=tag), proof=page
            )

        if coins and not self.ready and not empty and self.upgrades < 8:
            # A takeover may start halfway down the shop. At both ends require
            # a second, stationary page before changing direction or purchasing.
            if (
                not self.scrolls
                and not same
                and (self.home or upgrade or not self.opened or (goods and goods[0].y > 150))
            ):
                if self.home >= 6:
                    return stop(f"{mode}列表未能回到顶部，未交易")
                return drag("er_shop_top", f"回到{mode}列表顶部 · 第 {self.home + 1} 次", False)
            if any(self.catalog[g.identity][0] != g.price for g in goods if g.identity in self.catalog):
                return wait("浏览时同一刻印标价有变化，未交易")
            count = len(set(self.catalog) | {g.identity for g in goods})
            if self.scrolls and same:
                return Step(
                    "mark",
                    f"{mode}列表已翻至末页 · 共核对 {count} 件刻印 · 按效果及价格排序",
                    tag="er_shop_rank",
                    proof=page,
                )
            if self.scrolls >= 8:
                return stop(f"{mode}列表未能核实末页，未交易")
            return drag(
                "er_shop_scroll", f"向下浏览{mode}列表 · 已核对 {count} 件 · 第 {self.scrolls + 1} 次", True
            )
        available = [
            uid
            for uid, (price, rank) in self.catalog.items()
            if price <= coins and (upgrade or uid not in self.bought) and uid not in self.missed
        ]
        matches = [uid for uid in available if self.catalog[uid][1] < len(terms)]
        # Prefer the cheaper offer only within the same priority tier. A fallback
        # may choose one item if the entire catalog had no match.
        uid = min(matches, key=lambda k: self.catalog[k][::-1], default=None)
        if (
            not uid
            and available
            and fallback
            and not upgrade
            and not self.sold_seen
            and not self.bought
            and not self.missed
            and not f.text(SOLD, (340, 74, 934, 560), 0.76)
        ):
            uid = available[0]
        if uid and (self.upgrades if upgrade else len(self.bought)) < 8 and not empty:
            price, rank = self.catalog[uid]
            chosen = next((item for item in goods if item.identity == uid), None)
            if not chosen:
                if self.seeks >= 8 or (self.seeks and same and self.reversed_once):
                    return Step("mark", "重新查找后该刻印仍不可见，跳过此项", tag="er_shop_missed", proof=uid)
                order = list(self.catalog)
                visible = [order.index(g.identity) for g in goods if g.identity in self.catalog]
                down = order.index(uid) > max(visible) if visible else self.seeking_down
                if self.seeks and same:
                    down = not self.seeking_down
                elif self.reversed_once:
                    down = self.seeking_down
                return drag(
                    "er_shop_find", f"回到目标刻印 · 标价 {price} 银币 · 第 {self.seeks + 1} 次", down
                )
            if chosen.price != price or effect_rank(chosen, terms) != rank:
                return wait("商品效果或银币标价发生变化，未选中")
            reason = f"匹配「{terms[rank]}」" if rank < len(terms) else "全店无匹配，首项兜底"
            note = f"{mode}列表{reason} · 第 {chosen.index} 项 · {chosen.price} 银币 · 余额 {coins}"
            if [g for g in goods if g.selected] == [chosen] and trade_button(f, upgrade):
                return Step("mark", note, tag="er_shop_select", proof=chosen.proof(coins))
            return replace(
                click(note, (792, chosen.y + 6), tag="er_shop_select", settle=0.55), proof=chosen.proof(coins)
            )
        if (
            coins
            and not upgrade
            and upgrade_enabled
            and self.ready
            and (tab := upgrade_tab(f))
            and f.text("^购买刻印$", BUY, 0.77)
        ):
            return replace(
                click("没有合适的可购刻印 · 查看升级刻印", tab, tag="er_shop_upgrades", settle=0.88),
                proof=str(coins),
            )
        return replace(
            click(
                f"离开商店 · 已购 {len(self.bought)} 件 · 升级 {self.upgrades} 次 · 花费 {self.spent} 本局银币",
                f.text("返回$", BACK, 0.75),
                tag="er_shop_back",
                settle=0.87,
            ),
            proof=f"{page}:{coins}",
        )
