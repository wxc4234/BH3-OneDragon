# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Synthetic OCR and session transitions without launching a client or using credentials."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_integration import Replay, replay
from test_vision import screen

from bh3 import run
from bh3.config import Config, load_records, period, save_json
from bh3.flow import Mission
from bh3.inspect import diagnose, login_view
from bh3.run import Interrupted, NotReady, Runner, Switches
from bh3.vision import Frame, Scan


@pytest.mark.parametrize(
    "word",
    [
        "点击任意处进入游戏",
        "点击任意位置进入游戏",
        "点击屏幕进入",
        "轻触屏幕任意区域进入游戏",
        "点击进入游戏",
        "点击任意处进入舰桥",
    ],
)
def test_confirmed_game_title_for_any_first_task(frame, word):
    f = frame((word, 635, 571))
    for task in ("login", "stamina", "mail", "daily", "prepare", "realm"):
        s = Mission(task, Config()).decide(f)
        assert s.tag == "enter" and s.point == (635, 571)
        assert f.scan(target=s.point) == Scan(private=True)


@pytest.mark.parametrize(
    "word",
    [
        "点击进入商店",
        "点击进入",
        "点击任意处关闭",
        "点击任意处继续",
        "确认登录其他账号",
        "一键登录",
        "请输入验证码",
    ],
)
def test_no_guessing_unrelated_buttons(frame, word):
    f = frame((word, 612, 571))
    assert login_view(f).button is None
    entry = Mission("login", Config())
    entry.entry_only = True
    assert entry.decide(f).op != "click"


@pytest.mark.parametrize(
    "challenge",
    [
        "请扫码登录小米账号",
        "请在手机上确认",
        "请输入验证码",
        "密码登录",
        "登录已过期",
        "登录状态已失效",
        "未登录",
        "请选择登录方式",
        "请选择账号",
        "选择账号",
        "安全验证",
        "请选择一个账号",
        "重新扫码",
        "人机验证",
    ],
)
def test_reauth_overrides_button_and_title(frame, challenge):
    f = frame(
        ("当前账号", 618, 332),
        (challenge, 652, 382),
        ("一键登录", 640, 485),
        ("点击任意处进入游戏", 640, 577),
    )
    d = Mission("login", Config()).decide(f)
    assert d.op == "login" and d.point is None and f.sensitive
    assert f.scan(target=(640, 570), activity=580) == Scan(private=True)


def test_login_tag_detected_without_reading_a_code(frame):
    f = frame(("点击任意位置进入游戏", 640, 557), icons=[("login_scan", 540, 476)])
    assert login_view(f).tag == "qr"
    assert f.scan() == Scan(private=True)
    assert diagnose(f).page == "等待扫码"


def test_ambiguous_buttons_and_unsafe_dialogs(frame):
    m = Mission("login", Config())
    assert (
        m.decide(frame(("欢迎回来", 534, 217), ("快速登录", 547, 421), ("一键登录", 553, 535))).op == "login"
    )
    assert m.decide(frame(("切换账号", 502, 414), ("键登录", 530, 567))).op == "login"
    assert (
        m.decide(frame(("当前账号", 514, 270), ("一键登录", 614, 498), ("同意并继续", 465, 656))).op == "stop"
    )
    assert m.decide(frame(("上次登录", 510, 204), ("正在登录", 648, 564))).op == "wait"
    assert m.decide(frame(("点击任意处进入游戏", 245, 86))).op != "click"
    assert m.decide(frame(("更换账号", 983, 621), ("渠道1服", 644, 635))).op == "login"


@pytest.mark.parametrize(
    ("lines", "result"),
    [
        ([(458, 300, "欢迎回来"), (484, 511, "一键登录")], "session"),
        ([(467, 300, "当前账号"), (484, 511, "使用当前账号登录")], "session"),
        ([(482, 500, "点击任意处进入游戏"), (485, 629, "更换账号")], "enter"),
        ([(505, 534, "点 击 任 意 处 进 入 游 戏")], "enter"),
        (
            [(492, 244, "小米账号"), (485, 333, "选择账号"), (437, 511, "切换账号"), (593, 512, "快速登录")],
            "manual",
        ),
        ([(420, 227, "请使用小米账号扫码登录"), (473, 520, "点击任意处进入游戏")], "qr"),
        ([(455, 318, "请输入验证码"), (480, 518, "一键登录")], "manual"),
    ],
)
def test_local_ocr_session_detection(lines, result):
    f = Frame(screen(lines))
    d = Mission("stamina", Config()).decide(f)
    assert d.tag == result
    assert d.op == ("click" if result in ("enter", "session") else "login")
    stats = f.scan(target=d.point)
    assert stats.ms > 0 and not stats.markers and not stats.target and not stats.words and stats.private


def test_hot_client_does_not_repeat_signin_or_notify(monkeypatch, tmp_path, frame, bridge_frame):
    c = Config()
    events = []
    r = Runner(c, Switches(), lambda _, state, message: events.append((state, message)), directory=tmp_path)
    title = frame(("点击任意处进入游戏", 638, 533), ("切换账号", 740, 635))
    quick = frame(("当前账号", 545, 342), ("一键登录", 642, 480), ("NOT-TO-BE-LOGGED", 707, 389))
    port = Replay([quick] * 3 + [title] * 3 + [bridge_frame] * 2)
    port.w, port.h = 1280, 720
    port.activate = Mock()
    r.switches.monitor = lambda: None
    r.delay = lambda _: None
    monkeypatch.setattr(run, "admin", lambda: True)
    monkeypatch.setattr(run, "engine", lambda: None)
    monkeypatch.setattr(run, "Window", SimpleNamespace(find=lambda: port))
    monkeypatch.setattr(run, "Camera", lambda *a, **k: nullcontext(port))
    monkeypatch.setattr(run, "Controls", lambda *a, **k: port)
    monkeypatch.setattr(run, "Frame", lambda f: f)
    monkeypatch.setattr(run, "start_game", lambda *a: pytest.fail("running game must not be started again"))
    save_json(tmp_path / "completed.json", {"login": period("login")})
    r.run_mission = Mock(return_value="完成")
    scans = []
    r.scanned = scans.append
    r.bound = Mock()
    assert r.run(["stamina"])
    r.bound.assert_called_once_with(port)
    assert port.clicks == [(642, 480), (638, 533)] and not port.keys
    assert all(s.private and not s.target and not s.markers for s in scans[:6])
    assert not any(s == "login" for s, _ in events)
    assert "NOT-TO-BE-LOGGED" not in r.log_path.read_text("utf8")
    assert load_records(tmp_path) == {"login": period("login"), "stamina": period("stamina")}


def test_auth_flicker_and_background_then_resume(monkeypatch, tmp_path, frame, bridge_frame):
    qr = frame(("请扫码登录", 462, 425), ("点击任意处进入游戏", 637, 555))
    title = frame(("点击任意处进入游戏", 637, 555))
    r = replay(monkeypatch, tmp_path, "login", Config(), [])
    r.camera.read = Mock(
        side_effect=[
            qr,
            qr,
            title,
            qr,
            NotReady("不在前台"),
            NotReady("最小化"),
            NotReady("遮挡"),
            qr,
            qr,
            title,
            title,
            bridge_frame,
            bridge_frame,
        ]
    )
    states = []
    r.event = lambda _, state, msg: states.append(state)
    assert "舰桥" in r.run_mission()
    assert states.count("login") == 1 and r.switches.login_until == 0
    assert r.controls.clicks == [(637, 555)]
    assert not r.controls.keys


def test_login_deadline_and_no_background_input(monkeypatch, tmp_path, frame):
    r = replay(monkeypatch, tmp_path, "login", Config(), [])
    qr = frame(("请扫码登录", 605, 410))
    now = [0]
    monkeypatch.setattr(run, "time", SimpleNamespace(monotonic=lambda: now[0]))

    def advance(t):
        now[0] += 100

    r.delay = advance
    r.camera.read = Mock(side_effect=[qr, qr] + [NotReady("不在前台")] * 6)
    with pytest.raises(Interrupted, match="10 分钟"):
        r.run_mission()
    assert not r.controls.clicks and not r.controls.keys


def test_ordinary_task_still_stops_when_game_loses_focus(monkeypatch, tmp_path):
    r = replay(monkeypatch, tmp_path, "stamina", Config(), [])
    r.camera.read = Mock(side_effect=NotReady("不在前台"))
    with pytest.raises(NotReady, match="不在前台"):
        r.run_mission()
    assert not r.controls.clicks and not r.controls.keys


def test_login_once_after_short_channel_loading(monkeypatch, tmp_path, frame, bridge_frame):
    partial = frame(("切换账号", 840, 637))
    title = frame(("点击任意处进入游戏", 643, 523))
    r = replay(monkeypatch, tmp_path, "login", Config(), [partial] * 2 + [title] * 4 + [bridge_frame] * 2)
    events = []
    r.event = lambda _, s, msg: events.append(s)
    assert "舰桥" in r.run_mission()
    assert events.count("login") == 0 and r.controls.clicks == [(643, 523)]


def test_no_reentry_in_middle_of_a_consuming_task(frame):
    m = Mission("commission", Config())
    m.hits["entry"] = 1
    d = m.decide(frame(("点击任意位置进入游戏", 592, 521)))
    assert d.op == "stop" and d.point is None


def test_stalled_entry_notifies_once_without_clicking_again(monkeypatch, tmp_path, frame, bridge_frame):
    title = frame(("点击任意处进入游戏", 643, 523))
    r = replay(monkeypatch, tmp_path, "login", Config(), [title] * 8 + [bridge_frame] * 2)
    now = [0]
    monkeypatch.setattr(run, "time", SimpleNamespace(monotonic=lambda: now[0]))

    def wait(_):
        now[0] += 2

    r.delay = wait
    states = []
    r.event = lambda _, s, msg: states.append(s)
    assert "舰桥" in r.run_mission()
    assert states.count("login") == 1 and r.controls.clicks == [(643, 523)]


def test_login_challenge_inside_realm_stops_before_any_input(monkeypatch, tmp_path, frame):
    f = frame(("选择刻印", 542, 476), ("请输入验证码", 503, 342), ("点击任意处进入游戏", 633, 521))
    r = replay(monkeypatch, tmp_path, "realm", Config(), [f])
    states = []
    r.event = lambda _, s, msg: states.append(s)
    with pytest.raises(Interrupted, match="登录"):
        r.run_mission()
    assert states == ["login"] and not r.controls.clicks and not r.controls.keys
