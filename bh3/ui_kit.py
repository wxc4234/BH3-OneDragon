# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Shared Qt components for the desktop panel. No game I/O."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

BLUE = "#1662df"
INK = "#182a45"
MUTED = "#657790"
TEAL = "#0c876f"
LINE = "#e1e7f0"

ICONS = {
    "queue": '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="m6 9 1.3 1.3L10 7.5m3 1.5h5M6 15l1.3 1.3L10 13.5m3 1.5h5"/>',
    "realm": '<path d="m12 2 8 5v10l-8 5-8-5V7Zm0 0v20M4 7l8 5 8-5M4 17l8-5 8 5"/>',
    "team": '<path d="m3 3 5 1 11 12-3 3L4 8Zm18 0-5 1-2.8 3M9 13l-6 6m1-6 7 7m2 0 7-7m-2 5 3 3"/>',
    "ship": '<path d="M4 13V7h16v6M9 7V3h6v4M2 13l10-3 10 3-3 6M2 13l3 6m7-9v9M2 21c3 0 3-2 5-2s3 2 5 2 3-2 5-2 3 2 5 2"/>',
    "options": '<path d="M3 6h5m4 0h9M3 12h10m4 0h4M3 18h3m4 0h11"/><circle cx="10" cy="6" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="8" cy="18" r="2"/>',
    "time": '<path d="M4 9a8.5 8.5 0 1 1 0 6M3 4v6h6M12 7v5l3 2"/>',
    "check": '<path d="m4 12 5 5L20 6"/>',
    "play": '<path d="M6 4v16l14-8Z" fill="currentColor" stroke-width="1.4"/>',
    "up": '<path d="m6 15 6-6 6 6"/>',
    "down": '<path d="m6 9 6 6 6-6"/>',
    "save": '<path d="M5 3h12l4 4v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm2 0v6h9V3M7 21v-8h10v8"/>',
    "eye": '<path d="M2 12q10-15 20 0-10 15-20 0Z"/><circle cx="12" cy="12" r="3"/>',
    "shield": '<path d="m12 2 8 3v6q0 7-8 11-8-4-8-11V5Zm-3 10 2 2 4-5"/>',
    "folder": '<path d="M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18"/>',
    "pause": '<path d="M8 5v14m8-14v14" stroke-width="4"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor"/>',
    "next": '<path d="M4 12h15m-6-6 6 6-6 6"/>',
    "screen": '<rect x="2.8" y="4" width="18.4" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/>',
    "close": '<path d="m6 6 12 12M6 18 18 6"/>',
    "reload": '<path d="M20 9a8.5 8.5 0 1 0-.4 7M21 4v6h-6"/>',
    "spark": '<path d="m10 4 2.2 6.8L19 13l-6.8 2.2L10 22l-2.2-6.8L1 13l6.8-2.2ZM19 2v6m-3-3h6"/>',
}


def vector(name, color=MUTED, size=18):
    body = ICONS[name].replace("currentColor", color)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def style(widget, name):
    widget.setObjectName(name)
    return widget


def text(s, kind="body", wrap=False):
    t = style(QLabel(s), kind)
    t.setTextFormat(Qt.TextFormat.PlainText)
    t.setWordWrap(wrap)
    if wrap:
        t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return t


def button(s, icon="", kind="plain", color=None, tip=None):
    b = style(QPushButton(s), kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setMinimumHeight(34)
    if icon:
        b.setIcon(vector(icon, color or ("#ffffff" if kind == "primary" else BLUE)))
        b.setIconSize(QSize(17, 17))
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if not s:
        b.setFixedSize(29, 29)
        b.setIconSize(QSize(16, 16))
    return b


def layout(parent=None, *, horizontal=False, margin=0, gap=10):
    result = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    if isinstance(margin, int):
        margin = (margin,) * 4
    result.setContentsMargins(*margin)
    result.setSpacing(gap)
    return result


def row(*elements, gap=10):
    result = layout(horizontal=True, gap=gap)
    for obj in elements:
        if obj is None:
            result.addStretch()
        elif isinstance(obj, QLayout):
            result.addLayout(obj)
        else:
            result.addWidget(obj)
    return result


def card(title="", margin=19, gap=13, kind="card"):
    frame = style(QFrame(), kind)
    inside = layout(frame, margin=margin, gap=gap)
    if title:
        inside.addWidget(text(title, "h2"))
    return frame, inside


def line():
    frame = style(QFrame(), "line")
    frame.setFixedHeight(1)
    return frame


def scroller():
    view = QScrollArea()
    view.setWidgetResizable(True)
    view.setFrameShape(QFrame.Shape.NoFrame)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget()
    view.setWidget(body)
    return view, layout(body, gap=15, margin=(0, 0, 5, 2))


class Combo(QComboBox):
    """Do not change settings accidentally while scrolling a page."""

    def wheelEvent(self, e):
        e.ignore()


class Spin(QSpinBox):
    def wheelEvent(self, e):
        e.ignore()


def combo(options, value=None, width=0):
    result = Combo()
    result.addItems(list(options))
    if value is not None:
        result.setCurrentText(value)
    if width:
        result.setFixedWidth(width)
    return result


def number(start, end, value, suffix=""):
    result = Spin()
    result.setRange(start, end)
    result.setValue(value)
    result.setSuffix(suffix)
    result.setFixedWidth(108)
    return result


def checkbox(s, value=False):
    result = QCheckBox(s)
    result.setChecked(value)
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    return result


def field(label, control):
    box = layout(gap=6)
    box.addWidget(text(label, "caption"))
    box.addWidget(control)
    return box


class Elide(QLabel):
    def __init__(self, s, kind="caption"):
        super().__init__(s)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setObjectName(kind)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(s)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        s = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, s)
        p.end()


class Switch(QCheckBox):
    def __init__(self, label, checked=False):
        super().__init__()
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.setFixedSize(38, 26)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(BLUE if self.isChecked() else "#c2cedf"))
        if not self.isEnabled():
            p.setOpacity(0.5)
        p.drawRoundedRect(QRectF(1, 3, 36, 20), 10, 10)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(27 if self.isChecked() else 11, 13), 7.1, 7.1)
        if self.hasFocus():
            p.setPen(QPen(QColor("#70a6ff"), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(0.5, 0.5, 37, 25), 12, 12)
        p.end()


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(92, 92)
        self.current = self.total = 0

    def set(self, current, total):
        self.current, self.total = current, total
        self.setAccessibleName(f"已核验 {current} 项，共 {total} 项")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(7, 7, 78, 78)
        p.setPen(QPen(QColor("#e4ecfa"), 8))
        p.drawEllipse(box)
        ratio = min(1, self.current / max(1, self.total))
        gradient = QLinearGradient(2, 90, 87, 0)
        gradient.setColorAt(0, QColor("#1753dc"))
        gradient.setColorAt(0.66, QColor("#228dff"))
        gradient.setColorAt(1, QColor("#20c2c6"))
        pen = QPen(gradient, 8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        if ratio:
            p.drawArc(box, 90 * 16, -round(5760 * ratio))
        font = QFont("Segoe UI")
        font.setPixelSize(23)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(INK))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{int(ratio * 100)}%")
        p.end()


class TaskRow(QFrame):
    def __init__(self, desc, enabled):
        super().__init__()
        self.setObjectName("task")
        self.setFixedHeight(67)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        main = layout(self, horizontal=True, margin=(15, 6, 10, 6), gap=12)
        self.toggle = Switch("启用" + desc.title, enabled)
        main.addWidget(self.toggle)
        info = layout(gap=2)
        info.addStretch()
        self.title = text(desc.title, "item")
        self.summary = Elide(desc.desc)
        info.addWidget(self.title)
        info.addWidget(self.summary)
        info.addStretch()
        main.addLayout(info, 1)
        self.badge = text("", "badge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setFixedSize(68, 25)
        main.addWidget(self.badge)
        self.up = button("", "up", "tool", MUTED, "上移" + desc.title)
        self.down = button("", "down", "tool", MUTED, "下移" + desc.title)
        self.play = button("", "play", "single", BLUE, "单独运行" + desc.title)
        main.addLayout(row(self.up, self.down, self.play, gap=2))

    def status(self, label, tone="neutral"):
        colors = {
            "neutral": ("#657893", "#edf1f6"),
            "ok": ("#007e64", "#ddf6ec"),
            "accent": ("#1a61cc", "#e6efff"),
            "warn": ("#a56711", "#fff1d2"),
            "bad": ("#b83942", "#ffebed"),
        }
        fg, bg = colors[tone]
        self.badge.setText(label)
        self.badge.setStyleSheet(
            f"color:{fg}; background:{bg}; border-radius:6px; font-size:12px; font-weight:600;"
        )
        self.setProperty("active", label == "进行中")
        self.style().unpolish(self)
        self.style().polish(self)

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:
            self.setToolTip(self.summary.toolTip())
        return super().event(e)
