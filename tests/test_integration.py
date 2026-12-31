# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Scripted frame streams exercise real controllers without touching a game or the desktop."""

from __future__ import annotations

from dataclasses import replace

import pytest

from bh3.config import TASKS, TEAM_RECTS, Config
from bh3.flow import Mission
from bh3.run import Gate, Paused, Runner, Stopped, Switches
from bh3.vision import Hit
from tools.build import NAME, private_entry


class Replay:
    def __init__(self, frames):
        self.frames = iter(frames)
        self.keys = []
        self.clicks = []
        self.down = set()
        self.bounds = (0, 0, 1280, 720)

    def check(self, *a, **kw):
        return None

    def read(self):
        return next(self.frames)

    def wait(self, ms):
        return None

    def key(self, k, down):
        self.keys.append((k, down))
        if down:
            self.down.add(k)
        else:
            self.down.discard(k)

    def release(self):
        self.down.clear()

    def click(self, p, *a):
        assert not self.down
        self.clicks.append(p)


def replay(monkeypatch, tmp_path, code, config, sequence):
    r = Runner(config, Switches(), lambda *a: None, directory=tmp_path)
    r.code = code
    r.log_path.parent.mkdir(parents=True, exist_ok=True)
    r.delay = lambda duration: None
    r.window = r.camera = r.controls = Replay(sequence)
    monkeypatch.setattr("bh3.run.Frame", lambda f: f)
    return r


def test_realm_replay(monkeypatch, tmp_path, frame):
    c = Config()
    c.vita_preset()
    base = [
        ("第16层", 209, 57),
        ("「真我」的刻印", 620, 110),
        ("请选择英桀的刻印", 610, 148),
        ("选择刻印", 1144, 669),
        ("常规增伤祝福", 735, 212),
        ("星环爆发祝福", 710, 366),
        ("雷电元素伤害祝福", 728, 518),
    ]
    selection = frame(*base)
    lit = frame(*base, yellow=[(1010, 647, 225, 48)])
    for y in (338, 478):
        lit.img[y : y + 2, 510:1240] = (131, 204, 250)
    gates = frame(
        ("16/17", 204, 57),
        ("请选择下一层传送锚点", 630, 111),
        ("黄金", 355, 207),
        ("浮生", 634, 202),
        ("真我", 928, 193),
    )
    fight = frame(
        ("17/17", 204, 57), ("击败敌人", 155, 326), icons=[("pause", 39, 27), ("dodge_hud", 992, 468)]
    )
    result = frame(("挑战结束", 545, 137), ("最终成绩", 817, 334))
    r = replay(
        monkeypatch,
        tmp_path,
        "realm",
        c,
        [selection] * 8 + [lit] * 2 + [gates] * 2 + [fight] * 8 + [result] * 2,
    )
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    outcome = r.run_mission()
    assert "第 17 层" in outcome and "1 个刻印" in outcome
    assert r.controls.clicks == [(945, 568), (576, 396), (1144, 669), (928, 193)]
    assert r.controls.keys[0] == ("W", True)
    assert not r.controls.down


def test_no_spend_formation_replay(monkeypatch, tmp_path, frame):
    c = Config()
    c.selection["prepare"] = 2
    c.teams[2].expected = "元素队"
    x, y, *_ = TEAM_RECTS[2]
    start = frame(("预设队伍", 504, 117), ("开战", 1119, 667))
    picker = frame(("预设队伍", 1175, 33), ("元素队", 816, 113))
    ready = frame(
        ("预设队伍", 1175, 33),
        ("元素队", 816, 113),
        ("使用", 1144, 669),
        icons=[("preset_alt", x + 14, y + 10)],
    )
    r = replay(monkeypatch, tmp_path, "prepare", c, [start] * 2 + [picker] * 2 + [ready] * 2 + [start] * 2)
    assert "停在开战前" in r.run_mission()
    assert len(r.controls.clicks) == 3 and (1119, 667) not in r.controls.clicks
    for s in ("保存队伍", "出战", "覆盖编队", ""):
        risky = frame(
            ("预设队伍", 1175, 33),
            ("元素队", 816, 113),
            (s, 1144, 669),
            icons=[("preset_alt", x + 14, y + 10)],
            yellow=[(1010, 630, 234, 64)],
        )
        assert Mission("prepare", c).decide(risky).op != "click"


def test_training_route_replay(monkeypatch, tmp_path, frame, bridge_frame):
    c = Config()
    m = Mission("practice", c)
    menu = frame(("活动", 740, 95), ("主线", 932, 228))
    activity = frame(("挑战", 645, 94), ("战术课堂", 522, 483))
    roster = frame(("角色教学", 628, 101), ("全部", 758, 163), ("孑遗千星", 341, 244))
    lessons = frame(
        ("角色教学", 567, 143),
        ("孑遗千星", 617, 193),
        ("基础战斗教学1", 650, 317),
        ("基础战斗教学2", 984, 317),
        ("点击播放视频", 1025, 428),
    )
    lessons.img[295:320, 736:754] = (165, 239, 65)
    details = frame(
        ("基础战斗教学1", 182, 124),
        ("教学关卡", 236, 437),
        ("可能掉落", 630, 182),
        ("战斗准备", 1102, 674),
        yellow=[(966, 646, 273, 52)],
    )
    prep = frame(
        ("开战", 1116, 668), ("试用", 103, 435), ("消耗体力-0", 754, 670), yellow=[(966, 646, 273, 52)]
    )
    prep.local_text = lambda *a, **kw: True
    for f, tag in zip(
        [bridge_frame, menu, activity, roster, lessons, details, prep],
        ["entry", "activity_tab", "lesson_hub", "lesson_role", "lesson_1", "lesson_prepare", "launched"],
        strict=True,
    ):
        d = m.decide(f)
        assert d.tag == tag
        m.commit(d)
    assert m.decide(prep).op == "wait"
    assert m.decide(frame()).op == "battle"
    hud = frame(
        ("跳跃", 442, 216), ("孑遗千星", 174, 333), icons=[("pause", 35, 26), ("dodge_hud", 988, 456)]
    )
    hud.img[157:198, 428:471] = (255, 183, 55)
    end = frame(("与蓝圈交互即可结束关卡", 616, 495), ("结束关卡", 901, 348), icons=[("pause", 35, 26)])
    result = frame(("最高连击数", 821, 424))
    r = replay(monkeypatch, tmp_path, "practice", c, [hud] * 4 + [end] * 6 + [result] * 3)
    ticks = iter(i * 0.56 for i in range(200))

    class FakeTime:
        @staticmethod
        def monotonic():
            return next(ticks)

    monkeypatch.setattr("bh3.run.time", FakeTime)
    assert "已结算" in r.battle(m)
    assert ("SPACE", True) in r.controls.keys and ("R", True) in r.controls.keys and not r.controls.down


def test_control_flags():
    state = Switches()
    state.toggle()
    with pytest.raises(Paused):
        state.check()
    state.toggle()
    state.check()
    state.stop.set()
    with pytest.raises(Stopped):
        state.check()


def test_gui_private_data_guard():
    assert not private_entry(NAME + "/_internal/cv2/data/__init__.py")
    assert not private_entry(NAME + "/README.md")
    for f in [
        "data/file.txt",
        "_internal/settings.json",
        "a/completed.json",
        "a/realm_shop_visit.json",
        "logs/r.log",
        "elysian.onnx",
        "../x",
    ]:
        assert private_entry(NAME + "/" + f)


def test_no_unknown_task_and_empty_click(frame):
    c = Config()
    for plan in [
        ["realm", "login"],
        ["materials", "realm"],
        ["mail", "sortie"],
        ["practice", "mail"],
        ["prepare", "assist"],
        ["mail", "mail"],
        ["etc"],
    ]:
        with pytest.raises(ValueError):
            c.validate_plan(plan)
    for code in TASKS:
        f = frame(("二维码", 661, 338), ("点击屏幕进入", 642, 577))
        assert Mission(code, c).decide(f).op == "login"


def test_no_spurious_max_after_changed_input(frame):
    from test_armada import quick_dialog

    c = Config(first_commission=True, refill=True, refill_max=True)
    m = Mission("commission", c)
    m.hits["refill_8"] = 1
    first = quick_dialog(frame)
    m.commit(m.decide(first))
    changed = quick_dialog(frame, "99", "693000")
    changed.words[:] = [replace(w, label=w.label.replace("崩坏碎片", "另一道具")) for w in changed.words]
    assert m.decide(changed).op == "stop"
    changed = quick_dialog(frame, "99", "693000")
    changed.words.append(Hit("水晶", (479, 351, 110, 31)))
    assert m.decide(changed).op == "stop"
    g = Gate()
    assert not g.consider(m.decide(quick_dialog(frame, "99", "693000")))
    assert not g.consider(m.decide(changed))
    assert not g.consider(m.decide(quick_dialog(frame, "99", "693000")))
