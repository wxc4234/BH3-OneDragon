# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Optional local inference for the 25-class Elysian Realm detector."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np

from .config import REALM_DOORS
from .paths import DATA

WEIGHTS = DATA / "models" / "elysian.onnx"
DIGEST = "537e22d962d98c1fad341fa72bba81aaf8ac825ea68ab2033b64384f098d026f"
LABELS = {
    1: "鏖灭",
    2: "真我",
    3: "空梦",
    6: "敌方血条",
    8: "未展开",
    9: "展开中",
    10: "商店",
    11: "戒律",
    12: "螺旋",
    13: "商店摊位",
    14: "天慧",
    15: "繁星",
    17: "无限",
    18: "刹那",
    19: "黄金",
    20: "救世",
    21: "旭光",
    22: "浮生",
    23: "首领",
    24: "强敌",
}


@dataclass(frozen=True)
class Door:
    kind: str
    x: int
    y: int
    w: int
    h: int
    score: float
    disputed: bool = False

    @property
    def bottom(self):
        return self.y + self.h // 2


def decode(raw):
    """Undo 1280×720 to 640×640 letterbox, then use class-independent NMS."""
    if raw.shape != (1, 29, 8400):
        raise ValueError("传送门模型输出尺寸不匹配")
    rows = raw[0].T
    good = rows[rows[:, 4:].max(axis=1) >= 0.52]
    if not len(good):
        return []
    hits = []
    boxes = []
    for row in good:
        cls = int(row[4:].argmax())
        name = LABELS.get(cls)
        if not name or not np.all(np.isfinite(row)):
            continue
        x, y, w, h = np.rint((row[:4] - [0, 140, 0, 0]) * 2).astype(int).tolist()
        score = float(row[cls + 4])
        if not (0 < x < 1280 and 0 < y < 720 and 4 <= w < 1170 and 3 <= h < 700):
            continue
        if name != "敌方血条" and not (65 < x < 1175 and 76 < y < 580 and w < 435 and h < 530):
            continue
        boxes.append([x - w // 2, y - h // 2, w, h])
        hits.append(Door(name, x, y, w, h, score))
    if not hits:
        return []
    indices = cv2.dnn.NMSBoxes(boxes, [h.score for h in hits], 0.51, 0.48)
    return [hits[int(i)] for i in np.asarray(indices).reshape(-1)]


@lru_cache(maxsize=1)
def model(path: Path = WEIGHTS):
    import onnxruntime as ort

    ort.disable_telemetry_events()
    if not path.is_file():
        return None
    if sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("传送门模型校验失败，请重新导入")
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 3
    opt.inter_op_num_threads = 1
    opt.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), sess_options=opt, providers=["CPUExecutionProvider"])


def infer(session, pixels):
    canvas = np.full((640, 640, 3), 114, np.uint8)
    canvas[140:500] = cv2.resize(pixels, (640, 360), interpolation=cv2.INTER_AREA)
    blob = cv2.dnn.blobFromImage(canvas, scalefactor=1 / 255.0, swapRB=True)
    return decode(session.run(["output0"], {"images": blob})[0])


def same_glyph(a, b):
    return abs(a.x - b.x) < max(41, (a.w + b.w) * 0.43) and abs(a.y - b.y) < max(45, (a.h + b.h) * 0.48)


def zoom_gates(session, frame, hits):
    """Enlarge the sides and centre at two different scales on a travel HUD.
    Keep at most one vote per view for a given small emblem. Never turn a
    crop into an enemy or use one dissenting crop to replace a base label.
    """
    result = list(hits)
    votes = [{0: h} for h in hits]
    emblems = {*REALM_DOORS.split(), "商店"}
    for view, (left, top, width) in enumerate(((0, 54, 768), (512, 54, 768), (352, 126, 576)), 1):
        scale = width / 1280
        for item in infer(session, frame.crop((left, top, width, width * 9 // 16))):
            if item.score < 0.66 or item.kind in {"敌方血条", "商店摊位"}:
                continue
            x, y = left + round(item.x * scale), top + round(item.y * scale)
            w, h = round(item.w * scale), round(item.h * scale)
            if not (78 <= x <= 1165 and 123 <= y <= 364 and 11 <= w <= 255 and 14 <= h <= 311):
                continue
            hit = Door(item.kind, x, y, w, h, item.score)
            index = next((i for i, old in enumerate(result) if same_glyph(old, hit)), None)
            if index is None:
                result.append(hit)
                votes.append({view: hit})
                continue
            old = result[index]
            if (
                old.kind in emblems
                and hit.kind in emblems
                and old.h <= 63
                and abs(x - old.x) <= max(12, old.w * 0.4)
                and abs(y - old.y) <= max(12, old.h * 0.4)
                and 0.60 <= h / max(1, old.h) <= 1.55
            ):
                votes[index].setdefault(view, hit)
    for i, views in enumerate(votes):
        kinds = {v.kind for v in views.values()}
        if len(kinds) <= 1:
            continue
        # A distant shop and 黄金 can alternate on the same glyph. Only
        # change a label with agreement from two strong enlarged views.
        base = result[i]
        supported = [v for v in views.values() if v.score >= 0.74]
        winner = next((v for v in supported if sum(x.kind == v.kind for x in supported) >= 2), None)
        if winner and len(kinds) == 2 and sum(v.kind != winner.kind for v in views.values()) == 1:
            result[i] = replace(base, kind=winner.kind, score=winner.score)
        else:
            result[i] = replace(base, disputed=True)
    return result


def detect(frame):
    session = model()
    if not session:
        return []
    if hasattr(frame, "_realm_hits"):
        return list(frame._realm_hits)
    hits = infer(session, frame.img)
    # Never use enlarged crops on menus or during combat.
    if (len(hits) < 3 or any(h.h < 54 for h in hits)) and not any(h.kind == "敌方血条" for h in hits):
        from .realm_hud import travel_hud

        if travel_hud(frame):
            hits = zoom_gates(session, frame, hits)
    frame._realm_hits = tuple(hits)
    return hits


def sighted(frame):
    """Fast stop cue during a long search stride. No OCR and no interaction."""
    session = model()
    if not session:
        return False
    return any(h.score >= 0.65 and h.kind != "商店摊位" for h in infer(session, frame.img))


def target(hits, order, locked="", *, shop=True):
    """A visible merchant or shop gate preempts even a previously tracked signet gate."""
    if any(h.kind == "敌方血条" for h in hits):
        return None
    hits = [h for h in hits if not h.disputed]
    if shop:
        for kind in ("商店摊位", "商店"):
            seen = [h for h in hits if h.kind == kind and h.score >= 0.55]
            if seen:
                return min(seen, key=lambda h: (abs(h.x - 640), -h.score))
    choices = [*order, "首领", "强敌"]
    eligible = [h for h in hits if h.kind in choices and (not locked or h.kind == locked)]
    if eligible:
        return min(eligible, key=lambda h: (choices.index(h.kind), abs(h.x - 640), -h.score))
    hits = [h for h in hits if h.kind not in ("商店", "商店摊位")]
    if locked or any(h.kind not in ("未展开", "展开中") for h in hits):
        return None
    return min(hits, key=lambda h: abs(h.x - 640), default=None)


def landscape(frame):
    # Small in-memory averages of the scenery, away from the hero and the clock.
    return np.concatenate(
        [
            cv2.resize(frame.crop((x, 156, 288, 178)), (16, 9), interpolation=cv2.INTER_AREA)
            for x in (181, 810)
        ],
        axis=1,
    )


def camera_changed(before, frame):
    return float(cv2.absdiff(before, landscape(frame)).mean()) >= 3.5


def flanked(frame):
    """Two clipped, luminous entrance glyphs. Back away, never infer a family from colour."""

    def glyph(x):
        patch = frame.crop((x, 132, 235, 218))
        b, g, r = cv2.split(patch)
        white = (b > 220) & (g > 220) & (r > 224)
        purple = (
            (b > 47) & (r > 49) & (g < 66) & (b.astype(np.int16) - g > 43) & (r.astype(np.int16) - g > 40)
        )
        return white.mean() > 0.053 and purple.mean() > 0.21

    return glyph(0) and glyph(1045)


def portal_shapes(frame):
    """Locate white emblems against violet portals even in a highly oblique view.

    These x coordinates are useful only for framing the group, never for inferring
    which signets a portal offers or deciding to enter it.
    """
    patch = frame.crop((0, 127, 1280, 237))
    b, g, r = cv2.split(patch)
    dark = (g < 80) & (b >= 64) & (r > 19) & (b.astype(np.int16) - g > 51)
    white = (b > 225) & (g > 215) & (r > 219)
    border = cv2.dilate(dark.astype(np.uint8), np.ones((15, 17), np.uint8))
    ink = white & (border > 0)
    columns = (ink.sum(axis=0) >= 4).astype(np.uint8)[None, :]
    groups = cv2.morphologyEx(columns, cv2.MORPH_CLOSE, np.ones((1, 15), np.uint8))[0]
    edges = np.diff(np.r_[0, groups.astype(np.int16), 0])
    shapes = []
    for x, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        region = ink[:, x:end]
        if end - x >= 7 and region.sum() >= 90 and region.any(axis=1).sum() >= 26:
            rows = np.flatnonzero(region.any(axis=1))
            centre = int((x + end) // 2)
            width, height = int(end - x), int(rows[-1] - rows[0] + 1)
            # The first support portrait at the right edge stays fixed when
            # the camera pans. Its white hair against purple is not a portal.
            if abs(centre - 1200) <= 6 and 16 <= width <= 32 and 46 <= height <= 67 and rows[0] + 127 >= 229:
                continue
            shapes.append((centre, width, height))
    return shapes


def portal_centres(frame):
    return [x for x, _, _ in portal_shapes(frame)]


def clipped_side(frame):
    centres = portal_centres(frame)
    if not centres:
        return 0
    return int(min(centres) >= 903) - int(max(centres) <= 377)


def steer(door, previous_side=0):
    # The detector surrounds the white glyph, not the entire gate. At 110 px
    # the interaction zone is already close. Diagonal sprints miss it on PC.
    dx = door.x - 635
    near = door.bottom > 350 or door.h >= 105
    if abs(dx) > 44:
        duration = round(abs(dx) * min(0.96, 48 / max(1, door.h)))
        side = min(190 if not near else 104, max(38, duration))
        if previous_side * dx < 0:
            # A strafe crossed the aim line. Do not undo the entire move.
            # With a small error and a distant glyph gain ground on the next
            # short correction, then stop again to check the interaction.
            side = max(27, min(side // 2, abs(previous_side) // 2))
            forward = 93 if not near and abs(dx) <= 93 else 0
            return forward, side if dx > 0 else -side
        return 0, side if dx > 0 else -side
    front = 62 if door.h >= 160 else 93 if near else 150 if door.h >= 72 else 245 if door.h >= 45 else 410
    side = 0
    return front, side
