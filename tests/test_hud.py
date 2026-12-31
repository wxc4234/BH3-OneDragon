# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Exercise the real Qt renderers offscreen. Mock every window and notification boundary."""

import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from bh3 import hud, run, ui, vision, windows
from bh3.config import HUD_MODES, TASKS, Config
from bh3.hud import GameHud, Status
from bh3.run import Switches
from bh3.vision import Frame, Hit, Marker, Scan


@pytest.fixture(scope="module")
def app():
    app = ui.setup_app()
    assert app.platformName() == "offscreen"
    return app


@pytest.fixture
def overlay(app, monkeypatch):
    owner = QWidget()
    owner.setWindowIcon(app.windowIcon())
    game = SimpleNamespace(hwnd=100, geometry=Mock(return_value=(-1280, 120, 1280, 720)))
    focus = Mock(return_value=game.hwnd)
    monkeypatch.setattr(windows, "foreground", focus)
    flags = Switches()
    h = GameHud(owner, Config(), ["login", "mail"], flags)
    place = Mock(side_effect=lambda _id, b: h.layer.resize(*b[2:]) or True)
    monkeypatch.setattr(windows, "position_overlay", place)
    yield SimpleNamespace(owner=owner, game=game, focus=focus, place=place, flags=flags, h=h)
    h.finish()
    owner.close()
    app.processEvents()


def test_overlay_no_focus_while_following_verified_client(overlay):
    t = overlay
    h = t.h
    assert h.timer.isActive()
    assert h.layer.parent() is None
    assert h.layer.focusPolicy() == Qt.FocusPolicy.NoFocus
    for flag in (
        Qt.WindowType.WindowTransparentForInput,
        Qt.WindowType.WindowDoesNotAcceptFocus,
        Qt.WindowType.WindowStaysOnTopHint,
    ):
        assert h.layer.windowFlags() & flag
    for attr in (
        Qt.WidgetAttribute.WA_ShowWithoutActivating,
        Qt.WidgetAttribute.WA_TransparentForMouseEvents,
    ):
        assert h.layer.testAttribute(attr)
    h.bind(t.game)
    assert h.layer.isVisible()
    assert t.place.call_args.args[1][:3] == (-1280, 120, 1280)
    assert t.place.call_args.args[1][-1] < 720
    h.tick()
    assert t.place.call_count == 1
    t.game.geometry.return_value = (11, 64, 2560, 1440)
    h.tick()
    assert t.place.call_args.args[1][:3] == (11, 64, 2560)
    t.focus.return_value = 200
    h.tick()
    assert not h.layer.isVisible()
    t.focus.return_value = 100
    h.tick()
    assert h.layer.isVisible()
    t.game.geometry.side_effect = windows.NotReady("最小化")
    h.tick()
    assert not h.layer.isVisible()
    t.game.geometry.side_effect = None
    h.tick()
    assert h.layer.isVisible()
    t.flags.stop.set()
    h.tick()
    assert not h.layer.isVisible()
    h.finish()
    assert not h.timer.isActive()


def test_topmost_placement_never_activates(monkeypatch):
    set_pos = Mock(return_value=True)
    monkeypatch.setattr(windows, "set_window_pos", set_pos)
    assert windows.position_overlay(432, (-1920, 35, 1920, 1080))
    set_pos.assert_called_once_with(432, -1, -1920, 35, 1920, 1080, 0x10)


def test_detail_boxes_f7_pause_and_privacy(overlay):
    t = overlay
    h = t.h
    h.bind(t.game)
    h.report("mail", "running", "开始")
    assert h.status.title == TASKS["mail"].title
    assert (h.status.index, h.status.total) == (2, 2)
    t.flags.hud_cycles += 1
    h.tick()
    assert h.layer.mode == "识别详情"
    assert t.place.call_args.args[1] == t.game.geometry.return_value
    boxes = (Marker("OCR", (120, 330, 200, 48), 99), Marker("模板", (800, 540, 130, 44), 88))
    h.scanned(Scan(87, 7, 1, boxes, (612, 420), 460))
    h.tick()
    assert "460/600" in h.status.subtitle(0)
    assert h.layer.fresh(h.layer.scanned_at + 0.25)
    assert not h.layer.fresh(h.layer.scanned_at + 0.9)

    def alpha(x, y):
        return h.layer.grab().toImage().pixelColor(x, y).alpha()

    assert alpha(612, 420) > 0 and alpha(120, 345) > 0 and alpha(800, 550) > 0
    assert alpha(0, 510) == 0
    h.scanned(Scan(75, 7, 1, boxes, (612, 420), private=True))
    assert alpha(612, 420) == 0 and alpha(120, 345) == 0
    h.scanned(Scan(61, 3, 2, boxes, (612, 420)))
    h.layer.scanned_at -= 1
    h.tick()
    assert alpha(612, 420) == 0
    t.flags.toggle()
    h.tick()
    assert h.status.state == "paused" and "暂停" in h.status.heading()
    assert h.layer.height() < 720
    t.flags.toggle()
    for i in (2, 3, 4):
        t.flags.hud_cycles = i
        h.tick()
        assert h.layer.mode == HUD_MODES[i % 4]
        assert h.layer.isVisible() == (i != 3)


def test_login_notice_dedup_and_no_account_data(overlay, monkeypatch):
    t = overlay
    h = t.h
    tray = Mock()
    system = Mock()
    system.platformName.return_value = "windows"
    monkeypatch.setattr(hud, "QApplication", system)
    monkeypatch.setattr(hud, "QSystemTrayIcon", tray)
    t.flags.hud_cycles = 3
    h.bind(t.game)
    assert not h.layer.isVisible()
    t.flags.login_until = 120.0
    for _ in range(3):
        h.report("", "login", "请扫码 EXAMPLE-PRIVATE")
    assert h.status.qr and "扫码" in h.status.heading()
    assert "01:30" in h.status.subtitle(30)
    assert "00:00" in h.status.subtitle(121)
    assert h.tray.showMessage.call_count == 1
    prompt = str(h.tray.showMessage.call_args)
    assert "EXAMPLE-PRIVATE" not in prompt and "二维码" in prompt
    system.alert.assert_called_once()
    h.report("", "paused", "已暂停")
    h.report("", "running", "继续核对")
    assert h.status.state == "login"
    t.flags.login_until = 0
    h.report("", "running", "进入游戏")
    assert h.status.state == "running"
    assert h.tray.hide.called
    h.report("", "login", "验证")
    assert "扫码" not in h.status.heading() and h.tray.showMessage.call_count == 2
    h.report("", "running", "完成")
    h.notify = False
    h.report("", "login", "验证")
    assert h.tray.showMessage.call_count == 2 and h.status.state == "login"


def test_notification_fallback_does_not_steal_focus(overlay, monkeypatch):
    system = Mock()
    system.platformName.return_value = "windows"
    tray = Mock()
    tray.isSystemTrayAvailable.return_value = False
    monkeypatch.setattr(hud, "QApplication", system)
    monkeypatch.setattr(hud, "QSystemTrayIcon", tray)
    overlay.h.report("", "login", "请扫码登录")
    system.alert.assert_called_once()
    system.beep.assert_called_once()
    tray.assert_not_called()


def test_switches_f7_only_on_press(monkeypatch):
    flags = Switches()
    states = iter([False, True, True, True, False, True, False])
    monkeypatch.setattr(run, "key_down", lambda key: next(states) if key == 0x76 else False)
    monkeypatch.setattr(flags.finished, "wait", Mock(side_effect=[False] * 6 + [True]))
    flags.monitor()
    assert flags.hud_cycles == 2
    assert not flags.pause.is_set() and not flags.stop.is_set()


def test_scan_timing_does_not_trigger_ocr_or_share_text(monkeypatch, frame):
    engine = Mock()
    engine.read.return_value = [Hit("PRIVATE", (20, 30, 170, 34), 0.962)]
    clock = iter([0.12, 0.18, 0.30, 0.33])
    monkeypatch.setattr(vision, "time", SimpleNamespace(perf_counter=lambda: next(clock)))
    monkeypatch.setattr(vision, "engine", lambda: engine)
    f = Frame(frame(icons=[("attack", 1092, 268)]).img)
    assert f.scan() == Scan()
    engine.read.assert_not_called()
    assert f.text("PRIVATE") and f.text("PRIVATE")
    assert f.match("attack", (1010, 200, 270, 310)) and f.match("attack", (1010, 200, 270, 310))
    assert f.local_text("PRIVATE", (100, 150, 300, 155))
    scan = f.scan(target=(33, 33))
    assert (scan.ms, scan.words, scan.icons) == (90, 2, 1)
    assert len(scan.markers) == 3 and scan.markers[0] == Marker("OCR", (20, 30, 170, 34), 96)
    assert scan.markers[1].kind == "模板"
    assert "PRIVATE" not in repr(scan)
    assert f.scan(private=True, target=(33, 33), activity=500) == Scan(ms=90, private=True)
    assert engine.read.call_count == 2


def test_offscreen_preview_and_draft_settings(app, tmp_path):
    win = ui.Window(Config(), {}, directory=tmp_path, preview=True)
    s = win.settings
    try:
        assert s.hud_mode.currentText() == "状态球" and s.notify.isChecked()
        assert not win.modified
        for mode in HUD_MODES:
            s.hud_mode.setCurrentText(mode)
            assert s.hud_preview.mode == mode
            assert not s.hud_preview.grab().isNull()
        s.notify.click()
        assert win.modified and win.value().hud_mode == "关闭" and not win.value().login_notify
        assert win.saved == Config()
        win.value().save(tmp_path)
        assert Config.load(tmp_path) == win.value()
    finally:
        win.close()
    with pytest.raises(ValueError):
        Config(hud_mode="unknown").validate()
    with pytest.raises(ValueError):
        Config(login_notify="0").validate()


def test_hud_lifecycle_bound_to_run_only(tmp_path, app, monkeypatch):
    win = ui.Window(Config(), {}, directory=tmp_path, preview=True)
    monkeypatch.setattr(ui.Work, "start", lambda self: None)
    monkeypatch.setattr(hud, "active_bounds", lambda obj: None)
    try:
        for mode in ("probe", "check"):
            win.start_work(Config(), [], mode)
            assert win.hud is None
            win.finish()
        win.start_work(Config(), ["mail"], "run")
        h = win.hud
        obj = object()
        win.worker.bound.emit(obj)
        win.worker.message.emit("mail", "running", "开始")
        win.worker.scanned.emit(Scan(19, 2, 1))
        app.processEvents()
        assert h.current is obj and h.status.title == "邮件附件" and h.status.scan.ms == 19
        win.finish()
        assert h.closed and win.hud is None
    finally:
        win.close()


def test_login_header_does_not_display_recognized_text():
    s = Status(phase="login")
    assert "登录" in s.heading()
    assert "扫码" not in s.heading()
    s.qr = True
    assert "扫码" in s.heading()
