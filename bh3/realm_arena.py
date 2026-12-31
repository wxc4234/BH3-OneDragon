# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Estimate the middle of a circular Realm platform from ground visible beside the player."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .flow import Step


@dataclass(frozen=True)
class Platform:
    left: int
    right: int

    @property
    def offset(self):
        # Nearer edges project lower. Move away from the side with less visible ground.
        return self.left - self.right

    @property
    def depth(self):
        return (self.left + self.right) // 2


def platform(f):
    """Return two robust rim heights on the teal circular arena. Exclude the hero and UI.

    Sample each side independently. A high-contrast pet, weapon or pillar can cover
    individual strips. Require a run of teal floor or exposed sky, not one pixel.
    """
    strip = f.crop((40, 272, 1080, 288))
    b, g, r = cv2.split(cv2.resize(strip, (270, 72), interpolation=cv2.INTER_AREA).astype(np.int16))
    colour = (g - r > 17) & (b - r > 12) & (g >= 48) & (b >= 48)
    floor = colour & (abs(b - g) <= 24) & (g <= 164)
    sky = colour & ((g > 173) | ((g - b > 22) & (g > 146)))
    if colour.mean() < 0.32 or sky[:14].mean() < 0.09:
        return None

    def height(start, end):
        values = []
        for x in range(start, end, 12):
            ground = floor[:, x : x + 12].mean(axis=1)
            open_air = sky[:, x : x + 12].mean(axis=1)
            visible = np.convolve((ground > 0.48).astype(float), np.ones(15), mode="valid")
            idx = np.flatnonzero(visible >= 12)
            if len(idx) and (ground[idx[0] :] > 0.34).mean() > 0.52:
                values.append(272 + 4 * (int(idx[0]) + 3))
            elif (open_air[36:] > 0.52).mean() > 0.45:
                values.append(546)
        if len(values) < 2:
            return None
        return int(np.median(values))

    left = height(0, 108)
    right = height(184, 258)
    if left is None or right is None:
        return None
    return Platform(left, right)


def ground_step(view, steps):
    """One bounded correction. Observe the floor again after the player stops."""
    delta, depth = view.offset, view.depth
    side = front = 0
    if abs(delta) >= 32:
        duration = 570 if abs(delta) > 103 else 358 if abs(delta) > 55 else 182
        side = duration if delta > 0 else -duration
    if depth > 407:
        front = -465 if depth >= 473 else -280 if depth >= 435 else -165
    elif depth < 352:
        front = 415 if depth < 326 else 213
    if not front and not side:
        return Step("mark", "已核对场地中间 · 开始观察传送门", tag="er_centered", proof="rim")
    if steps >= 4:
        return None
    direction = ("右" if side > 0 else "左" if side else "") + ("前" if front > 0 else "后" if front else "")
    return Step(
        "walk",
        f"沿场地边缘定位 · 向{direction}走回中间 · 第 {steps + 1} 步",
        (front, side),
        tag="er_ground",
        proof=direction,
        settle=0.41,
    )


@dataclass(frozen=True)
class VioletPlatform:
    left: int
    right: int
    chest: int
    left_area: int
    right_area: int

    @property
    def offset(self):
        return self.left - self.right


def violet_platform(f):
    """Pink fissures and a smooth, desaturated violet floor on the late stages.
    Measure the floor from below so sky above the horizon cannot be the rim.
    The camera can be pushed against the player by an obstacle or the wall.
    """
    area = cv2.resize(f.crop((20, 230, 1224, 324)), (306, 81), interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(area.astype(np.int16))
    violet = (
        (b >= 49)
        & (b <= 170)
        & (r >= 37)
        & (r <= 170)
        & (abs(b - r) <= 34)
        & (g >= 21)
        & (g <= 126)
        & (r - g > 10)
        & (b - g > 14)
    )
    pink = (r > 160) & (b > 121) & (g > 62) & (r - g > 33) & (b - g > 17) & (r - b < 75)
    floor = violet | pink
    gold = (r >= 155) & (g >= 82) & (r - g >= 14) & (r - b >= 63) & (g - b > 22)
    chest = int(gold[:64, 63:243].sum())
    if violet[29:].mean() < 0.23 or pink[13:].sum() < 42 or violet[:12].mean() > 0.62:
        return None

    def rim(start, end):
        heights = []
        for x in range(start, end, 9):
            band = floor[:, x : x + 9].mean(axis=1)
            base = np.convolve((band > 0.59).astype(int), np.ones(11), mode="valid")
            for y in np.flatnonzero(base >= 9):
                if (band[y:] > 0.45).mean() >= 0.62:
                    heights.append(230 + int(y + 1) * 4)
                    break
        return int(np.median(heights)) if len(heights) >= 3 else 0

    left, right = rim(1, 100), rim(210, 296)
    if not left and not right:
        return None
    return VioletPlatform(
        left, right, chest, round(floor[27:, 0:105].mean() * 100), round(floor[27:, 202:297].mean() * 100)
    )


def obstruction(f):
    # A close golden object can completely fill the camera. This test is
    # only a movement cue on a confirmed travel HUD.
    patch = f.crop((186, 112, 913, 396))[::5, ::5].astype(np.int16)
    b, g, r = cv2.split(patch)
    gold = (r > 113) & (r > g + 16) & (g > b + 29) & (g >= 69)
    dark = (r < 44) & (g < 39) & (b < 56)
    return gold.mean() > 0.115 and (gold | dark).mean() > 0.57


def violet_step(view, steps, *, visible, near):
    if steps >= 3:
        return None
    # A golden chest filling the camera or a large area of open floor on
    # just one side takes precedence over any distant, unopened door.
    a, b = view.left_area, view.right_area
    far = min(y for y in (view.left, view.right) if y)
    front = side = 0
    if not visible and not near and view.left > 371 and view.right > 371:
        # Facing the outer rim. The open area is behind the camera, even
        # when the golden object is visible against the edge.
        front = -825 if steps == 0 else -465
        side = 175 if view.offset > 36 else -175 if view.offset < -36 else 0
    elif view.chest >= 280 and max(a, b) >= 45:
        front = 525 if far < 355 else 308
        side = -225 if a > b + 14 else 225 if b > a + 14 else 0
    elif abs(a - b) > 33 and max(a, b) > 58 and far <= 375:
        side = -408 if a > b else 408
        front = 142 if far < 345 else 0
    elif view.left and view.right and abs(view.offset) > 55 and far < 398:
        side = 392 if view.offset > 0 else -392
    elif not visible and not near and view.left and view.right:
        depth = (view.left + view.right) // 2
        if depth < 329 and steps < 2:
            front = 511 if depth < 313 else 337
        elif depth > 385 and steps < 2:
            front = -399
    if not front and not side:
        return None
    direction = ("右" if side > 0 else "左" if side else "") + ("前" if front > 0 else "后" if front else "")
    return Step(
        "walk",
        f"紫色场地 · 向{direction}走离{'宝箱' if view.chest >= 280 else '场边'}并回到中间 · 第 {steps + 1} 步",
        (front, side),
        tag="er_ground",
        proof="violet",
        settle=0.41,
    )
