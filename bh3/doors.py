# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Optional local inference for the 25-class Elysian Realm detector."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np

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
    13: "商店",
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


def detect(frame):
    session = model()
    if not session:
        return []
    canvas = np.full((640, 640, 3), 114, np.uint8)
    canvas[140:500] = cv2.resize(frame.img, (640, 360), interpolation=cv2.INTER_LINEAR)
    blob = cv2.dnn.blobFromImage(canvas, scalefactor=1 / 255.0, swapRB=True)
    return decode(session.run(["output0"], {"images": blob})[0])


def target(hits, order, locked=""):
    """Never steer towards a shop or an unrecognised or excluded signet family."""
    if any(h.kind == "敌方血条" for h in hits):
        return None
    choices = [*order, "首领", "强敌"]
    eligible = [h for h in hits if h.kind in choices and (not locked or h.kind == locked)]
    if eligible:
        return min(eligible, key=lambda h: (choices.index(h.kind), abs(h.x - 640), -h.score))
    if locked or any(h.kind not in ("未展开", "展开中") for h in hits):
        return None
    return min(hits, key=lambda h: abs(h.x - 640), default=None)


def steer(door):
    dx = door.x - 635
    near = door.bottom > 405 or door.h > 195
    side = (
        0
        if abs(dx) < 45
        else int(min(255, max(32, abs(dx) * (0.39 if near else 0.86)))) * (1 if dx > 0 else -1)
    )
    front = 0 if abs(dx) > (112 if near else 240) else (88 if near else 285 if door.bottom > 320 else 460)
    return front, side
