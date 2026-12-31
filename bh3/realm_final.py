# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Track the Elysia gate on the long post-boss row. Never interact from position alone."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from .doors import steer
from .flow import Step, stop, wait

# Screen order on the 17/17 red row. Used for camera guidance only.
ORDER = ("真我", "无限", "鏖灭", "戒律", "螺旋", "旭光", "救世")
FINAL_MOVES = {"er_final_walk", "er_final_recover", "er_final_back"}
FINAL_TURNS = {"er_final_aim", "er_final_seek", "er_final_scan"}
FINAL_MARKS = {"er_final_lock", "er_final_check"}
CAPTION = (17, 243, 408, 248)


def elysia_prompt(f):
    return bool(
        f.text("爱莉希雅|真我", CAPTION, 0.76)
        and f.text("传送|挑战|下一层|决战|对战|试炼", CAPTION, 0.74)
        and not f.text(
            "结算|确认|其他英桀|是否|消耗|退出|放弃|复活|重试|商店|梅比乌斯|千劫|阿波尼亚|维尔薇|科斯魔|凯文|无限|鏖灭|戒律|螺旋|旭光|救世",
            CAPTION,
            0.64,
        )
    )


def adjacent_x(doors):
    """Estimate the missing leftmost gate from its neighbours, never a key press."""
    row = sorted(
        (d for d in doors if d.kind in ORDER[1:] and not d.disputed and d.score >= 0.62 and 17 <= d.h <= 160),
        key=lambda d: d.x,
    )
    if not row:
        return None
    first = row[0]
    index = ORDER.index(first.kind)
    gaps = []
    for other in row[1:]:
        slots = ORDER.index(other.kind) - index
        if slots > 0 and abs(other.y - first.y) <= 48:
            gap = (other.x - first.x) / slots
            if 44 <= gap <= 425:
                gaps.append(gap)
    if not gaps and index != 1:
        # A lone far-right emblem tells us which side to look towards,
        # not how far the player is from the row.
        return min(415, first.x - 134)
    width = median(gaps) if gaps else max(60, 3.5 * first.h)
    return round(first.x - index * width)


def pan(dx, tag, note):
    return Step("look", note, (dx, 0), tag=tag, proof="终层", settle=0.23)


@dataclass
class FinalRoute:
    locked: bool = False
    missing: int = 0
    turns: int = 0
    moves: int = 0
    sidestep: int = 0
    backs: int = 0

    @property
    def active(self):
        return self.locked or self.turns > 0 or self.moves > 0

    def commit(self, step):
        if step.tag in FINAL_TURNS:
            self.turns += 1
        if step.tag in FINAL_MOVES:
            self.moves += 1
        if step.tag == "er_final_back":
            self.backs += 1
        if step.tag in {"er_final_lock", "er_final_walk", "er_final_aim"}:
            self.locked = True
            self.missing = 0
        elif self.locked:
            self.missing += 1
        self.sidestep = step.point[1] if step.tag == "er_final_walk" else 0

    def plan(self, f, doors, prompt):
        if prompt and elysia_prompt(f):
            return Step(
                "key", "已核对终层真我传送门 · 前往爱莉希雅", tag="er_enter", proof="真我", settle=2.0
            )
        if self.turns >= 18 or self.moves >= 25:
            return stop("终层仍未核实真我门，保留当前进度")
        if prompt:
            if self.backs >= 3:
                return wait("门前说明未核实为真我或爱莉希雅，不进入其他传送门")
            return Step(
                "walk", "门前说明不匹配 · 退出交互范围重新核对", (-284, 0), tag="er_final_back", settle=0.32
            )
        seen = [d for d in doors if d.kind == "真我" and d.score >= 0.60 and not d.disputed]
        if len(seen) == 1:
            if not self.locked:
                return Step("mark", "终层已识别真我门 · 只跟踪这一扇", tag="er_final_lock", proof="真我")
            gate = seen[0]
            offset = gate.x - 635
            if gate.h < 90 and abs(offset) >= 99:
                return pan(
                    max(-131, min(131, round(offset * 0.265))), "er_final_aim", "转动视角 · 对准终层真我门"
                )
            forward, right = steer(gate, self.sidestep)
            return Step(
                "walk",
                "接近终层真我门 · 等待门前说明",
                (forward, right),
                tag="er_final_walk",
                proof="真我",
                settle=0.25 if gate.h >= 90 else 0.16,
            )
        if self.locked and self.missing == 0:
            return Step("mark", "真我门暂时被遮挡 · 原地复核", tag="er_final_check", proof="真我")
        x = adjacent_x(doors)
        if x is not None:
            delta = x - 635
            if abs(delta) > 91:
                limit = 69 if self.locked and self.missing < 4 else 123
                return pan(
                    max(-limit, min(limit, round(delta * 0.25))), "er_final_seek", "根据相邻门找回真我门"
                )
            if self.missing < 3 and not any(d.h >= 109 for d in doors):
                return Step(
                    "walk", "相邻门已定位 · 走近复核真我门徽", (215, 0), tag="er_final_recover", settle=0.25
                )
            return pan(-39 if self.turns % 2 == 0 else 35, "er_final_seek", "微调视角 · 核对真我门徽")
        if self.locked and self.missing < 4:
            return pan((32, -63, 32)[self.missing - 1], "er_final_seek", "小幅转动 · 找回刚才的真我门")
        unlit = [d for d in doors if d.kind in ("未展开", "展开中")]
        if unlit:
            delta = min(d.x for d in unlit) - 635
            if abs(delta) > 111:
                return pan(
                    max(-126, min(126, round(delta * 0.25))),
                    "er_final_seek",
                    "转向未展开的门排 · 等待真我图标",
                )
            if max(d.h for d in unlit) < 164 and self.moves < 7:
                return Step(
                    "walk", "靠近终层锚点 · 等待门排展开", (311, 0), tag="er_final_recover", settle=0.30
                )
            return wait("等待终层真我门展开")
        return pan(141, "er_final_scan", "环视终层 · 寻找真我门")
