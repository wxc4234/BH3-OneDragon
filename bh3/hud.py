# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Click-through game HUD. Only sanitized metrics and task states reach this view."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer, Slot
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget

from .config import ACTIVITY_GOAL, HUD_MODES, TASKS
from .vision import Marker, Scan

TOP = 84
WIDTH = 452
COLD = "#65e7ff"
WARM = "#ffcc68"
WHITE = "#f7fbff"
MUTED = "#a4bada"


@dataclass
class Status:
    title: str = "连接崩坏3"
    phase: str = "starting"
    index: int = 0
    total: int = 0
    scan: Scan = field(default_factory=Scan)
    qr: bool = False
    until: float = 0
    paused: bool = False

    @property
    def state(self):
        return "paused" if self.paused else self.phase

    @property
    def accent(self):
        return WARM if self.state in ("login", "paused") else COLD

    def heading(self):
        if self.state == "login":
            return "请用手机扫码登录" if self.qr else "请在游戏内完成登录"
        if self.state == "paused":
            return "已暂停  ·  " + self.title
        return self.title

    def subtitle(self, now):
        if self.state == "login":
            left = max(0, math.ceil(self.until - now))
            return f"等待本人操作   {left // 60:02}:{left % 60:02}  ·  登录后继续"
        if self.state == "paused":
            return "F8 继续    F9 停止"
        if self.state == "starting":
            return "准备中  ·  请保持游戏在前台"
        if self.state == "waiting":
            return "识别中    F7 切换显示    F8 暂停"
        if self.scan.private:
            return "核对登录状态  ·  保留当前区服"
        if self.scan.activity is not None:
            return f"历练值 {self.scan.activity}/{ACTIVITY_GOAL}    F8 暂停    F9 停止"
        return "运行中    F8 暂停    F9 停止"


def label(p, rect, value, color=WHITE, size=13, bold=False, align=Qt.AlignmentFlag.AlignLeft):
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(size)
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    p.setPen(QColor(color))
    txt = p.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, int(rect.width()))
    p.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, txt)


def stroke(color, width):
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)


def rounded(p, box, radius, fill, border=None):
    p.setPen(stroke(border, 1) if border else Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    p.drawRoundedRect(box, radius, radius)


def orb(p, status, now):
    """A luminous status sphere with an orbiting indicator and a stable center glyph."""
    p.save()
    p.translate(35, 35)
    p.setPen(Qt.PenStyle.NoPen)
    glow = QRadialGradient(0, 0, 35)
    tint = QColor(status.accent)
    tint.setAlpha(112)
    glow.setColorAt(0.47, tint)
    tint.setAlpha(0)
    glow.setColorAt(1, tint)
    p.setBrush(glow)
    p.drawEllipse(QPointF(), 35, 35)
    p.setBrush(QColor("#07162e"))
    p.setPen(stroke("#425c79", 1))
    p.drawEllipse(QPointF(), 26, 26)
    light = QRadialGradient(-6, -11, 33)
    for stop, blue, gold in [
        (0, "#7aeeff", "#fff2b7"),
        (0.43, "#257ffc", "#f0a732"),
        (1, "#103990", "#994812"),
    ]:
        light.setColorAt(stop, QColor(gold if status.accent == WARM else blue))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(light)
    p.drawEllipse(QPointF(), 20, 20)
    p.setBrush(Qt.BrushStyle.NoBrush)
    arc = QRectF(-23.5, -23.5, 47, 47)
    angle = 90 if status.state == "paused" else int(90 - now * 138) % 360
    for offset, span, color in [(0, 99, status.accent), (125, 26, WHITE), (182, 97, status.accent)]:
        p.setPen(stroke(color, 2.25))
        p.drawArc(arc, (angle + offset) * 16, span * 16)
    if status.state == "login":
        p.setPen(stroke("#152139", 2.1))
        for x, y in [(-8, -8), (2, -8), (-8, 2)]:
            p.drawRoundedRect(QRectF(x, y, 6, 6), 1, 1)
        p.drawLine(2, 3, 7, 3)
        p.drawLine(7, 3, 7, 8)
        p.drawPoint(2, 8)
    elif status.state == "paused":
        for x in (-6, 2):
            rounded(p, QRectF(x, -8, 4, 16), 1.7, "#14213b")
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(WHITE))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(*point)
                    for point in [
                        (-13, -2),
                        (-1, -9),
                        (14, -9),
                        (6, -4),
                        (0, -4),
                        (-2, -2),
                        (5, -2),
                        (-2, 2),
                        (-6, 2),
                        (-11, 9),
                        (-8, 0),
                    ]
                ]
            )
        )
        p.setBrush(QColor("#9ef4ff"))
        p.drawPolygon(QPolygonF([QPointF(*point) for point in [(-8, 10), (4, 2), (11, 2), (-2, 10)]]))
        p.setPen(stroke("#ffdb88", 1.7))
        p.drawLine(9, 6, 9, 10)
        p.drawLine(7, 8, 11, 8)
    p.restore()


def draw_status(p, width, status, now, mode="状态球", y=4):
    if mode == "关闭":
        return
    compact = mode == "仅小球" and status.state not in ("login", "paused")
    span = 70 if compact else WIDTH
    scale = min(1, (width - 6) / span)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate((width - span * scale) / 2, y)
    p.scale(scale, scale)
    if not compact:
        grad = QLinearGradient(48, 0, WIDTH, 55)
        grad.setColorAt(0, QColor(14, 34, 63, 246))
        grad.setColorAt(1, QColor(8, 19, 39, 244))
        rounded(p, QRectF(52, 8, 396, 58), 29, "#35010818")
        rounded(p, QRectF(50, 6, 398, 57), 28, grad, "#506b91")
        accent = status.accent
        label(p, QRectF(82, 11, 172, 24), status.heading(), WHITE, 15, True)
        label(p, QRectF(82, 33, 219, 22), status.subtitle(now), MUTED, 12)
        badge = f"{status.index} / {status.total}" if status.index else "准备"
        rounded(p, QRectF(255, 14, 52, 19), 9, "#244056" if accent == COLD else "#453929")
        label(p, QRectF(255, 13, 52, 20), badge, accent, 11, True, Qt.AlignmentFlag.AlignCenter)
        p.setPen(stroke("#38506c", 1))
        p.drawLine(319, 18, 319, 51)
        tick = status.scan
        label(p, QRectF(333, 12, 35, 21), "OCR", accent, 12, True)
        cost = f"{tick.ms} ms" if tick.ms is not None else "待识别"
        label(p, QRectF(363, 12, 64, 21), cost, WHITE, 12, True, Qt.AlignmentFlag.AlignRight)
        metrics = (
            "登录保护"
            if tick.private or status.state == "login"
            else f"文字 {tick.words}   图标 {tick.icons}"
        )
        label(p, QRectF(333, 33, 99, 21), metrics, MUTED, 11)
        if status.index and status.total:
            rounded(p, QRectF(84, 58, 221, 2), 1, "#314864")
            rounded(p, QRectF(84, 58, 221 * min(1, status.index / status.total), 2), 1, accent)
    orb(p, status, now)
    p.restore()


def marker_rect(mark, width, height):
    x, y, w, h = mark.rect
    return QRectF(x * width / 1280, y * height / 720, w * width / 1280, h * height / 720)


def draw_markers(p, width, height, scan, detailed):
    if scan.private:
        return
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if detailed:
        for mark in scan.markers:
            r = marker_rect(mark, width, height)
            col = "#64e8ff" if mark.kind == "OCR" else "#ffd775"
            p.setPen(stroke("#aa081122", 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 4, 4)
            p.setPen(stroke(col, 1.5))
            p.drawRoundedRect(r, 4, 4)
            x = max(2, min(width - 79, r.left()))
            y = r.top() - 21 if r.top() > 23 else r.bottom() + 2
            box = QRectF(x, max(1, min(height - 20, y)), 75, 19)
            rounded(p, box, 4, "#ef0b1b31")
            label(p, box, f"{mark.kind} {mark.confidence}%", col, 11, True, Qt.AlignmentFlag.AlignCenter)
    if scan.target is not None:
        x, y = scan.target
        p.translate(x * width / 1280, y * height / 720)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for color, size in [("#a107142a", 4), ("#76ffd6", 2)]:
            p.setPen(stroke(color, size))
            p.drawEllipse(QPointF(), 13, 13)
            for _ in range(4):
                p.drawLine(0, -10, 0, -17)
                p.rotate(90)
        p.setPen(stroke(WHITE, 3))
        p.drawPoint(0, 0)
    p.restore()


class Layer(QWidget):
    """Independent layered window with no mouse input, keyboard focus or game-process integration."""

    def __init__(self, status):
        flag = Qt.WindowType
        super().__init__(
            None,
            flag.Tool
            | flag.FramelessWindowHint
            | flag.WindowStaysOnTopHint
            | flag.WindowTransparentForInput
            | flag.WindowDoesNotAcceptFocus
            | flag.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("崩坏3一条龙 · 运行状态")
        self.status = status
        self.mode = "状态球"
        self.bounds = None
        self.scanned_at = 0.0
        self.active_markers = False
        self.resize(1, 1)

    def place(self, bounds):
        from .windows import position_overlay

        # Only the recognition view needs a full-size backing store.
        if self.mode != "识别详情" or self.status.state in ("login", "paused"):
            x, y, w, h = bounds
            bounds = x, y, w, min(h, math.ceil(TOP * self.devicePixelRatioF()))
        if self.bounds != bounds or not self.isVisible():
            hwnd = int(self.winId())
            if not self.isVisible():
                self.show()
            if not position_overlay(hwnd, bounds):
                self.hide()
                return
            self.bounds = bounds
            self.update()

    def fresh(self, now):
        return (
            self.mode == "识别详情"
            and self.status.state not in ("login", "paused")
            and now - self.scanned_at < 0.85
        )

    def refresh(self, now):
        fresh = self.fresh(now)
        if fresh != self.active_markers:
            self.active_markers = fresh
            self.update()
        else:
            self.update(QRect(max(0, (self.width() - WIDTH) // 2 - 3), 0, WIDTH + 6, TOP))

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.fillRect(event.rect(), Qt.GlobalColor.transparent)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            now = time.monotonic()
            if self.fresh(now):
                draw_markers(p, self.width(), self.height(), self.status.scan, True)
            draw_status(p, self.width(), self.status, now, self.mode)


def active_bounds(game):
    from .windows import Interrupted, foreground

    if game is None or foreground() != game.hwnd:
        return None
    try:
        return game.geometry()
    except Interrupted:
        return None


class GameHud(QObject):
    """Own the status window for a single GUI run. All slots execute on the GUI thread."""

    def __init__(self, owner, config, plan, flags):
        super().__init__(owner)
        self.owner = owner
        self.current = None
        self.flags = flags
        self.plan = tuple(plan)
        self.initial = HUD_MODES.index(config.hud_mode)
        self.notify = config.login_notify
        self.status = Status(total=len(plan))
        self.layer = Layer(self.status)
        self.tray = None
        self.closed = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(65)

    @Slot(object)
    def bind(self, game):
        if not self.closed:
            self.current = game
            self.tick()

    @Slot(object)
    def scanned(self, scan):
        if self.closed:
            return
        self.status.scan = scan
        self.layer.scanned_at = time.monotonic()
        self.layer.update()

    def remind(self):
        if QApplication.platformName() != "windows":
            return
        QApplication.alert(self.owner, 10000)
        if not QSystemTrayIcon.isSystemTrayAvailable() or not QSystemTrayIcon.supportsMessages():
            QApplication.beep()
            return
        if self.tray is None:
            self.tray = QSystemTrayIcon(self.owner.windowIcon(), self)
            self.tray.setToolTip("崩坏3一条龙")
        self.tray.show()
        action = "请用手机扫描游戏中的二维码" if self.status.qr else "请在游戏内完成账号登录或验证"
        self.tray.showMessage(
            "崩坏3一条龙 · 等待登录",
            action + "。完成后切回游戏，助手会重新识别。",
            QSystemTrayIcon.MessageIcon.Information,
            10000,
        )

    def report(self, code, phase, line):
        if self.closed:
            return
        s = self.status
        if code in self.plan:
            s.index = self.plan.index(code) + 1
            s.title = TASKS[code].title
        elif self.current is not None:
            s.title = "登录与登舰"
        if phase == "login":
            first = s.phase != "login"
            s.phase = phase
            s.qr = "扫码" in line
            if first:
                s.until = self.flags.login_until or time.monotonic() + 600
                if self.notify:
                    self.remind()
        elif phase and phase != "paused" and not (s.phase == "login" and self.flags.login_until):
            if self.tray is not None:
                self.tray.hide()
            s.phase = phase
        self.layer.update()

    @Slot()
    def tick(self):
        if self.closed:
            return
        mode = HUD_MODES[(self.initial + self.flags.hud_cycles) % len(HUD_MODES)]
        paused = self.flags.pause.is_set()
        if self.layer.mode != mode or self.status.paused != paused:
            self.layer.mode = mode
            self.status.paused = paused
            self.layer.update()
        bounds = None
        if mode != "关闭" and not self.flags.stop.is_set() and not self.flags.finished.is_set():
            bounds = active_bounds(self.current)
        if bounds is None:
            if self.layer.isVisible():
                self.layer.hide()
            return
        self.layer.place(bounds)
        self.layer.refresh(time.monotonic())

    def finish(self):
        if self.closed:
            return
        self.closed = True
        self.timer.stop()
        self.current = None
        if self.tray is not None:
            self.tray.hide()
        self.layer.hide()
        self.layer.deleteLater()
        self.deleteLater()


def sample_status():
    return Status("冒险委托", "running", 4, 12, Scan(83, 16, 3, activity=420))


def backdrop(p, rect):
    gradient = QLinearGradient(0, 0, rect.width(), rect.height())
    gradient.setColorAt(0, QColor("#132c4e"))
    gradient.setColorAt(0.5, QColor("#244b72"))
    gradient.setColorAt(1, QColor("#122540"))
    rounded(p, QRectF(rect), 12, gradient)


def sample_markers(p, width, height, top):
    p.save()
    p.translate(0, top)
    marks = (Marker("OCR", (230, 165, 205, 90), 98), Marker("模板", (774, 165, 168, 90), 96))
    draw_markers(p, width, height, Scan(markers=marks, target=(858, 210)), True)
    p.restore()


class Preview(QWidget):
    """Same renderer as the live layer, using only fictional metrics."""

    def __init__(self, mode, *, gallery=False):
        super().__init__()
        self.gallery = gallery
        self.set_mode(mode)

    def set_mode(self, mode):
        self.mode = mode
        self.setFixedHeight(348 if self.gallery else 151 if mode == "识别详情" else 88)
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            backdrop(p, self.rect())
            width = self.width()
            if self.mode == "关闭":
                label(
                    p,
                    QRectF(self.rect()),
                    "游戏内悬浮显示已关闭",
                    WHITE,
                    14,
                    True,
                    Qt.AlignmentFlag.AlignCenter,
                )
                return
            running = sample_status()
            draw_status(p, width, running, 1.2, self.mode, 8)
            if self.gallery:
                login = Status("登录与登舰", "login", 1, 12, Scan(73, private=True), qr=True, until=578)
                draw_status(p, width, login, 2.3, "状态球", 93)
                running.paused = True
                draw_status(p, width, running, 3, "状态球", 178)
                sample_markers(p, width, 210, 245)
            elif self.mode == "识别详情":
                sample_markers(p, width, 210, 58)
