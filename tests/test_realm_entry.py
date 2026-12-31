# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Offline Deep Sequence navigation on simulated PC menus. No game or input API is used."""

import json
from dataclasses import asdict
from itertools import chain
from unittest.mock import Mock

import pytest
from test_integration import replay
from test_vision import screen

from bh3.config import REALM_AUTO, REALM_NEW, REALM_RESUME, REALM_TAKEOVER, Config, save_json
from bh3.flow import Mission
from bh3.inspect import identify
from bh3.run import Gate, Interrupted
from bh3.vision import Frame, template


def repeat(*pages):
    return list(chain.from_iterable((page, page) for page in pages))


def route(frame, bridge):
    return [
        bridge,
        frame(("挑战", 698, 106), ("主线", 1014, 275)),
        frame(("挑战", 693, 109), ("往世乐土", 750, 385)),
        frame(("命定的歧路", 1173, 208), ("快速出击", 1187, 622)),
        frame(("浅层序列", 926, 379), ("深层序列", 947, 135)),
    ]


def deep(frame, *more):
    return frame(("深层序列", 157, 53), ("减负战斗", 922, 578), ("开始战斗", 1144, 574), *more)


def party(frame, role="孑遗千星", *more):
    return frame(("出战位", 138, 157), ("支援位", 440, 158), (role, 168, 515), ("开始战斗", 1144, 653), *more)


def old_run(frame, *more):
    return frame(("当前挑战进度", 875, 168), ("继续挑战", 983, 528), ("直接结算", 716, 522), *more)


def test_legacy_local_settings_choose_auto_without_overwriting_files(tmp_path):
    raw = asdict(Config())
    raw.pop("realm_auto_buff")
    raw["realm_mode"] = "关内接管"
    raw["order"].remove("realm_open")
    raw["realm_minutes"] = 47
    raw["realm_signs"] = "能量 回复"
    path = tmp_path / "settings.json"
    save_json(path, raw)
    c = Config.load(tmp_path)
    assert c.realm_mode == REALM_AUTO and c.realm_auto_buff
    assert c.realm_expected == "孑遗千星" and c.realm_vita and c.realm_minutes == 47
    assert c.realm_signs == "能量 回复" and c.enabled == raw["enabled"]
    assert c.order.index("realm_open") + 1 == c.order.index("realm")
    assert json.loads(path.read_text("utf8")) == raw
    for mode in [REALM_TAKEOVER, REALM_NEW, REALM_RESUME, REALM_AUTO]:
        c.realm_mode = mode
        c.save(tmp_path)
        assert Config.load(tmp_path) == c
    for plan in [["mail", "realm_open"], ["realm_open", "realm"]]:
        with pytest.raises(ValueError):
            c.validate_plan(plan)


@pytest.mark.parametrize("end", ["progress", "deep", "party"])
def test_open_stops_at_first_deep_screen(monkeypatch, tmp_path, frame, bridge_frame, end):
    pages = route(frame, bridge_frame)
    final = {
        "progress": old_run(frame),
        "deep": deep(frame, ("0/30", 1130, 83)),
        "party": party(frame, "孑遗千星", ("深层序列", 530, 69)),
    }[end]
    runner = replay(monkeypatch, tmp_path, "realm_open", Config(), repeat(*pages, final))
    assert "已打开" in runner.run_mission()
    assert runner.controls.keys == [("F", True)]
    assert len(runner.controls.clicks) == 4
    assert runner.controls.clicks[1:] == [(698, 106), (750, 385), (947, 135)]
    assert not runner.controls.down
    assert (716, 522) not in runner.controls.clicks


def test_open_only_never_selects_or_starts(frame):
    for f in [
        deep(frame, ("增益负荷0/30", 1130, 93), ("5", 119, 292), ("元素伤害", 280, 287)),
        old_run(frame),
        party(frame, "孑遗千星", ("深层序列", 540, 58)),
        frame(("第6层", 178, 46), icons=[("pause", 39, 27)]),
        frame(("选择刻印", 1121, 670), ("请选择英桀的刻印", 624, 119)),
    ]:
        d = Mission("realm_open", Config()).decide(f)
        assert d.op == "done" and d.point is None
        assert Mission("realm_reward", Config()).decide(f).op in {"stop", "wait"}


def test_existing_progress_resumes_once_and_fights(monkeypatch, tmp_path, frame, bridge_frame):
    pages = route(frame, bridge_frame)
    saved = old_run(frame)
    live = frame(
        ("第12层", 211, 54), ("击败敌人", 207, 360), icons=[("pause", 39, 27), ("dodge_hud", 992, 468)]
    )
    result = frame(("挑战结束", 545, 137), ("最终成绩", 817, 334))
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    r = replay(
        monkeypatch, tmp_path, "realm", Config(), repeat(*pages, saved, saved) + [live] * 8 + [result] * 2
    )
    assert "第 12 层" in r.run_mission()
    assert r.controls.clicks[1:] == [(698, 106), (750, 385), (947, 135), (983, 528)]
    assert ("F", True) in r.controls.keys and ("W", True) in r.controls.keys
    assert not r.controls.down and (716, 522) not in r.controls.clicks


def test_local_ocr_entire_new_run(monkeypatch, tmp_path, frame, bridge_frame):
    views = [
        [(680, 87, "挑战"), (703, 370, "往世乐土")],
        [(1121, 286, "追忆之皿"), (1096, 604, "快速出击")],
        [(820, 94, "深层序列"), (805, 332, "浅层序列")],
        [(505, 72, "关卡效果变化"), (575, 631, "知道了")],
        *[
            [
                (102, 31, "深层序列"),
                (1057, 54, f"增益负荷 {value}/30"),
                (104, 409, "15"),
                (197, 409, "星环伤害提高"),
                (104, 470, "15"),
                (197, 470, "元素穿透提高"),
                (861, 549, "减负战斗"),
                (1067, 549, "开始战斗"),
            ]
            for value in (0, 15, 30)
        ],
        [
            (97, 141, "出战位"),
            (391, 141, "支援位"),
            (109, 525, "其他角色"),
            (534, 555, "孑遗千星"),
            (1064, 646, "开始战斗"),
        ],
        [(550, 18, "选择出战角色"), (117, 108, "孑遗千星"), (306, 108, "其他角色"), (1067, 643, "确定队伍")],
        [(550, 18, "选择出战角色"), (117, 108, "孑遗千星"), (115, 161, "已选中"), (1067, 643, "确定队伍")],
        [(97, 141, "出战位"), (391, 141, "支援位"), (117, 524, "孑遗千星"), (1064, 646, "开始战斗")],
    ]
    stages = [Frame(screen(v)) for v in views]
    import cv2

    tick, _ = template("er_buff_check")
    for i, page in enumerate(stages[4:7]):
        for j, y in enumerate([425, 486]):
            if j < i:
                page.img[y - 15 : y - 15 + tick.shape[0], 1173 : 1173 + tick.shape[1]] = tick
            else:
                cv2.rectangle(page.img, (1166, y - 19), (1207, y + 21), (26, 20, 17), -1)
                cv2.rectangle(page.img, (1166, y - 19), (1207, y + 21), (51, 49, 44), 2)
    assert identify(stages[2]) == "往世乐土 · 序列选择"
    assert identify(stages[3]) == "往世乐土 · 关卡效果"
    assert identify(stages[4]) == "往世乐土 · 深层序列"
    fight = frame(
        ("第1层", 211, 54), ("击败敌人", 207, 360), icons=[("pause", 39, 27), ("dodge_hud", 992, 468)]
    )
    result = frame(("挑战结束", 545, 137), ("最终成绩", 817, 334))
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    r = replay(
        monkeypatch, tmp_path, "realm", Config(), repeat(bridge_frame, *stages) + [fight] * 8 + [result] * 2
    )
    assert "第 1 层" in r.run_mission()
    assert r.controls.keys[0] == ("F", True) and ("W", True) in r.controls.keys
    targets = r.controls.clicks
    assert len(targets) == 11
    assert 811 < targets[2][0] < 960 and 88 < targets[2][1] < 144
    assert targets[4][0] == 1186 and 417 <= targets[4][1] <= 436
    assert targets[5][0] == 1186 and 478 <= targets[5][1] <= 495
    assert 850 < targets[6][0] < 1000
    assert 65 < targets[7][0] < 226 and 306 < targets[7][1] < 450
    assert 107 < targets[8][0] < 210 and targets[8][1] < 163
    assert all(x > 1030 and y > 620 for x, y in targets[-2:])
    assert not r.controls.down


@pytest.mark.parametrize("code", ["realm", "realm_open"])
def test_shallow_not_supported_even_if_other_buttons_match(frame, code):
    m = Mission(code, Config())
    for page in [
        frame(("浅层序列", 938, 136), ("开始战斗", 1144, 568)),
        frame(("浅层序列", 155, 51), ("当前挑战进度", 882, 172), ("继续挑战", 980, 519)),
        frame(("浅层序列", 245, 60), ("孑遗千星", 211, 531), ("支援位", 520, 173), ("开始战斗", 1102, 669)),
        frame(("序列:安全", 95, 555), ("挑战", 700, 94), ("开始战斗", 1119, 569)),
        frame(("浅层序列", 830, 130), ("深层序列", 827, 192), ("出战位", 112, 143), ("开战", 1140, 666)),
    ]:
        assert m.decide(page).op == "stop"
    both = frame(("浅层序列", 885, 317), ("深层序列", 967, 126))
    assert m.decide(both).point == (967, 126)


def test_buff_selection_requires_both_15s_and_state_confirmation(frame):
    m = Mission("realm", Config())
    rows = [
        ("5", 89, 179),
        ("全伤害提高", 308, 178),
        ("10", 90, 259),
        ("雷电元素伤害提高", 330, 260),
        ("0", 89, 337),
        ("替换首领", 294, 337),
    ]
    missing = deep(frame, ("0/30", 1115, 74), *rows)
    assert m.decide(missing).op == "wait"
    rows.extend([("15", 122, 425), ("15", 122, 486)])
    fresh = deep(frame, ("0/30", 1115, 74), *rows)
    d = m.decide(fresh)
    assert d.tag == "er_buff" and d.point == (1186, 425)
    gate = Gate()
    assert not gate.consider(d)
    assert not gate.consider(m.decide(missing))
    m.commit(d)
    assert m.decide(fresh).op == "wait"
    assert m.decide(deep(frame, ("5/30", 1056, 92), *rows)).op == "wait"
    assert m.decide(deep(frame, ("30/30", 1056, 92), *rows)).op == "wait"
    assert Mission("realm", Config(realm_auto_buff=False)).decide(fresh).op == "stop"
    assert Mission("realm", Config()).decide(deep(frame, ("0/30", 1095, 74))).op == "wait"
    assert Mission("realm", Config()).decide(deep(frame, ("增益负荷超出", 615, 354))).op == "stop"


def test_role_target_not_in_support_or_wrong_card(frame):
    m = Mission("realm", Config())
    d = m.decide(deep(frame))
    assert d.tag == "er_lite"
    m.commit(d)
    wrong = party(frame, "其他角色", ("孑遗千星", 504, 517))
    d = m.decide(wrong)
    assert d.tag == "er_slot" and d.point[0] < 267
    m.commit(d)
    assert m.decide(wrong).op == "wait"
    base = [("选择女武神", 550, 43), ("孑遗千星", 154, 136), ("确定队伍", 1142, 654)]
    assert m.decide(frame(*base, ("未解锁", 118, 192))).op == "stop"
    assert m.decide(frame(*base, ("孑遗千星", 319, 134))).op == "wait"
    found = m.decide(frame(*base))
    assert found.tag == "er_role_pick"
    m.commit(found)
    assert m.decide(frame(*base, ("已选中", 680, 174))).op == "wait"
    confirm = m.decide(frame(*base, ("已选中", 115, 171)))
    assert confirm.tag == "er_role_ok"
    m.commit(confirm)
    assert m.decide(wrong).op == "wait"
    assert m.decide(party(frame)).tag == "er_start"


def test_no_start_with_ambiguous_or_costly_confirmation(frame):
    for risk in [
        "是否覆盖",
        "直接结算确认",
        "确认直接结算",
        "放弃挑战",
        "消耗20体力",
        "购买道具",
        "确认重置",
        "是否复活",
        "使用挑战书",
        "确认购买",
    ]:
        for code in ["realm", "realm_open"]:
            m = Mission(code, Config())
            for f in [
                old_run(frame, (risk, 644, 313)),
                deep(frame, (risk, 647, 310)),
                party(frame, "孑遗千星", ("深层序列", 508, 132), (risk, 652, 312)),
            ]:
                assert m.decide(f).op == "stop", (risk, code)
    for label in ["继续挑战", "直接结算", "减负战斗", "开始战斗", "快速出击", "确定队伍", "开战", "往世乐土"]:
        assert Mission("realm", Config()).decide(frame((label, 1100, 565))).op == "wait"


def test_double_checks_and_no_blind_navigation(frame, bridge_frame):
    m = Mission("realm", Config())
    for f in route(frame, bridge_frame):
        d = m.decide(f)
        assert d.op in {"key", "click"}
        gate = Gate()
        assert not gate.consider(d)
        assert not gate.consider(m.decide(frame()))
        assert not gate.consider(m.decide(f))
        assert gate.consider(m.decide(f))
        m.commit(d)
        assert m.decide(f).op == "wait"
    assert m.decide(frame(("深层序列", 144, 38), ("减负战斗", 1135, 528))).op == "wait"


def test_preflight_closes_only_recognized_notice(frame):
    m = Mission("login", Config())
    m.entry_only = m.realm_route = True
    assert (
        m.decide(frame(("十二月签到奖励", 645, 47), ("领取", 752, 657), icons=[("close", 1131, 82)])).tag
        == "er_notice"
    )
    assert m.decide(frame(("十二月签到奖励", 645, 47), ("领取", 752, 657))).op == "stop"
    assert m.decide(frame(("关卡效果变化", 647, 86), ("确认购买", 645, 638))).op == "stop"
    assert m.decide(deep(frame)).op == "done"


def test_open_mode_runtime_input_allowlist(monkeypatch, tmp_path, frame):
    from bh3.flow import click

    r = replay(monkeypatch, tmp_path, "realm_open", Config(), [frame(), frame()])
    mission = Mission("realm_open", r.conf)
    mission.decide = Mock(return_value=click("开始", (1120, 560), tag="er_start"))
    with pytest.raises(Interrupted, match="已阻止"):
        r.drive(mission)
    assert not r.controls.clicks


def test_lobby_store_link_does_not_block_quick_start(frame):
    lobby = frame(("乐土商店", 422, 374), ("追忆之皿", 1170, 308), ("快速出击", 1168, 641))
    assert Mission("realm", Config()).decide(lobby).tag == "er_quick"
    store = frame(("乐土商店", 422, 374), ("已售罄", 1170, 308), ("购买刻印", 1168, 641))
    assert Mission("realm", Config()).decide(store).op == "stop"


def test_only_effect_text_never_counts_as_a_role(frame):
    m = Mission("realm", Config())
    f = deep(frame, ("支援角色的伤害提高", 481, 305), ("能量消耗降低", 413, 235))
    assert m.decide(f).tag == "er_lite"


# Same layout as the 2560 × 1440 PC client, expressed in canonical screen coordinates.
# Generate our own labels and balances. No user screenshot is required.
def challenge_menu(frame, *more, ticket="挑战书:10/10"):
    return frame(
        ("出击", 552, 104),
        ("挑战", 728, 104),
        ("活动", 903, 104),
        ("记忆战场", 103, 638),
        ("往世乐土", 503, 638),
        ("挑战次数:2/5", 760, 636),
        ("万象虚境", 900, 636),
        (ticket, 1161, 636),
        *more,
    )


@pytest.mark.parametrize("code", ["realm", "realm_open", "realm_reward"])
@pytest.mark.parametrize("start_at_bridge", [False, True])
def test_mirage_balance_next_to_realm_does_not_stop_navigation(frame, bridge_frame, code, start_at_bridge):
    mission = Mission(code, Config())
    if start_at_bridge:
        enter = mission.decide(bridge_frame)
        assert enter.tag == "entry"
        mission.commit(enter)
    menu = challenge_menu(frame)
    d = mission.decide(menu)
    assert d.op == "click" and d.tag == "er_open" and d.point == (503, 638)
    mission.commit(d)
    assert mission.decide(menu).op == "wait"


def test_split_counter_needs_close_number_on_same_row(frame):
    mission = Mission("realm", Config())
    for x, y, expected in [(1205, 638, "er_open"), (1205, 589, ""), (1034, 638, "")]:
        page = challenge_menu(frame, ("0/6", x, y), ticket="挑战书")
        decision = mission.decide(page)
        assert decision.tag == expected
        if not expected:
            assert decision.op == "stop"
    tab = frame(("出击", 552, 104), ("挑战", 728, 104), ("挑战书:0/6", 1161, 636))
    assert mission.decide(tab).tag == "er_tab"


@pytest.mark.parametrize("code", ["realm", "realm_open", "realm_reward"])
def test_counter_never_hides_an_overlay_or_authorizes_other_actions(frame, code):
    from bh3.vision import Hit

    mission = Mission(code, Config())
    for text in (
        "是否消耗挑战书",
        "使用挑战书",
        "确认购买",
        "放弃挑战",
        "需要消耗",
        "挑战书不足",
        "确认重置",
        "确定",
        "取消",
        "直接结算",
        "确认",
        "替换进度",
        "扣除",
        "使用道具",
    ):
        page = challenge_menu(frame)
        page.words.append(Hit(text, (536, 283, 174, 35), 0.79))
        d = mission.decide(page)
        assert d.op == "stop" and d.point is None, (text, d)
    for ticket in [
        "使用挑战书1/6",
        "挑战书",
        "挑战书不足",
        "覆盖挑战书1/6",
        "挑战书1/6支付",
        "购买挑战书1/6",
    ]:
        assert mission.decide(challenge_menu(frame, ticket=ticket)).op == "stop"
    ticket = ("挑战书:1/6", 1161, 636)
    for page in [
        frame(("挑战", 728, 104), ("往世乐土", 503, 638), ("活动", 903, 104), ("挑战书:2/6", 632, 293)),
        frame(("往世乐土", 503, 638), ticket),
        deep(frame, ticket),
        old_run(frame, ticket),
        party(frame, "孑遗千星", ("深层序列", 495, 68), ticket),
    ]:
        assert mission.decide(page).op == "stop"


def test_counter_diagnostic_never_copies_ocr_text(frame):
    page = challenge_menu(frame, ("私有信息挑战书", 636, 355))
    decision = Mission("realm", Config()).decide(page)
    assert decision.op == "stop" and "挑战书" in decision.note and "私有信息" not in decision.note
    assert "636, 355" in decision.note and "OCR" in decision.note


def test_ocr_sortie_counter_and_modal_at_double_resolution(monkeypatch, tmp_path, frame, bridge_frame):
    import cv2

    labels = [
        (525, 84, "出击"),
        (698, 84, "挑战"),
        (874, 84, "活动"),
        (52, 613, "记忆战场"),
        (451, 613, "往世乐土"),
        (850, 613, "万象虚境"),
        (1090, 613, "挑战书:10/10"),
    ]
    menu = Frame(cv2.resize(screen(labels), (2560, 1440)))
    assert menu.text("挑战书") and identify(menu) == "出击菜单"
    route_frames = route(frame, bridge_frame)
    pages = [bridge_frame, menu, *route_frames[3:], deep(frame)]
    runner = replay(monkeypatch, tmp_path, "realm_open", Config(), repeat(*pages))
    assert "已打开" in runner.run_mission()
    assert len(runner.controls.clicks) == 3
    x, y = runner.controls.clicks[1]
    assert 445 < x < 560 and 609 < y < 661
    assert runner.controls.keys == [("F", True)] and not runner.controls.down
    modal = Frame(
        cv2.resize(screen([*labels, (507, 291, "是否使用挑战书"), (609, 501, "确定")]), (2560, 1440))
    )
    assert modal.text("是否使用挑战书")
    # Even after one good frame the next frame may show a modal. Do not send any input.
    runner = replay(monkeypatch, tmp_path, "realm", Config(), [menu, modal])
    with pytest.raises(Interrupted):
        runner.run_mission()
    assert not runner.controls.clicks and not runner.controls.keys
