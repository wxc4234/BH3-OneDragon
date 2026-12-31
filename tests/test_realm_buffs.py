# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""PC Deep Sequence layout reconstructed with synthetic checkboxes and local templates."""

import json

import cv2
import pytest
from test_integration import replay
from test_realm_entry import challenge_menu, party, repeat
from test_vision import screen

from bh3.config import REALM_NEW, REALM_RESUME, Config
from bh3.flow import Mission
from bh3.inspect import identify
from bh3.realm_buffs import buff_rows
from bh3.run import Gate
from bh3.vision import Frame, template

ROWS = [(5, 182), (5, 243), (10, 304), (10, 365), (15, 425), (15, 486)]


def board(frame, selected=(), *, extra=(), rows=ROWS, disabled=False, unknown=(), text=True, icons=True):
    labels = [("剩余时间", 648, 92), ("本期积分", 534, 554)]
    art = [("er_prizes", 498, 76), ("er_deep", 184, 548)]
    if text:
        labels.extend([("减负战斗", 931, 567), ("开始战斗", 1138, 567)])
    if icons:
        art.extend([("er_lite", 867, 545), ("er_normal", 1067, 546)])
    for i, (cost, y) in enumerate(rows):
        labels.extend([(str(cost), 123, y), ("元素伤害提高", 313, y)])
        if i in selected:
            art.append(("er_buff_check", 1173, y - 15))
    f = frame(*labels, *extra, icons=art)
    for i, (_, y) in enumerate(rows):
        if i in unknown or i in selected:
            continue
        cv2.rectangle(f.img, (1166, y - 19), (1207, y + 21), (51, 49, 44), 2)
        cv2.rectangle(f.img, (1169, y - 16), (1204, y + 18), (26, 20, 17), -1)
    if disabled:
        f.img[532:602, 824:1035] = (120, 119, 120)
    return f


def test_current_pc_layout_no_numeric_load(frame):
    f = board(frame)
    assert identify(f) == "往世乐土 · 深层序列"
    assert [(r.cost, r.y, r.selected) for r in buff_rows(f)] == [(cost, y, False) for cost, y in ROWS]
    assert Mission("realm_reward", Config()).decide(f).op == "wait"
    assert Mission("realm_open", Config()).decide(f).op == "done"
    assert Mission("realm", Config(realm_mode=REALM_RESUME)).decide(f).op == "stop"
    assert Mission("realm", Config(realm_auto_buff=False)).decide(f).op == "stop"
    m = Mission("realm", Config())
    for checked, tag, point in [
        ((), "er_buff", (1186, 425)),
        ((4,), "er_buff", (1186, 486)),
        ((4, 5), "er_lite", (931, 567)),
    ]:
        page = board(frame, checked)
        d = m.decide(page)
        assert (d.tag, d.point) == (tag, point)
        m.commit(d)
        assert m.decide(page).op == "wait"
    assert m.decide(party(frame)).tag == "er_start"


def test_lite_full_replay_and_record(monkeypatch, tmp_path, frame, bridge_frame):
    pages = repeat(
        bridge_frame,
        challenge_menu(frame),
        frame(("深层序列", 941, 135), ("浅层序列", 944, 345)),
        board(frame),
        board(frame, [4]),
        board(frame, [4, 5]),
        party(frame),
    )
    live = frame(
        ("第1层", 211, 54), ("击败敌人", 207, 360), icons=[("pause", 39, 27), ("dodge_hud", 992, 468)]
    )
    result = frame(("挑战结束", 545, 137), ("最终成绩", 817, 334))
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    r = replay(monkeypatch, tmp_path, "realm", Config(), pages + [live] * 8 + [result] * 2)
    assert "第 1 层" in r.run_mission()
    assert r.controls.clicks[1:] == [
        (503, 638),
        (941, 135),
        (1186, 425),
        (1186, 486),
        (931, 567),
        (1144, 653),
    ]
    assert not r.controls.down and ("W", True) in r.controls.keys
    record = json.loads((tmp_path / "realm_buffs.json").read_text("utf8"))
    assert record == {"负荷": [15, 15], "合计": 30, "入口": "减负战斗"}


@pytest.mark.parametrize("mode", ["自动挑战", REALM_NEW])
def test_partial_selection_preserves_existing_15_and_replaces_conflicts(frame, mode):
    m = Mission("realm", Config(realm_mode=mode))
    for selected, y in [([1, 2, 5], 243), ([2, 5], 304), ([5], 425)]:
        d = m.decide(board(frame, selected))
        assert d.tag == "er_buff" and d.point == (1186, y)
        m.commit(d)
    assert m.decide(board(frame, [4, 5])).tag == "er_lite"


def test_no_input_on_uncertain_check_or_risk(frame):
    for page in [
        board(frame, unknown=[5]),
        board(frame, [4], extra=[("增益负荷0/30", 1000, 86)]),
        board(frame, [4, 5], extra=[("是否重置", 639, 271)]),
        board(frame, extra=[("未解锁", 951, 425)]),
        board(frame, extra=[("消耗20体力", 813, 247)]),
        board(frame, [4, 5], extra=[("确定", 692, 453)]),
        board(frame, [4, 5], extra=[("是否购买", 655, 340)]),
        board(frame, [4, 5], extra=[("浅层序列", 161, 58)]),
        board(frame, [2, 4, 5]),
    ]:
        d = Mission("realm", Config()).decide(page)
        assert d.op in {"wait", "stop"}, d


def test_one_confirmed_retry_and_no_toggle_of_changed_row(frame, monkeypatch):
    clock = [10.0]
    monkeypatch.setattr("bh3.realm_buffs.time.monotonic", lambda: clock[0])
    m = Mission("realm", Config())
    d = m.decide(board(frame))
    m.commit(d)
    assert m.decide(board(frame)).op == "wait"
    clock[0] += 3
    assert m.decide(board(frame, [5])).op == "wait"
    assert m.decide(board(frame, unknown=[4])).op == "wait"
    d = m.decide(board(frame))
    assert d.tag == "er_buff_retry" and d.point == (120, 425)
    m.commit(d)
    clock[0] += 3
    assert m.decide(board(frame)).op == "stop"
    assert m.decide(board(frame, [4])).point == (1186, 486)


def test_scroll_only_once_to_find_two_15s(frame):
    m = Mission("realm", Config())
    start = board(frame, rows=ROWS[:4])
    move = m.decide(start)
    assert move.tag == "er_buff_scroll" and move.end[1] < move.point[1]
    m.commit(move)
    assert m.decide(start).op == "wait"
    assert m.decide(board(frame)).point == (1186, 425)


def test_lite_template_and_ocr_fallbacks(frame):
    m = Mission("realm", Config())
    checked = [4, 5]
    assert m.decide(board(frame, checked, text=False)).tag == "er_lite"
    assert m.decide(board(frame, checked, icons=False)).tag == "er_lite"
    assert m.decide(board(frame, checked, disabled=True)).tag == "er_normal"
    assert m.decide(board(frame, checked, extra=[("减负战斗未解锁", 784, 460)])).tag == "er_normal"
    assert (
        m.decide(board(frame, checked, icons=False, text=False, extra=[("开始战斗", 1138, 567)])).tag
        == "er_normal"
    )
    assert (
        m.decide(
            board(
                frame, checked, icons=False, text=False, extra=[("开始战斗", 1138, 567), ("减负", 930, 568)]
            )
        ).op
        == "wait"
    )
    gate = Gate()
    assert not gate.consider(m.decide(board(frame, checked, disabled=True)))
    assert not gate.consider(m.decide(board(frame, checked)))
    assert gate.consider(m.decide(board(frame, checked)))


def test_recover_second_15_from_template(frame):
    f = board(frame, [4])
    f.words[:] = [t for t in f.words if t.label != "15"]
    icon, _ = template("er_buff_15")
    for y in (425, 486):
        f.img[y - 14 : y - 14 + icon.shape[0], 101 : 101 + icon.shape[1]] = icon
    assert Mission("realm", Config()).decide(f).point == (1186, 486)


def test_verify_explicit_save_only_once(frame):
    m = Mission("realm", Config())
    f = board(frame, [4, 5], extra=[("保存增益", 1086, 664)])
    save = m.decide(f)
    assert (save.tag, save.point) == ("er_buff_save", (1086, 664))
    m.commit(save)
    assert m.decide(f).tag == "er_lite"
    assert m.decide(board(frame, [4])).op == "stop"


def test_ocr_and_icons_at_pc_resolution():
    entries = [(513, 75, "剩余时间"), (864, 548, "减负战斗"), (1070, 548, "开始战斗")]
    for cost, y in ROWS:
        entries.extend([(107, y - 17, str(cost)), (179, y - 17, "出战女武神造成的元素伤害提高")])
    for selected, expected in [((), (1186, 425)), ((4,), (1186, 486)), ((4, 5), None)]:
        img = screen(entries)
        for name, x, y in [("er_deep", 184, 548), ("er_prizes", 498, 76)] + [
            ("er_buff_check", 1173, ROWS[i][1] - 15) for i in selected
        ]:
            ico, _ = template(name)
            img[y : y + ico.shape[0], x : x + ico.shape[1]] = ico
        for i, (_, y) in enumerate(ROWS):
            if i not in selected:
                cv2.rectangle(img, (1166, y - 19), (1207, y + 21), (26, 20, 17), -1)
                cv2.rectangle(img, (1166, y - 19), (1207, y + 21), (51, 49, 44), 2)
        f = Frame(cv2.resize(img, (2560, 1440), interpolation=cv2.INTER_NEAREST))
        d = Mission("realm", Config()).decide(f)
        if expected:
            assert d.tag == "er_buff" and abs(d.point[1] - expected[1]) <= 3
        else:
            assert d.tag == "er_lite" and 865 <= d.point[0] <= 990


def test_read_only_buff_diagnostic_and_saved_state_never_override_current(frame, tmp_path, monkeypatch):
    from bh3.inspect import diagnose
    from bh3.run import Interrupted

    form = board(frame, [4])
    details = diagnose(form).details
    assert "15 负荷增益已选 1/2 · 可见负荷 15/30" in details
    assert "减负战斗可用" in details
    record = tmp_path / "realm_buffs.json"
    record.write_text('{"负荷":[15,15],"合计":30,"入口":"普通战斗"}', encoding="utf8")
    original = record.read_bytes()
    r = replay(
        monkeypatch, tmp_path, "realm", Config(), [form, form, board(frame, extra=[("是否放弃", 627, 302)])]
    )
    with pytest.raises(Interrupted):
        r.run_mission()
    assert r.controls.clicks == [(1186, 486)] and original == record.read_bytes()


def test_selected_tick_must_be_verified_after_limit_and_save(frame):
    m = Mission("realm", Config())
    assert m.decide(board(frame, [4, 5], extra=[("增益负荷已达上限", 625, 345)])).op == "wait"
    assert m.decide(board(frame, [4, 5], extra=[("增益负荷30/30", 1100, 68)])).tag == "er_lite"
    assert m.decide(board(frame, [4], extra=[("增益负荷30/30", 1100, 68)])).op == "wait"
