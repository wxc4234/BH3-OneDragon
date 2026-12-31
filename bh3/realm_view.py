# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Walk to a frontal viewpoint before comparing an entire group of gates."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from .config import REALM_DOORS
from .doors import portal_shapes, target
from .flow import Step, stop, wait
from .realm_arena import ground_step, obstruction, platform, violet_platform, violet_step
from .realm_final import FINAL_MOVES, FINAL_TURNS

MOVES = FINAL_MOVES | {
    "er_unblock",
    "er_orbit_step",
    "er_pass_stall",
    "er_ground",
    "er_centre_side",
    "er_centre_back",
    "er_centre_forward",
}
TURNS = FINAL_TURNS | {"er_survey_left", "er_survey_right", "er_orbit_turn"}
ORBIT_SEGMENTS = 9


def turn(dx, count):
    dx = min(190, max(-190, dx))
    return Step(
        "look",
        "转动视角 · 正对整排传送门",
        (dx, 0),
        tag="er_survey_left" if dx < 0 else "er_survey_right",
        proof=str(count),
        settle=0.24,
    )


@dataclass
class Overview:
    centered: bool = False
    ground_steps: int = 0
    escapes: int = 0
    orbit_steps: int = 0
    orbit_turns: int = 0
    orbit_side: int = 0
    stall_steps: int = 0
    stall_side: int = 0
    expected: int = 0
    compared: bool = False
    shifts: int = 0
    backs: int = 0
    forwards: int = 0
    turns: int = 0
    direction: int = 0

    @property
    def framing(self):
        return bool(
            self.shifts or self.backs or self.forwards or self.turns or self.compared or self.stall_steps
        )

    @property
    def active(self):
        return self.framing or self.centered or bool(self.ground_steps or self.orbit_steps)

    def commit(self, d):
        # A later occlusion must not shrink a previously corroborated row.
        if d.proof in {"2", "3", "4"}:
            self.expected = max(self.expected, int(d.proof))
        if d.tag == "er_unblock":
            self.escapes += 1
        elif d.tag == "er_orbit_step":
            self.orbit_steps += 1
            self.orbit_side = 1 if d.point[1] > 0 else -1
        elif d.tag == "er_orbit_turn":
            self.orbit_turns += 1
        elif d.tag == "er_centered":
            self.centered = True
        elif d.tag == "er_pass_stall":
            self.stall_steps += 1
            self.stall_side = 1 if d.point[1] > 0 else -1
            self.direction = -1 if d.point[1] > 0 else 1
        elif d.tag == "er_ground":
            self.ground_steps += 1
        elif d.tag == "er_compare":
            self.compared = True
        elif d.tag == "er_centre_side":
            self.shifts += 1
            # After stepping away from an oblique row, face back towards it.
            self.direction = -1 if d.point[1] > 0 else 1
        elif d.tag == "er_centre_back":
            self.backs += 1
        elif d.tag == "er_centre_forward":
            self.forwards += 1
        elif d.tag in TURNS:
            self.turns += 1

    def orbit(self, f):
        """A bounded circuit looking inwards. Every sideways leg and camera
        adjustment uses a new pair of post-combat frames. No interaction here.
        """
        if self.orbit_steps > self.orbit_turns:
            return Step(
                "look",
                f"绕场找门 · 向场内转动视角 · {self.orbit_steps}/{ORBIT_SEGMENTS}",
                (-self.orbit_side * 136, 0),
                tag="er_orbit_turn",
                proof="orbit",
                settle=0.26,
            )
        if self.orbit_steps >= ORBIT_SEGMENTS:
            return stop("已绕场搜索一轮，未核实传送门，保留当前层")
        view = violet_platform(f)
        teal = platform(f) if view is None else None
        side = self.orbit_side
        if not side:
            side = (
                -1 if (view and view.left_area > view.right_area + 17) or (teal and teal.offset < -55) else 1
            )
        # Start on the more open side. Never flip back and forth during a
        # sweep. Bend inwards or away from a near edge, then re-evaluate.
        forward = 195
        if view:
            heights = [v for v in (view.left, view.right) if v]
            depth = sum(heights) / len(heights)
            forward = 386 if depth < 329 else -194 if depth > 385 else 202
        elif teal:
            forward = 373 if teal.depth < 330 else -234 if teal.depth > 422 else 195
        return Step(
            "walk",
            f"绕场找门 · 向{'右' if side > 0 else '左'}移动观察 · {self.orbit_steps + 1}/{ORBIT_SEGMENTS}",
            (forward, side * 627),
            tag="er_orbit_step",
            proof="orbit",
            settle=0.35,
        )

    def pass_stall(self, doors):
        # The merchant canopy can cover the entire middle glyph. Approach on
        # the open side and remeasure, keeping R released.
        counter = next((d for d in doors if d.kind == "商店摊位" and d.score >= 0.58 and d.h > 101), None)
        seen = [d for d in doors if d.kind in REALM_DOORS.split()]
        if not counter or self.stall_steps >= 5 or len(seen) >= 3 or any(d.h > 100 for d in seen):
            return None
        left, right = counter.x - counter.w // 2, counter.x + counter.w // 2
        blocked = any(d.x < left for d in seen) and any(d.x > right for d in seen)
        if not blocked and not left - 65 <= 640 <= right + 65:
            return None
        side = self.stall_side or (1 if counter.x < 640 else -1)
        offset = abs(counter.x - 640) - counter.w // 2
        # Keep the same route when the projection crosses the centreline.
        # From far away gain parallax first. Near the counter, pass it.
        if counter.h < 215:
            forward, lateral = (183, 481) if offset < 42 else (417, 121)
        else:
            forward, lateral = (145, 348) if offset < -42 else (352, 133) if offset < 40 else (305, 64)
        return Step(
            "walk",
            f"绕开商店摊位 · 从{'右' if side > 0 else '左'}侧查看出口",
            (forward, side * lateral),
            tag="er_pass_stall",
            proof=str(3 if blocked else len(seen)),
            settle=0.43,
        )

    def clear_row(self, named):
        """PC reference on the far side of the counter. The three emblems
        were at x=333/666/938, y=266..269, heights 97/83/80 on a 1280px HUD.
        A large but complete frontal row needs no additional backward step.
        """
        n = len(named)
        if n not in {3, 4} or n < self.expected or any(d.disputed for d in named):
            return False
        left, right = named[0], named[-1]
        heights = [d.h for d in named]
        ys = [d.y for d in named]
        gaps = [b.x - a.x for a, b in pairwise(named)]
        return (
            abs(left.x + right.x - 1280) <= 210
            and 410 <= right.x - left.x <= 846
            and min(gaps) >= 110
            and max(gaps) <= min(gaps) * 1.62
            and min(heights) >= 48
            and max(heights) <= 115
            and max(heights) <= min(heights) * 1.48
            and max(ys) - min(ys) <= 44
            and all(d.score >= 0.62 and 0.59 <= d.w / d.h <= 1.49 for d in named)
        )

    def centre(self, f, doors=(), prompt=None):
        if not doors and not prompt and self.escapes < 2 and obstruction(f) and violet_platform(f) is None:
            return Step(
                "walk",
                "镜头被遮住 · 直行脱离障碍再找门",
                (746, 0),
                tag="er_unblock",
                proof="blocked",
                settle=0.48,
            )
        if self.centered or self.compared or self.orbit_steps:
            return None
        view = platform(f)
        if (
            not view
            and not prompt
            and not self.stall_steps
            and not self.framing
            and not any(d.kind == "商店摊位" for d in doors)
            and not self.clear_row(
                sorted(
                    (d for d in doors if d.kind in REALM_DOORS.split() or d.kind == "商店"), key=lambda d: d.x
                )
            )
            and (purple := violet_platform(f))
        ):
            return violet_step(
                purple,
                self.ground_steps,
                visible=any(d.kind not in ("未展开", "展开中") for d in doors),
                near=any(d.h > 105 for d in doors),
            )
        # On the teal arena one side can be open sky all the way to the
        # character's feet. Move onto the broad area of floor before using
        # gate size to infer a direction, even if a row is already visible.
        if (
            view
            and max(view.left, view.right) >= 498
            and abs(view.offset) >= 115
            and not prompt
            and self.ground_steps < 3
            and (len(doors) >= 2 or self.framing)
        ):
            side = 1 if view.offset > 0 else -1
            return Step(
                "walk",
                f"脱离场边 · 向{'右' if side > 0 else '左'}前方的场地中间移动",
                (213, side * 503),
                tag="er_ground",
                proof=str(len(doors)),
                settle=0.38,
            )
        if (
            self.framing
            or prompt
            or len(doors) >= 2
            or any(d.h > 110 for d in doors)
            or len(portal_shapes(f)) >= 2
        ):
            return None
        if view is None:
            # Alternate arenas can lack the teal rim. Use the door-row geometry in plan().
            return None
        action = ground_step(view, self.ground_steps)
        if action:
            if action.op == "walk" and action.point[0] > 0 and (doors or self.ground_steps >= 1):
                return None
            return action
        if abs(view.offset) <= 56 and 330 <= view.depth <= 421:
            return Step("mark", "已走近场地中间 · 核对门排", tag="er_centered", proof="near")
        # No usable rim. Acquire the row and re-measure the distance instead.
        return None

    def plan(self, f, doors, order, prompt, special, *, shop=True):
        """Only called on a verified post-combat HUD without active enemies."""
        if self.compared:
            return None
        named = sorted(
            (d for d in doors if d.kind in REALM_DOORS.split() or (d.kind == "商店" and d.score >= 0.55)),
            key=lambda d: d.x,
        )
        shapes = portal_shapes(f)
        if not prompt and self.clear_row(named) and len(shapes) <= len(named):
            return self.compare(named, order, special, shop)
        if prompt and len(shapes) == 1 and not named:
            # At the side of the portal its entire visible glyph can shrink
            # to a 9 x 153 px sliver. Backing up along the row does not help.
            x, w, h = shapes[0]
            if h >= 95 and w / h < 0.30 and abs(x - 640) > 90:
                if self.shifts >= 3:
                    return stop("仍贴在门侧，未交互")
                side = 1 if x < 640 else -1
                return Step(
                    "walk",
                    f"离开门侧 · 向{'右' if side > 0 else '左'}前方走到场地中间",
                    (296, side * 564),
                    tag="er_centre_side",
                    proof="edge",
                    settle=0.39,
                )
        if any(d.kind in ("未展开", "展开中") for d in doors) and not named and len(shapes) < 2:
            return None
        # A strong-enemy badge is not a signet. It must not mask a nearby row.
        if len(shapes) < 2 and not named and not prompt:
            if self.direction and self.turns < 5 and not doors and not shapes:
                return turn(self.direction * 157, 0)
            return None
        # A red boss portal has bright decorations above and below the emblem.
        # When all gates have labels, use the measured emblem boxes alone.
        if len(named) >= 3 and len(shapes) > len(named):
            # White sparks, pieces of the same emblem and lit surroundings
            # can be separate components. A fourth gate must be independent.
            extra = [
                s for s in shapes if s[1] >= 22 and min(abs(d.x - s[0]) for d in named) > 98 and s[2] >= 34
            ]
            shapes = sorted([(d.x, d.w, d.h) for d in named] + extra)
        if named and (len(named) >= len(shapes) or len(named) >= 3 and len(shapes) > 4):
            shapes = [(d.x, d.w, d.h) for d in named]
        if not shapes or (not named and len(shapes) <= 1 and not self.shifts):
            if self.expected >= 2 and (prompt or named):
                return wait("等待已识别的门排重新出现")
            return None
        left, right = shapes[0], shapes[-1]
        span = right[0] - left[0]
        offset = (left[0] + right[0]) // 2 - 640
        n = len(shapes)
        height = max(h for _, _, h in shapes)
        near_left = left[2] > right[2]
        skew = max(left[2], right[2]) / max(1, min(left[2], right[2]))
        # The purple arena is wider than the teal one. Get closer until the
        # middle emblem and its neighbours have a clear separation.
        if (
            n == len(named) == 3
            and not prompt
            and self.expected <= 3
            and height < 52
            and span < 365
            and abs(offset) < 110
            and skew < 1.35
            and self.forwards < 3
            and not self.backs
            and not self.shifts
            and f.color((50, 376, 990, 221), (57, 33, 62), (176, 121, 167), 61500)
        ):
            return Step(
                "walk",
                "门排距离较远 · 向前走到中间观察三扇门",
                (388 if height < 44 else 265, 0),
                tag="er_centre_forward",
                proof="3",
                settle=0.36,
            )
        # A clipped second gate next to a full-size glyph means the player is
        # standing in the interaction zone. Back out before panning the camera.
        edge_on = n >= 2 and span < 288 and (skew > 1.9 or min(w / h for _, w, h in shapes) < 0.54)
        if (
            n == 1
            and self.centered
            and not prompt
            and not self.expected
            and named
            and named[0].kind == "商店"
        ):
            return None
        if (prompt or height >= 122 or span >= 825) and not edge_on and self.backs < 4:
            return Step(
                "walk",
                "退出门前范围 · 向后走回场地中间",
                (-446 if prompt or height > 145 else -315, 0),
                tag="er_centre_back",
                proof=str(n),
                settle=0.38,
            )
        # When looking down the row, get out of its plane. For ordinary
        # oblique views move away from the large glyph and open the angle.
        if n >= 2 and skew > 1.42 and self.shifts < 5:
            side = 1 if near_left else -1
            duration = 535 if edge_on else 349 if skew > 2 else 215 if skew > 1.65 else 149
            front = 310 if edge_on and not self.shifts else -167 if height > 86 else 0
            return Step(
                "walk",
                f"向{'右' if side > 0 else '左'}{'前方' if front > 0 else '后方' if front < 0 else '侧'}走回场地中间 · {n} 个门徽",
                (front, side * duration),
                tag="er_centre_side",
                proof=str(n),
                settle=0.39,
            )
        if abs(offset) >= 102 and self.turns < 7:
            return turn(round(offset * 0.3), n)
        if (prompt or height > 82 or span >= 625) and self.backs < 4:
            return Step(
                "walk",
                "后退至场地中间 · 拉开与门排的距离",
                (-242 if height >= 100 or prompt else -164, 0),
                tag="er_centre_back",
                proof=str(n),
                settle=0.38,
            )
        # A 30–45 pixel shop often looks like 黄金 at a distance. A short
        # approach changes the scale without committing to either reading.
        if (
            not prompt
            and named
            and (
                any(d.disputed for d in named)
                or (n == 1 and self.expected < 2 and height < 60 and self.orbit_steps)
            )
        ):
            if self.forwards < 4 and height <= 76 and abs(offset) < 110:
                return Step(
                    "walk",
                    "远处门徽待核实 · 走近后重新比较",
                    (335 if height < 47 else 194, 0),
                    tag="er_centre_forward",
                    proof=str(len(named)),
                    settle=0.26,
                )
            if any(d.disputed for d in named):
                if self.turns < 7:
                    return turn(32 if self.turns % 2 == 0 else -39, n)
                return wait("门徽识别仍有分歧，等待图标稳定")
        if n == 1 and not self.shifts and not self.backs and self.turns < 2:
            return Step(
                "walk",
                "仅见一扇门 · 退到中间观察两侧",
                (-308, 0),
                tag="er_centre_back",
                proof="1",
                settle=0.34,
            )
        if (height < 37 or (height < 48 and len(named) < n)) and self.forwards < 2:
            return Step(
                "walk",
                "从场地中间走近门排，复核门徽",
                (225, 0),
                tag="er_centre_forward",
                proof=str(n),
                settle=0.29,
            )
        if prompt or height > 110 or (n >= 2 and (abs(offset) > 158 or skew > 1.70 or span < 159)):
            if self.turns < 7 and n >= 2 and abs(offset) >= 75:
                return turn(round(offset * 0.3), n)
            return stop("未能从中间看清整排传送门，未选择侧面的门")
        if len(named) < max(self.expected, n) and max(self.expected, n) >= 2:
            if self.backs < 2 and height > 77:
                return Step(
                    "walk",
                    "仍有门徽未读清 · 退回复核",
                    (-184, 0),
                    tag="er_centre_back",
                    proof=str(n),
                    settle=0.33,
                )
            if self.turns < 4:
                # Small alternating corrections allow a different view without
                # accepting the first single detection that happens to be readable.
                return turn(35 if self.turns % 2 == 0 else -46, n)
            return wait(f"已辨认 {len(named)}/{max(self.expected, n)} 扇门，等待门徽稳定")
        if not named:
            return None
        return self.compare(named, order, special, shop)

    @staticmethod
    def compare(named, order, special, shop):
        best = target(named, order, "真我" if special else "", shop=shop)
        if not best:
            return wait("等待真我特殊门展开" if special else "没有允许进入的刻印门")
        names = "、".join(d.kind for d in named)
        reason = "商店优先" if best.kind == "商店" else "按优先级"
        return Step(
            "mark",
            f"已核对门排 {names} · {reason}选{best.kind}",
            tag="er_compare",
            proof=best.kind,
        )
