# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Camera-relative guidance used only after the classroom displays its exit instruction."""

from dataclasses import dataclass

import cv2
import numpy as np

from .vision import Frame


@dataclass(frozen=True)
class Beacon:
    x: int
    bottom: int
    width: int
    height: int


def end_notice(f: Frame):
    return f.text("蓝圈.*结束|交互即可结束关卡|交互.*结束关卡|蓝圈交互|蓝色光圈", (252, 408, 827, 153), 0.69)


def pillars(f: Frame):
    """Find luminous vertical strips, never the health bar or bottom-right skill buttons."""
    x0, y0 = 0, 125
    crop = f.crop((x0, y0, 1072, 595))
    b, g, r = cv2.split(crop.astype(np.int16))
    mask = ((b > 210) & (g > 125) & (b - r > 56) & (g - r > 9) & (b - g > 17)).astype(np.uint8)
    mask[134:324, 30:351] = 0
    mask[339:383, 485:725] = 0
    mask[468:, 390:864] = 0
    mask[511:, 350:894] = 0
    mask[404:, 992:] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((14, 1), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    return [
        Beacon(x0 + int(x) + int(w) // 2, y0 + int(y) + int(h), int(w), int(h))
        for x, y, w, h, area in stats[1:count]
        if h >= 18 and w <= 240 and area > 23
    ]


def find_beacon(f: Frame, previous: Beacon | None = None):
    strips = pillars(f)
    if not strips:
        return None
    best_score = -1.0
    result = None
    for item in strips:
        if item.bottom < 276 or item.height < 20:
            continue
        close = [
            other for other in strips if abs(other.x - item.x) < 68 and abs(other.bottom - item.bottom) < 110
        ]
        left = min(b.x - b.width // 2 for b in close)
        right = max(b.x + b.width // 2 for b in close)
        bottom = max(b.bottom for b in close)
        top = min(b.bottom - b.height for b in close)
        height = bottom - top
        span = right - left
        if height < 23 or span > 210:
            continue
        score = min(len(close), 5) * 16 + min(height, 180) + min(span, 80) * 0.4
        if previous is not None:
            score -= min(60, abs(previous.x - item.x) * 0.12)
        if score > best_score:
            best_score = score
            result = Beacon((left + right) // 2, bottom, span, height)
    return result


def advance(target: Beacon) -> tuple[int, int]:
    """Return forward and right times in ms for one short closed-loop movement."""
    dx = target.x - 606
    bottom = target.bottom
    if bottom >= 650:
        return -min(128, 65 + int((bottom - 650) * 0.75)), 0 if abs(dx) < 108 else (-90 if dx < 0 else 90)
    if bottom < 385:
        forward = 540
    elif bottom < 441:
        forward = 365
    elif bottom < 490:
        forward = 218
    elif bottom < 533:
        forward = 138
    else:
        forward = 68
    if abs(dx) > 256 or (bottom > 454 and abs(dx) > 125) or (bottom >= 535 and abs(dx) > 57):
        forward = 0
    lateral = 0
    if abs(dx) > 36:
        scale = 0.88 if bottom < 424 else (0.5 if bottom < 485 else 0.18)
        lateral = (1 if dx > 0 else -1) * int(min(278, max(25, abs(dx) * scale)))
    return forward, lateral


def interaction(f: Frame):
    # The centre instruction and the actual in-world interaction button are distinct.
    for roi in [(788, 224, 492, 454), (313, 232, 498, 198), (361, 547, 480, 121)]:
        hit = f.text(
            "^(交互|结束关卡|离开关卡|结束教学|退出教学|完成教学|结束训练|离开训练场|结束战斗|结束练习|退出练习|离开关卡|结算关卡|返回舰桥|离开)$",
            roi,
            0.79,
        )
        if hit:
            return hit
    if end_notice(f):
        gear = f.match("interact_gear", (575, 122, 476, 405), 0.84, scales=(1.0, 0.9, 1.1, 1.2))
        r = f.text("^R$", (487, 126, 589, 452), 0.78)
        if gear and r:
            return r
        if gear and gear.score > 0.91:
            return gear
        if r and r.score > 0.9:
            return r
    return None


def classroom_result(f):
    return f.text(
        "最高连击数|战斗结算|通关成功|挑战成功$|教学通关|战斗胜利|关卡完成|^通关奖励$|战斗得分|确认结算|^任务完成!?$"
    )
