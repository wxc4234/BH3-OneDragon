# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Evidence for the daily training counter. Never infer it from the reward thresholds."""

from __future__ import annotations

import re
from dataclasses import replace

from .config import ACTIVITY_GOAL
from .vision import Frame, Hit, normalize

LABEL = r"每日(?:历练值|活跃(?:值|度)?)"
COUNTER = (182, 577, 208, 141)
CAPTION = (135, 563, 355, 157)
FOOTER = (333, 578, 947, 142)
LAST_BOX = (1161, 609, 116, 111)
CLAIM_ALL = (1040, 53, 240, 116)
_SINGLE = re.compile(r"^领取(?:奖励)?$")
_AMOUNT = r"(0|[1-9]\d{0,3})(?:/600)?(?:点|BP)?"
_INLINE = re.compile(rf"(?:{LABEL}[:：]?){_AMOUNT}", re.IGNORECASE)
_NUMBER = re.compile(_AMOUNT, re.IGNORECASE)


def task_bar(f: Frame):
    return f.text(LABEL, CAPTION, 0.76) or f.match("activity", (261, 555, 187, 165), 0.8)


def final_chest(f: Frame):
    # Only the last chest proves completion. Earlier boxes use the same artwork.
    return (
        f.text("请明日再来|达成了所有历练值奖励", FOOTER, 0.78)
        or f.match("activity_end", FOOTER, 0.86)
        or f.icon("activity_all|activity_claimed", LAST_BOX, 0.87)
    )


def _values(words: list[Hit]) -> set[int]:
    readings = set()
    for h in words:
        if not h.inside(CAPTION) or h.score < 0.87:
            continue
        s = normalize(h.label)
        match = _INLINE.fullmatch(s)
        if not match and h.inside(COUNTER):
            match = _NUMBER.fullmatch(s)
        if match:
            readings.add(int(match[1]))
    return readings


def read_activity(f: Frame) -> int | None:
    """Read only the current amount at bottom left, never a task value or the /600 denominator."""
    if not task_bar(f):
        return None
    if final_chest(f):
        return ACTIVITY_GOAL
    readings = _values(f.words)
    if not readings:
        # Smaller numbers sometimes disappear in a full-screen text detection pass.
        readings = _values(f.local_words((158, 566, 334, 154)))
    if len(readings) != 1:
        return None
    return readings.pop()


def _row_amount(f, button):
    y = button.xy[1]
    values = {
        int(m[1])
        for hit in f.words
        if hit.score >= 0.85
        and 207 <= hit.xy[0] < button.xy[0]
        and abs(hit.xy[1] - y) < 51
        and (m := re.fullmatch(r"(?:历练值|BP)[:+×x]?([1-9]\d{0,2})", hit.label, re.IGNORECASE))
    }
    return values.pop() if len(values) == 1 else None


def _rank(f, button, left):
    amount = _row_amount(f, button)
    # Prefer a single reward that just reaches the goal. Otherwise take the largest known gain.
    if amount is None:
        return 2, 0, button.xy[1]
    return (0, amount - left, button.xy[1]) if amount >= left else (1, -amount, button.xy[1])


def daily_step(mission, f: Frame):
    from .flow import Step, click, finish

    def uncertain(reason):
        return Step("return", reason + "，保留剩余作战任务", tag="unconfirmed")

    value = read_activity(f)
    if value is None:
        return uncertain("每日历练值读数不明确")
    if mission.minimum_points is not None and value < mission.minimum_points:
        return uncertain("历练值比上次读数低")
    if value >= ACTIVITY_GOAL:
        return replace(finish(f"每日历练值已达 {ACTIVITY_GOAL}，停止作战"), points=value)
    if mission.points is not None and value <= mission.points:
        return uncertain(f"领取后历练值未增加（{value}）")
    buttons = [
        h
        for h in f.words
        if h.inside((424, 178, 847, 407))
        and h.score >= 0.83
        and _SINGLE.fullmatch(h.label)
        and f.yellow((h.xy[0] - 62, h.xy[1] - 27, 124, 54), 720)
    ]
    if buttons:
        if mission.hits["daily_claim"] >= 10:
            return uncertain("本轮逐项领取已达保护上限")
        if not mission.allow_claims:
            return uncertain("有待领奖励，请勾选作战任务后再补历练值")
        choice = min(buttons, key=lambda h: _rank(f, h, ACTIVITY_GOAL - value))
        return replace(
            click(
                f"每日历练值 {value}/{ACTIVITY_GOAL}，领取一项作战奖励",
                choice,
                tag="daily_claim",
                settle=1.4,
            ),
            points=value,
            proof=str(_row_amount(f, choice)),
        )
    if f.yellow(CLAIM_ALL, 1100):
        return uncertain("只看见批量领取按钮")
    if not (f.grey(CLAIM_ALL, 1950) or f.text("今日已完成|全部领取完毕|暂无可领取|暂无可领")):
        return uncertain("未能核实作战任务的可领取状态")
    return replace(finish(f"每日历练值 {value}/{ACTIVITY_GOAL}，当前无待领奖励"), points=value)
