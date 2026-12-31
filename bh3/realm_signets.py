# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Text ranking shared by signet rewards and the in-run silver shop."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from hashlib import sha256

import cv2
import numpy as np

from .flow import Step, click, stop, wait
from .vision import normalize

PICK = (985, 619, 295, 101)


def normalized_term(s):
    return re.sub(r"[\W_]+", "", normalize(s)).casefold()


@dataclass(frozen=True)
class Card:
    index: int
    summary: str
    center: tuple[int, int]
    title: str = ""
    core: bool = False
    highlighted: bool = False
    blessing: bool = False

    @property
    def identity(self):
        # Hovering can cover glyphs in long descriptions. A stable title and the physical
        # highlight identify the card independently of the text used to rank candidates.
        return sha256((self.title or self.summary).encode()).hexdigest()[:16]


def core_layout(f):
    return bool(
        f.text("解锁核心刻印|已获得该英[桀杰]的三个刻印", (302, 129, 796, 50), 0.72)
        or (f.text("^核心$", (1151, 185, 105, 65), 0.72) and f.text("^核心$", (1151, 382, 105, 70), 0.72))
    )


def highlighted_row(f, top, bottom):
    # The PC selected card has long gold lines at both edges. Gold icons are outside these bands.
    return all(f.color((666, y - 7, 486, 15), (195, 145, 66), (255, 239, 192), 155) for y in (top, bottom))


def blessing_cards(f):
    """Exclusive PC blessings may be taller than two regular rows.

    The gold frame surrounds the entire description. Use its title as the anchor,
    and keep a clipped title behind the footer out of the available choices.
    """
    headings = []
    for w in sorted(f.words, key=lambda hit: hit.xy[1]):
        if w.score < 0.72 or not w.inside((620, 181, 544, 462)):
            continue
        label = normalized_term(w.label)
        if not re.fullmatch(r".{1,12}祝福", label):
            continue
        if not headings or w.xy[1] - headings[-1].xy[1] >= 85:
            headings.append(w)
    if not headings:
        return None
    frame = cv2.inRange(f.crop((668, 167, 481, 475)), (65, 142, 190), (201, 242, 255))
    # Horizontal lines across a wide strip cannot be supplied by the gold icon.
    edges = np.flatnonzero((frame > 0).sum(axis=1) >= 186) + 167
    result = []
    for i, w in enumerate(headings, 1):
        y = w.xy[1]
        if y > 564:
            continue
        top = max(178, y - 29)
        end = headings[i].xy[1] - 36 if i < len(headings) else 638
        if end - y < 52:
            continue
        content = sorted(
            (t for t in f.words if t.inside((621, top, 612, end - top)) and t.score >= 0.69),
            key=lambda word: (word.xy[1] // 10, word.xy[0]),
        )
        title = normalized_term(w.label)
        summary = "".join(normalized_term(t.label) for t in content)
        top_edge = bool(np.any(abs(edges - (y - 28)) <= 9))
        bottom_edge = bool(np.any((edges >= y + 50) & (edges < end + 3)))
        # A very long selected card may extend below the footer. Require both
        # vertical rails in addition to its own top edge in this case.
        rails = end >= 635 and all(
            f.color((x, y + 10, 8, end - y - 20), (190, 142, 65), (255, 242, 201), max(43, (end - y) // 2))
            for x in (503, 1240)
        )
        lit = top_edge and (bottom_edge or rails)
        result.append(Card(i, summary, (576, y + 30), title, highlighted=lit, blessing=True))
    return result


def cards(f):
    result = []
    core = core_layout(f)
    if not core and (blessings := blessing_cards(f)) is not None:
        return blessings
    rows = ((184, 373), (389, 550)) if core else ((184, 319), (335, 471), (487, 621))
    for i, (top, bottom) in enumerate(rows, 1):
        words = [
            w
            for w in f.words
            if w.inside((622, top - 3, 562, bottom - top + 6))
            and w.score >= 0.70
            and len(normalized_term(w.label)) >= 2
        ]
        words.sort(key=lambda w: (w.xy[1] // 10, w.xy[0]))
        joined = "".join(normalized_term(w.label) for w in words)
        title = "".join(
            normalized_term(w.label) for w in words if top + 6 <= w.xy[1] <= top + 42 and w.score >= 0.78
        )
        if len(joined) >= 3 and any(w.xy[1] <= top + 63 for w in words):
            result.append(
                Card(i, joined, (576, (top + bottom) // 2), title, core, highlighted_row(f, top, bottom))
            )
    return result


def signet_button(f):
    button = f.text("^(选择刻印|确定刻印|确认选择)$", PICK, 0.8)
    if button and (
        f.color((1000, 628, 267, 84), (232, 174, 89), (255, 232, 166), 4250) or f.yellow(PICK, 4050)
    ):
        return button
    return None


def effect_matches(card, word):
    term = normalized_term(word)
    if not term:
        return False
    s = card.summary
    if term == "受到的全伤害":
        return bool(
            re.search(r"(?:敌方|敌人|敌军|目标|怪物).{0,6}受到的全伤害(?:提高|增加|提升|加深|上升|$)", s)
        )
    if term == "全伤害提高":
        # Gains can also be worded as “造成的全伤害越高” or “提高 X% 全伤害”.
        return bool(re.search(r"全伤害(?:提高|增加|越高|提升)|(?:提高|提升|增加)\d{1,4}全伤害", s))
    if term in ("元素伤害", "物理伤害", "雷电元素伤害", "元素穿透", "物理穿透"):
        s = re.sub(r"(?:受到的|承受的)(?:雷电)?(?:元素|物理)伤害(?:降低|减少|越低)", "", s)
    if term == "回复能量" and re.search(r"(?:能量回复|能量恢复|恢复能量|回复\d+点能量)", s):
        return True
    if term == "星环爆发" and "星之环爆发" in s:
        return True
    return term in s


def choose_card(options, terms, allow_first):
    if not options:
        return None
    for word in terms:
        for card in options:
            if effect_matches(card, word):
                return card
    if allow_first and options[0].index == 1:
        return options[0]
    return None


def effect_rank(card, terms):
    return next((i for i, term in enumerate(terms) if effect_matches(card, term)), len(terms))


@dataclass
class BlessingList:
    """Scan the actual PC list, then revisit the selected title. Keep no raw OCR or pixels."""

    home: int = 0
    down: int = 0
    up: int = 0
    previous: str = ""
    scores: dict[str, int] = field(default_factory=dict)
    choice: str = ""

    @property
    def active(self):
        return bool(self.home or self.down or self.choice)

    def commit(self, step):
        if step.tag == "er_bless_home":
            self.home += 1
        elif step.tag == "er_bless_seek":
            self.up += 1
        else:
            for item in step.proof.split(","):
                uid, _, rank = item.split(":")
                self.scores[uid] = min(int(rank), self.scores.get(uid, 100))
            if step.tag == "er_bless_rank":
                self.choice = min(self.scores, key=self.scores.get)
            else:
                self.down += 1
        self.previous = step.proof

    def decide(self, f, options, terms, fallback):
        if len({c.identity for c in options}) != len(options):
            return wait("祝福标题重复，等待滚动停止")
        if not (
            f.text("真我|专属刻印", (310, 37, 719, 140), 0.7) or f.text("专属", (1148, 175, 111, 464), 0.73)
        ):
            return wait("等待真我刻印和专属标识")
        rows = [(c.identity, (c.center[1] - 30 + 5) // 10, effect_rank(c, terms)) for c in options]
        page = ",".join(f"{uid}:{y}:{rank}" for uid, y, rank in rows)
        same = page == self.previous

        def drag(tag, note, down=False):
            a, b = (568, 334) if down else (302, 536)
            return replace(click(note, (945, a), end=(945, b), hold=445, settle=0.65, tag=tag), proof=page)

        if self.choice:
            for card in options:
                if card.identity == self.choice:
                    return replace(card, index=list(self.scores).index(self.choice) + 1)
            if self.up >= 8 or (self.up and same):
                return stop("回滚后没有找到同名专属祝福，未选择其他项")
            return drag("er_bless_seek", f"回滚选择栏 · 查找选定祝福 · 第 {self.up + 1} 次")
        if (
            not self.down
            and not same
            and self.home < 7
            and (rows[0][1] > 24 or f.text(r"^L?Shift\+?[2-5]$", (505, 168, 121, 69)))
        ):
            return drag("er_bless_home", f"回到专属刻印列表顶部 · 第 {self.home + 1} 次")
        scores = self.scores.copy()
        for uid, _, rank in rows:
            scores[uid] = min(rank, scores.get(uid, 100))
        # A settled, repeated page after a drag establishes the end. Avoid
        # inferring a fixed number of blessings or ranking the first screen alone.
        if not self.down or not same:
            if self.down >= 8:
                return stop("专属刻印未滚动到稳定的末页，保留选择栏")
            return drag(
                "er_bless_down", f"向下查看专属刻印 · 已辨认 {len(scores)} 张 · 第 {self.down + 1} 次", True
            )
        if len(scores) == 1 and f.text("祝福|专属", (620, 565, 639, 78), 0.69):
            return stop("选择栏仍有未展开的祝福，暂不确认首项")
        uid = min(scores, key=scores.get)
        rank = scores[uid]
        if rank == len(terms) and not fallback:
            return stop("没有匹配优先级的专属祝福，已关闭首项兜底")
        why = f"命中「{terms[rank]}」" if rank < len(terms) else "使用首项兜底"
        index = list(scores).index(uid) + 1
        return Step(
            "mark",
            f"已比较 {len(scores)} 张专属祝福 · {why} · 选第 {index} 项",
            tag="er_bless_rank",
            proof=page,
        )
