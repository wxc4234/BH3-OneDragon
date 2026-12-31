# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Read and verify Deep Sequence buff checkboxes on the PC client."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, replace
from itertools import pairwise

import cv2

from .flow import click, stop, wait

COST_COLUMN = (76, 118, 86, 410)
CHECK_X = 1186
LOAD_RE = r"(?<!\d)([0-9]|[12][0-9]|30)/30(?!\d)"
PAIR = "15+15"


@dataclass(frozen=True)
class Row:
    cost: int
    y: int
    selected: bool | None


def buff_load(f):
    hit = f.text(LOAD_RE, (684, 0, 596, 204), 0.8)
    return int(re.search(LOAD_RE, hit.label)[1]) if hit else None


def checkbox(f, y):
    """Return None for a missing, obscured or ambiguous box, never assume unchecked."""
    area = (CHECK_X - 29, y - 27, 58, 54)
    if f.match("er_buff_check", area, 0.86, scales=(1.0, 0.9, 1.1, 0.8, 1.2)):
        return True
    if f.text("^(已选中|已勾选)$", area, 0.86):
        return True
    patch = f.crop(area)
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 14, 36)
    contours = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]
    # On the PC client each unselected square has a 36 px inner and 42 px outer border.
    square = any(
        32 <= w <= 46
        and 32 <= h <= 46
        and abs(w - h) <= 5
        and abs(x + w // 2 - 29) <= 5
        and abs(top + h // 2 - 27) <= 6
        for x, top, w, h in map(cv2.boundingRect, contours)
    )
    if square and gray[16:38, 18:40].max() < 83 and not f.color(area, (182, 139, 60), (255, 236, 188), 16):
        return False
    return None


def buff_rows(f):
    """Recover both occurrences of a cost, including ones missed by full-screen OCR."""
    rows = []
    for hit in f.words:
        if hit.inside(COST_COLUMN) and hit.score >= 0.82 and hit.label in ("5", "10", "15"):
            cost, y = int(hit.label), hit.xy[1]
            if any(abs(other_y - y) < 24 and other_cost != cost for other_cost, other_y in rows):
                return []
            if not any(abs(other_y - y) < 24 for _, other_y in rows):
                rows.append((cost, y))
    # Scan the gaps too. A single best match misses the second identical 15.
    for cost in (15, 10, 5):
        if sum(c == cost for c, _ in rows) >= 2:
            continue
        x, top, width, height = COST_COLUMN
        bottom = top + height
        gaps = []
        for _, y in sorted(rows, key=lambda item: item[1]):
            gaps.append((top, y - 22))
            top = y + 22
        gaps.append((top, bottom))
        while gaps and sum(c == cost for c, _ in rows) < 2:
            a, b = gaps.pop()
            if b - a < 28:
                continue
            if icon := f.match("er_buff_" + str(cost), (x, a, width, b - a), 0.94):
                y = icon.xy[1]
                rows.append((cost, y))
                gaps.extend([(a, y - 22), (y + 22, b)])
    return [
        Row(cost, y, checkbox(f, y)) for cost, y in sorted(rows, key=lambda item: item[1]) if 140 <= y <= 508
    ]


class BuffPlan:
    """Wait for a new, corroborated state before changing the next checkbox."""

    def __init__(self):
        self.pending = None
        self.scrolled = False
        self.saved = False

    def commit(self, d):
        if d.tag in ("er_buff", "er_buff_retry"):
            self.pending = (d, time.monotonic())
        elif d.tag == "er_buff_scroll":
            self.scrolled = True
        elif d.tag == "er_buff_save":
            self.saved = True
            self.pending = None

    def decide(self, f, enabled):
        """Return a Step while preparing, True for a verified pair, False for manual settings."""
        value = buff_load(f)
        empty = f.text("未选择(?:任何)?增益|尚未选择增益") or f.match(
            "er_no_buff", (460, 181, 202, 206), 0.94
        )
        rows = buff_rows(f)
        if not enabled:
            if empty or value == 0 or (len(rows) >= 2 and all(r.selected is False for r in rows)):
                return stop("本轮增益为空，已关闭自动选择")
            return False
        if (
            not rows
            and not self.pending
            and value is None
            and not empty
            and not (f.text("增益负荷|选择增益|增益效果") or f.match("er_deep", (103, 463, 424, 216), 0.89))
        ):
            # A standalone battle selector has no editable buff list.
            return False
        pair = [r for r in rows if r.cost == 15]
        if len(pair) != 2:
            if (
                not self.scrolled
                and not self.pending
                and len(pair) < 2
                and sum(r.selected is not None for r in rows) >= 2
            ):
                return click(
                    "向下查看两项 15 负荷增益",
                    (651, 459),
                    end=(651, 160),
                    tag="er_buff_scroll",
                    hold=440,
                    settle=1.06,
                )
            return wait("等待读清两项 15 负荷增益，未选择其他增益")
        if pair[1].y - pair[0].y < 40 or any(
            f.text("未解锁|^锁定$|不可选择|无法选择|不可用|购买|消耗水晶", (147, r.y - 24, 1096, 48))
            for r in pair
        ):
            return stop("两项 15 负荷增益位置异常或不可用，未改动选择")
        if len(rows) > 6 or any(b.y - a.y < 37 for a, b in pairwise(rows)):
            return wait("增益行重叠，等待列表稳定")
        # A numeric zero corroborates an empty list, even on layouts without visible borders.
        if value == 0 and not any(r.selected for r in rows):
            rows = [replace(r, selected=False) for r in rows]
        if any(r.selected is None for r in rows):
            return wait("增益勾选框未读清，保留当前选择")
        total = sum(r.cost for r in rows if r.selected)
        if total > 30 or (value is not None and total != value):
            return wait("增益勾选与负荷不一致，等待复核")
        state = "".join("1" if r.selected else "0" for r in rows)
        layout = ",".join(str(r.cost) for r in rows)
        if self.pending:
            prev, started = self.pending
            expected_layout, before, after = prev.proof.split(":")
            if layout != expected_layout or state not in (before, after):
                return wait("增益列表或勾选状态变化，未继续点选")
            if state == before:
                elapsed = time.monotonic() - started
                if elapsed < 2.5:
                    return wait("等待增益勾选生效，复核当前行")
                index = next(i for i, (a, b) in enumerate(zip(before, after)) if a != b)
                if prev.tag == "er_buff_retry" or abs(rows[index].y - prev.point[1]) > 6:
                    return stop("增益勾选未生效，已停止重试，请检查列表")
                if checkbox(f, rows[index].y) is None:
                    return wait("等待确认增益勾选状态，不重复点击")
                return replace(
                    prev,
                    point=(120, rows[index].y),
                    tag="er_buff_retry",
                    note="勾选未生效，改点同一行的负荷标记",
                )
        if self.saved and not all(r.selected == (r.cost == 15) for r in rows):
            return stop("增益保存后选择发生变化，未开战")
        # Only replace a confirmed conflicting selection after both target rows are visible.
        change = next((i for i, r in enumerate(rows) if r.selected and r.cost != 15), None)
        if change is None:
            change = next((i for i, r in enumerate(rows) if r.cost == 15 and not r.selected), None)
        if change is not None:
            row = rows[change]
            after = state[:change] + ("0" if row.selected else "1") + state[change + 1 :]
            target = total - row.cost if row.selected else total + row.cost
            note = "取消冲突的" if row.selected else "勾选"
            return replace(
                click(
                    f"{note} {row.cost} 负荷增益 · {total} → {target}/30",
                    (CHECK_X, row.y),
                    tag="er_buff",
                    hold=115,
                    settle=0.82,
                ),
                proof=f"{layout}:{state}:{after}",
            )
        if empty and value != 30:
            return wait("两项 15 已勾选，等待未选择增益提示消失")
        if not self.saved and (
            save := f.text("^(保存增益|保存增益选择|应用增益)$", (717, 495, 562, 224), 0.88)
        ):
            return replace(click("保存两项 15 负荷增益", save, tag="er_buff_save", settle=1.0), proof=PAIR)
        return True
