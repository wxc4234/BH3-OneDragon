# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Local PP-OCRv6 inference and icon matching. All geometry uses the 1280 x 720 client area."""

import re
import time
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .paths import RES

cv2.setNumThreads(2)
Rect = tuple[int, int, int, int]
Point = tuple[int, int]
FULL = (0, 0, 1280, 720)


def normalize(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))


def read_image(path: Path):
    pixels = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if pixels is None:
        raise ValueError("图片无法读取")
    return pixels


def canonical(pixels: np.ndarray) -> np.ndarray:
    h, w = pixels.shape[:2]
    if min(w, h) < 480 or abs(w / h - 16 / 9) > 0.022:
        raise ValueError(f"客户区为 {w}×{h}，请将游戏设为 16∶9，建议 1280×720 或更高")
    if (w, h) == (1280, 720):
        return pixels
    return cv2.resize(pixels, (1280, 720), interpolation=cv2.INTER_AREA if w > 1280 else cv2.INTER_LINEAR)


@dataclass(frozen=True)
class Hit:
    label: str
    rect: Rect
    score: float = 1.0

    @property
    def xy(self) -> Point:
        x, y, w, h = self.rect
        return x + w // 2, y + h // 2

    def inside(self, roi: Rect) -> bool:
        x, y, w, h = roi
        a, b = self.xy
        return x <= a < x + w and y <= b < y + h


class OCR:
    """DB text detection and CTC decoding for the small Chinese PP-OCRv6 model."""

    def __init__(self, folder: Path = RES / "ocr"):
        import onnxruntime as ort

        ort.disable_telemetry_events()

        opt = ort.SessionOptions()
        opt.intra_op_num_threads = 4
        opt.inter_op_num_threads = 1
        opt.add_session_config_entry("session.intra_op.allow_spinning", "0")

        def session(name):
            return ort.InferenceSession(
                str(folder / (name + ".onnx")), sess_options=opt, providers=["CPUExecutionProvider"]
            )

        self.det = session("det")
        self.rec = session("rec")
        self.dname = self.det.get_inputs()[0].name
        self.rname = self.rec.get_inputs()[0].name
        self.charset = [""] + (folder / "ppocrv6_dict.txt").read_text("utf-8").splitlines() + [" "]
        if self.rec.get_outputs()[0].shape[-1] != len(self.charset):
            raise ValueError("OCR 字典和模型不匹配")

    def detect(self, img: np.ndarray) -> list[Rect]:
        h, w = img.shape[:2]
        scale = min(1.45, 1024 / max(h, w))
        dw, dh = (max(32, round(n * scale / 32) * 32) for n in (w, h))
        a = cv2.resize(img, (dw, dh)).astype(np.float32) / 255.0
        a -= np.array([0.485, 0.456, 0.406], np.float32)
        a /= np.array([0.229, 0.224, 0.225], np.float32)
        heat = self.det.run(None, {self.dname: a.transpose(2, 0, 1)[None]})[0][0, 0]
        binary = (heat > 0.29).astype(np.uint8)
        contours = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        boxes = []
        for c in contours:
            x, y, bw, bh = cv2.boundingRect(c)
            if bw < 4 or bh < 4 or cv2.contourArea(c) < 14:
                continue
            patch = heat[y : y + bh, x : x + bw]
            if patch[patch > 0.29].mean() < 0.51:
                continue
            # UI labels are horizontal. Expand the shrunk detection mask without rotating the glyphs.
            pad = max(2, round(0.82 * bw * bh / (bw + bh)))
            left, top = max(0, round((x - pad) * w / dw)), max(0, round((y - pad) * h / dh))
            right, bottom = min(w, round((x + bw + pad) * w / dw)), min(h, round((y + bh + pad) * h / dh))
            if right > left and bottom > top:
                boxes.append((left, top, right - left, bottom - top))
        return sorted(boxes, key=lambda r: r[2] / r[3])[:100]

    def read(self, img: np.ndarray, single=False) -> list[Hit]:
        boxes = [(0, 0, img.shape[1], img.shape[0])] if single else self.detect(img)
        hits = []
        for i in range(0, len(boxes), 8):
            group = boxes[i : i + 8]
            widths = [min(720, max(12, round(48 * w / h))) for _, _, w, h in group]
            batch = np.zeros((len(group), 3, 48, max(64, (max(widths) + 7) // 8 * 8)), np.float32)
            for idx, ((x, y, w, h), width) in enumerate(zip(group, widths)):
                cut = cv2.resize(img[y : y + h, x : x + w], (width, 48)).astype(np.float32)
                batch[idx, :, :, :width] = (cut / 127.5 - 1.0).transpose(2, 0, 1)
            logits = self.rec.run(None, {self.rname: batch})[0]
            for rect, probs in zip(group, logits):
                codes = probs.argmax(axis=1)
                take = (codes != 0) & (codes != np.r_[-1, codes[:-1]])
                if not take.any():
                    continue
                s = normalize("".join(self.charset[ch] for ch in codes[take]))
                confidence = float(probs[np.where(take)[0], codes[take]].mean())
                if s and confidence >= 0.53:
                    hits.append(Hit(s, rect, confidence))
        return sorted(hits, key=lambda hit: (hit.xy[1], hit.xy[0]))


@lru_cache(maxsize=1)
def engine():
    return OCR()


@lru_cache(maxsize=192)
def template(alias: str):
    if not re.fullmatch(r"[a-z0-9_]+", alias):
        raise ValueError("模板名称错误")
    bgr = read_image(RES / "templates" / f"{alias}.png")
    mask = cv2.inRange(bgr, (0, 245, 0), (10, 255, 10))
    mask = cv2.bitwise_not(mask) if cv2.countNonZero(mask) >= 5 else None
    return bgr, mask


@dataclass(frozen=True)
class Marker:
    kind: str
    rect: Rect
    confidence: int


@dataclass(frozen=True)
class Scan:
    """Numeric-only HUD data. No frames, recognized strings or account details cross threads."""

    ms: int | None = None
    words: int = 0
    icons: int = 0
    markers: tuple[Marker, ...] = ()
    target: Point | None = None
    activity: int | None = None
    private: bool = False


class Frame:
    def __init__(self, pixels: np.ndarray, words: list[Hit] | None = None):
        self.img = canonical(pixels)
        self._words = words
        self.sensitive = False
        self.matches: dict[tuple, Hit | None] = {}
        self._crops: dict[tuple, list[Hit]] = {}
        self.evidence: list[Hit] = []
        self._icons = set()
        self._ocr_time = 0.0
        self._ocr_calls = 0
        self._ocr_words = 0

    def _read(self, image, single=False):
        started = time.perf_counter()
        hits = engine().read(image, single=single)
        self._ocr_calls += 1
        self._ocr_time += time.perf_counter() - started
        self._ocr_words += len(hits)
        return hits

    def scan(self, *, private=False, target=None, activity=None):
        ms = max(1, round(1000 * self._ocr_time)) if self._ocr_calls else None
        if private or self.sensitive:
            return Scan(ms=ms, private=True)
        markers = tuple(
            Marker("模板" if id(hit) in self._icons else "OCR", hit.rect, round(100 * hit.score))
            for hit in self.evidence[-12:]
        )
        return Scan(ms, self._ocr_words, len(self._icons), markers, target, activity)

    @property
    def words(self):
        if self._words is None:
            self._words = self._read(self.img)
        return self._words

    def crop(self, roi):
        x, y, w, h = roi
        return self.img[y : y + h, x : x + w]

    def text(self, expr: str, roi: Rect = FULL, confidence: float = 0.66) -> Hit | None:
        hit = max(
            (
                t
                for t in self.words
                if t.score >= confidence and t.inside(roi) and re.search(expr, t.label, re.IGNORECASE)
            ),
            key=lambda t: t.score,
            default=None,
        )
        if hit and hit not in self.evidence:
            self.evidence.append(hit)
        return hit

    def local_words(self, roi: Rect, *, single=False):
        key = (roi, single)
        if key not in self._crops:
            self._crops[key] = [
                Hit(t.label, (t.rect[0] + roi[0], t.rect[1] + roi[1], *t.rect[2:]), t.score)
                for t in self._read(self.crop(roi), single)
            ]
        return self._crops[key]

    def local_text(self, expr: str, roi: Rect, *, single=False, confidence=0.72):
        key = (expr, roi, single, confidence)
        if key not in self.matches:
            found = self.local_words(roi, single=single)
            hit = max(
                (t for t in found if t.score >= confidence and re.search(expr, t.label)),
                key=lambda t: t.score,
                default=None,
            )
            if hit:
                self.evidence.append(hit)
            self.matches[key] = hit
        return self.matches[key]

    def match(self, name: str, roi: Rect = FULL, threshold=0.81, *, scales=(1.0,)) -> Hit | None:
        key = (name, roi, scales)
        if key not in self.matches:
            source = self.crop(roi)
            original, origmask = template(name)
            best = None
            for scale in scales:
                icon, mask = original, origmask
                if scale != 1:
                    icon = cv2.resize(original, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
                    if origmask is not None:
                        mask = cv2.resize(
                            origmask, (icon.shape[1], icon.shape[0]), interpolation=cv2.INTER_NEAREST
                        )
                h, w = icon.shape[:2]
                if source.shape[0] < h or source.shape[1] < w:
                    continue
                corr = cv2.matchTemplate(source, icon, cv2.TM_CCOEFF_NORMED, mask=mask)
                if mask is not None:
                    # Masked OpenCV can report NaN, inf or >1 for low-variance patches.
                    corr[~np.isfinite(corr) | (corr > 1.001)] = -1
                _, score, _, (x, y) = cv2.minMaxLoc(corr)
                if score > 0 and (best is None or score > best.score):
                    best = Hit(name, (x + roi[0], y + roi[1], w, h), min(1.0, score))
            self.matches[key] = best
        hit = self.matches[key]
        if hit and hit.score >= threshold:
            self._icons.add(id(hit))
            if hit not in self.evidence:
                self.evidence.append(hit)
            return hit
        return None

    def icon(self, names: str, roi: Rect, threshold=0.81):
        for name in names.split("|"):
            if m := self.match(name, roi, threshold):
                return m
        return None

    def color(self, roi: Rect, low_rgb, high_rgb, minimum: int):
        mask = cv2.inRange(self.crop(roi), tuple(reversed(low_rgb)), tuple(reversed(high_rgb)))
        return cv2.countNonZero(mask) >= minimum

    def yellow(self, roi: Rect, minimum: int = 1100):
        return self.color(roi, (240, 195, 45), (255, 250, 105), minimum)

    def grey(self, roi: Rect, minimum: int = 1600):
        patch = self.crop(roi)
        spread = patch.max(axis=2) - patch.min(axis=2)
        return int(((spread < 38) & (patch[:, :, 1] >= 85) & (patch[:, :, 1] <= 162)).sum()) >= minimum
