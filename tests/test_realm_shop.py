# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Keep entry distinct from the in-run silver shop and verify the purchase loop."""

import pytest

from bh3.config import Config
from bh3.flow import Mission


@pytest.mark.parametrize("code", ["realm", "realm_open", "realm_reward"])
def test_real_shop_stays_blocked_even_with_navigation_buttons(code, frame):
    route = [("往世乐土", 603, 111), ("挑战", 724, 92), ("快速出击", 1167, 642), ("周奖励", 1165, 78)]
    for hint in [
        "购买刻印",
        "商店购买",
        "升级刻印",
        "已售罄",
        "刻印升级",
        "商店等级",
        "确认购买",
        "快捷购买",
        "确认支付",
    ]:
        d = Mission(code, Config()).decide(frame(*route, (hint, 562, 373)))
        assert d.op == "stop" and not d.point, (hint, d)
    d = Mission(code, Config()).decide(frame(*route, icons=[("er_shop", 1040, 641)]))
    assert d.op == "stop" and not d.point


def lite(frame, *more, rules="减负战斗将传送至商店层", lit=True):
    return frame(
        ("减负战斗说明", 726, 108),
        ("出战位", 127, 165),
        ("支援位", 308, 165),
        ("支援位", 488, 165),
        ("追忆之证", 99, 579),
        ("装甲强化", 1140, 356),
        (rules, 860, 287),
        ("开始战斗", 1128, 672),
        *more,
        icons=[("er_party", 24, 87)],
        yellow=[(1029, 642, 210, 56)] if lit else [],
    )


def picker(frame, *more, name="1孑遗千星", lit=True):
    f = frame(
        ("Esc", 70, 74),
        ("快速编队", 466, 38),
        ("队伍增益", 1175, 37),
        ("上线时间排序", 201, 664),
        ("80级", 98, 202),
        ("80级", 221, 202),
        (name, 903, 596),
        ("角色详情", 951, 664),
        ("确定队伍", 1164, 664),
        *more,
        yellow=[(1071, 645, 182, 42)] if lit else [],
    )
    for x, y in [(113, 35), (122, 28), (122, 43)]:
        f.img[y : y + 7, x : x + 8] = 255
    return f


def test_pc_lite_shop_mention_is_instruction(frame):
    from bh3.inspect import identify
    from bh3.realm_entry import hub

    f = lite(frame)
    assert identify(f) == "往世乐土 · 出战准备" and not hub(f)
    for mode in ["restart", "from_buffs"]:
        m = Mission("realm", Config())
        if mode == "from_buffs":
            m.realm.hits["er_lite"] = 1
        d = m.decide(f)
        assert d.point == (127, 401) and d.tag == "er_slot"
        m.commit(d)
        assert m.decide(f).op == "wait"
    assert Mission("realm_open", Config()).decide(f).op == "done"
    assert Mission("realm_reward", Config()).decide(f).op == "wait"


@pytest.mark.parametrize("code", ["realm", "realm_open", "realm_reward"])
def test_warning_exception_does_not_hide_other_trades(frame, code):
    for word in (
        "商店",
        "猫猫商店",
        "乐土商店",
        "刻印升级",
        "商品详情",
        "已售罄",
        "购买",
        "升级刻印",
        "确认支付",
        "刷新商店",
    ):
        d = Mission(code, Config()).decide(lite(frame, (word, 895, 318)))
        assert d.op == "stop" and not d.point, (word, d)
    for rules in ("传送商店", "减负商店", "减负传送至商店购买", "减负传送至商店支付", "减负传送至商店兑换"):
        d = Mission(code, Config()).decide(lite(frame, rules=rules))
        assert d.op == "stop" and not d.point, (rules, d)
    no_context = frame(("减负传送至商店层", 860, 287), ("开始战斗", 1128, 672), ("出战位", 127, 165))
    assert Mission(code, Config()).decide(no_context).op == "stop"


@pytest.mark.parametrize("name", ["1孑遗千星", "1子遗千星", "1了遗千星", "孑遗千星"])
def test_pc_picker_verifies_number_then_returns(frame, name):
    from bh3.run import Gate

    m = Mission("realm", Config())
    entry = lite(frame)
    m.commit(m.decide(entry))
    cap = picker(frame, ("1", 874, 596), name=name)
    d = m.decide(cap)
    assert d.tag == "er_role_ok" and d.proof == "lite:1:孑遗千星" and d.point == (1164, 664)
    gate = Gate()
    assert not gate.consider(d)
    assert not gate.consider(m.decide(picker(frame, name="2孑遗千星")))
    assert not gate.consider(d)
    assert gate.consider(m.decide(cap))
    assert m.decide(entry).op == "wait"
    m.commit(d)
    assert m.decide(cap).op == "wait"
    assert m.decide(lite(frame, lit=False)).op == "wait"
    go = m.decide(entry)
    assert go.tag == "er_start" and go.proof == d.proof and go.point == (1128, 672)
    assert m.decide(lite(frame, ("确认购买", 700, 334))).op == "stop"
    m.commit(go)
    assert m.decide(entry).op == "wait"


def test_picker_recovery_does_not_confirm_a_generic_team(frame):
    m = Mission("realm", Config())
    p = picker(frame)
    d = m.decide(p)
    assert d.tag == "er_picker_back" and d.point == (122, 39)
    m.commit(d)
    for page in (p, frame(("确定队伍", 1164, 664)), frame(("开始战斗", 1134, 668), ("孑遗千星", 162, 535))):
        assert m.decide(page).op == "wait"
    assert m.decide(lite(frame)).tag == "er_slot"
    for code in ("realm_open", "realm_reward"):
        assert Mission(code, Config()).decide(p).op == "wait"


def test_unverified_name_or_different_role_does_not_confirm(frame):
    for name in ("2孑遗千星", "3孑遗千星", "孑遗千星", "11孑遗千星", "1其他角色", ""):
        m = Mission("realm", Config())
        m.commit(m.decide(lite(frame)))
        d = m.decide(picker(frame, ("孑遗千星", 125, 215), name=name))
        assert d.op == "wait" and not d.point, (name, d)
    for text in (
        "试用卡",
        "未解锁",
        "保存队伍",
        "预设队伍",
        "角色解锁",
        "支援角色选择",
        "是否确认",
        "使用道具",
        "消耗体力",
        "取消",
        "确认",
        "确定",
        "购买刻印",
    ):
        assert m.decide(picker(frame, (text, 641, 331))).op == "stop", text
    assert m.decide(picker(frame, lit=False)).op == "wait"


def test_role_proof_expires_or_does_not_transfer(frame):
    m = Mission("realm", Config())
    entry = lite(frame)
    m.commit(m.decide(entry))
    m.commit(m.decide(picker(frame)))
    m.realm.entry.confirmed_at -= 15
    assert m.decide(entry).op == "stop"
    assert Mission("realm", Config()).decide(entry).tag == "er_slot"
    m.conf.realm_expected = "其他角色"
    assert m.decide(entry).op == "stop"


def test_party_check_never_starts(monkeypatch, tmp_path, frame):
    from test_integration import replay
    from test_realm_entry import repeat

    from bh3.config import REALM_CHECK

    seq = repeat(picker(frame), lite(frame), picker(frame), lite(frame))
    r = replay(monkeypatch, tmp_path, "realm", Config(realm_mode=REALM_CHECK), seq)
    assert "停在开战前" in r.run_mission()
    assert r.controls.clicks == [(122, 39), (127, 401), (1164, 664)] and not r.controls.keys


@pytest.mark.parametrize("current", [True, False])
def test_auto_starts_once_from_actual_picker(monkeypatch, tmp_path, frame, current):
    from test_integration import replay
    from test_realm_entry import repeat

    result = frame(("挑战结束", 545, 137), ("最终成绩", 817, 334))
    seq = repeat(picker(frame), lite(frame), picker(frame), lite(frame), lite(frame), result)
    r = replay(monkeypatch, tmp_path, "realm", Config(), seq)
    r.realm_here = current
    assert "已识别乐土结算" in r.run_mission()
    assert r.controls.clicks == [(122, 39), (127, 401), (1164, 664), (1128, 672)] and not r.controls.keys


def test_slot_change_voids_start(monkeypatch, tmp_path, frame):
    from test_integration import replay
    from test_realm_entry import repeat

    from bh3.windows import Interrupted

    changed = lite(frame)
    changed.img[245:389, 71:185] = 237
    r = replay(monkeypatch, tmp_path, "realm", Config(), repeat(lite(frame), picker(frame), changed))
    with pytest.raises(Interrupted, match="头像发生变化"):
        r.run_mission()
    assert r.controls.clicks == [(127, 401), (1164, 664)]


@pytest.mark.parametrize(
    "bad",
    ["er_start", "er_lite", "er_enter", "er_continue", "er_role_pick", "session", "er_role_ok", "er_buff"],
)
def test_runtime_check_disallows_spurious_input(monkeypatch, tmp_path, frame, bad):
    from test_integration import replay

    from bh3.config import REALM_CHECK
    from bh3.flow import click
    from bh3.windows import Interrupted

    r = replay(monkeypatch, tmp_path, "realm", Config(realm_mode=REALM_CHECK), [lite(frame)] * 2)
    mission = Mission("realm", r.conf)
    mission.decide = lambda f: click("测试", (1128, 672), tag=bad)
    with pytest.raises(Interrupted, match="已阻止"):
        r.drive(mission)
    assert not r.controls.clicks and not r.controls.keys


@pytest.mark.parametrize("code", ["realm", "realm_open", "realm_reward"])
def test_transient_rule_while_party_widgets_animate(frame, code):
    text = "◆减负层中不会出现菲莉丝的商店传送锚点"
    m = Mission(code, Config())
    for buttons in ([], [("装甲强化等级", 1088, 346), ("快速出击", 1150, 647)], [("开始战斗", 1128, 672)]):
        p = frame((text, 860, 287), *buttons)
        assert m.decide(p).op == "wait"
        assert m.decide(frame(*buttons, (text, 860, 287), ("乐土商店", 451, 166))).op == "stop"
        assert m.decide(frame(*buttons, (text, 860, 287), ("确认支付", 566, 396))).op == "stop"
    assert m.decide(frame((text, 490, 301))).op == "stop"
    if code == "realm":
        page = lite(frame, rules=text)
        assert m.decide(page).tag == "er_slot"


def shop(frame, *more, money=500, price=250, title="流风的守望", selected=0, lit=True, sold=False):
    rows = [
        ("返回", 100, 31),
        ("购买刻印", 113, 108),
        ("升级刻印", 113, 201),
        ("购买刻印", 1158, 671),
        ("普通", 1206, 118),
        ("飞鸟的宣叙", 500, 121),
        ("能量越多受到的全伤害越低", 670, 164),
        ("200", 1204, 185),
        ("增幅", 1206, 260),
        (title, 507, 263),
        ("使用武器后元素穿透提高", 620, 301),
        ("售罄" if sold else str(price), 1197, 326),
    ]
    if money is not None:
        rows.append((str(money), 1215, 31))
    f = frame(*rows, *more, yellow=[(1016, 642, 236, 55)] if lit else [])
    for n in (1, 2):
        if selected in (n, 3):
            for y in (92, 223) if n == 1 else (235, 370):
                f.img[y : y + 2, 365:1243] = (132, 206, 248)
    return f


def gate(frame, *extra, floor=9):
    base = [(f"抵达层数-{floor}/17", 188, 37)] if floor else []
    f = frame(*base, ("得分8000", 104, 116), *extra, icons=[("pause", 31, 27)])
    f.img[663:677, 366:818] = (243, 194, 62)
    return f


def browse_shop(m, page):
    from test_realm import apply

    assert apply(m, page, "er_shop_top").end[1] > 400
    assert apply(m, page, "er_shop_scroll").end[1] < 400
    assert apply(m, page, "er_shop_rank").op == "mark"


def test_buy_silver_once_verify_balance_and_exit(frame):
    from test_realm import apply

    from bh3.inspect import diagnose, identify

    m = Mission("realm", Config())
    f = shop(frame)
    assert identify(f) == "往世乐土 · 关内商店"
    assert "关内银币 500" in diagnose(f).details
    browse_shop(m, f)
    select = apply(m, f, "er_shop_select")
    assert select.point == (792, 266)
    for still in (
        f,
        shop(frame, selected=1),
        shop(frame, selected=3),
        shop(frame, selected=2, lit=False),
        shop(frame, selected=2, price=225),
        shop(frame, selected=2, money=501),
        shop(frame, selected=2, title="不同刻印"),
        shop(frame, selected=2, money=None),
    ):
        assert m.decide(still).op == "wait"
    lit = shop(frame, selected=2)
    buy = apply(m, lit, "er_shop_buy")
    assert buy.point == (1158, 671) and buy.proof == select.proof
    assert m.decide(lit).op == m.decide(frame()).op == "wait"
    assert m.decide(shop(frame, money=301)).op == "stop"
    assert m.decide(shop(frame, money=None)).op == "wait"
    apply(m, shop(frame, money=250), "er_shop_paid")
    assert m.realm.purchases == 1 and m.realm.silver == 250
    assert m.realm.signets == 1 and m.realm.shop.spent == 250
    # The remaining item is damage reduction, not the requested damage bonus.
    assert apply(m, shop(frame, money=250), "er_shop_upgrades").point == (113, 201)
    poor = shop(frame, money=250)
    assert m.decide(poor).op == "wait" and m.realm.shop.upgrading


@pytest.mark.parametrize(
    "other",
    [
        "确认购买",
        "是否购买",
        "充值",
        "水晶",
        "金币",
        "确认支付",
        "快捷购买",
        "支付",
        "兑换",
        "确认",
        "是否离开",
        "体力药",
        "出战位",
        "乐土商店",
        "周奖励",
        "挑战失败",
        "继续战斗",
        "放弃战斗",
        "购买数量",
        "直接结算",
    ],
)
def test_other_transactions_never_inherit_shop_selection(frame, other):
    m = Mission("realm", Config())
    m.commit(m.decide(shop(frame)))
    d = m.decide(shop(frame, (other, 750, 347), selected=2))
    assert d.op == "stop" and not d.point


def test_buy_requires_silver_view_and_allowed_mode(frame):
    from bh3.config import REALM_CHECK

    for m in (
        Mission("realm_open", Config()),
        Mission("realm_reward", Config()),
        Mission("realm", Config(realm_shop=False)),
        Mission("realm", Config(realm_mode=REALM_CHECK)),
    ):
        assert m.decide(shop(frame)).op == "stop"
    m = Mission("realm", Config())
    assert m.decide(shop(frame, money=0)).tag == "er_shop_back"
    assert m.decide(shop(frame, money="0水晶")).op == "stop"
    for bad in (None, "1/3", "O500", "999999"):
        assert m.decide(shop(frame, money=bad)).op == "wait"
    assert m.decide(shop(frame, ("700", 1177, 41))).op == "wait"
    for page in [shop(frame, money=199), shop(frame, sold=True), shop(frame, ("350", 1177, 312))]:
        m = Mission("realm", Config(realm_fallback=False))
        browse_shop(m, page)
        assert m.decide(page).tag == "er_shop_upgrades"


def test_shop_preempts_locked_special_gate_and_skips_used_merchant(frame, monkeypatch):
    from test_realm import apply

    from bh3.doors import Door
    from bh3.flow import Step

    m = Mission("realm", Config())
    places = [Door("真我", 526, 224, 52, 80, 0.97), Door("商店", 629, 245, 75, 88, 0.92)]
    monkeypatch.setattr("bh3.realm.detect", lambda f: places)
    f = gate(frame)
    apply(m, f, "er_floor_9")
    m.commit(Step("key", "F 高亮", tag="er_f", proof="F:gate"))
    assert apply(m, f, "er_walk").proof == m.realm.locked == "商店"
    assert not m.realm.special
    other = gate(frame, ("获得真我的刻印", 180, 322), ("前往", 761, 303))
    assert m.decide(other).op == "walk"
    door = gate(frame, ("下一层会遇到菲莉丝", 257, 324), ("前往", 765, 301))
    assert apply(m, door, "er_enter").proof == "商店"
    assert m.decide(door).op == "wait"
    places[1] = Door("商店摊位", 530, 265, 145, 148, 0.89)
    assert apply(m, gate(frame, floor=0), "er_walk").proof == "商店摊位"
    counter = gate(frame, ("商店", 826, 289), floor=0)
    apply(m, counter, "er_shop_open")
    assert m.decide(counter).op == "wait"
    apply(m, shop(frame, money=0), "er_shop_back")
    assert apply(m, counter, "er_walk").proof == "真我"
    assert apply(m, other, "er_enter").proof == "真我"
    assert m.decide(other).op == "wait"
    apply(m, gate(frame, floor=10), "er_floor_10")
    assert not m.realm.shop.done


def test_shop_on_panel_works_and_can_be_disabled(frame):
    from test_realm import apply

    panel = frame(
        ("请选择下一层传送锚点", 553, 78), ("第9层", 147, 44), ("真我", 395, 236), ("菲莉丝的商店", 840, 246)
    )
    for enabled, x in ((True, 840), (False, 395)):
        m = Mission("realm", Config(realm_shop=enabled))
        apply(m, panel, "er_floor_9")
        assert apply(m, panel, "er_panel").point[0] == x
        assert m.decide(panel).op == "wait"
        assert m.realm.shop.arriving == enabled


def test_shop_runner_replay(monkeypatch, tmp_path, frame):
    from test_integration import replay
    from test_realm_entry import repeat

    from bh3.config import REALM_TAKEOVER
    from bh3.doors import Door

    monkeypatch.setattr("bh3.realm.detect", lambda f: [Door("商店摊位", 640, 240, 116, 117, 0.92)])
    panel = frame(
        ("请选择下一层传送锚点", 600, 87), ("第9层", 156, 52), ("真我", 329, 236), ("商店", 795, 240)
    )
    prompt = gate(frame, ("商店", 810, 300), floor=10)
    goods = shop(frame, money=250)
    selected = shop(frame, money=250, selected=2)
    paid = shop(frame, money=0, sold=True)
    exit_gate = gate(frame, ("获得真我的刻印", 171, 320), ("前往", 750, 299), floor=10)
    finished = frame(("挑战结束", 546, 137), ("最终成绩", 810, 347))
    seq = repeat(
        panel, panel, prompt, prompt, goods, goods, goods, selected, selected, paid, paid, exit_gate, finished
    )
    r = replay(monkeypatch, tmp_path, "realm", Config(realm_mode=REALM_TAKEOVER), seq)
    r.realm_here = True
    assert "1 个刻印" in r.run_mission()
    assert r.controls.clicks == [(795, 240), (1024, 563), (792, 266), (1158, 671), (100, 31)]
    assert r.controls.keys == [("R", True), ("R", True)] and not r.controls.down


@pytest.mark.parametrize(
    "tag", ["er_shop_open", "er_shop_select", "er_shop_buy", "er_shop_scroll", "er_shop_back"]
)
def test_shop_runner_rejects_forged_action(frame, monkeypatch, tmp_path, tag):
    from test_integration import replay

    from bh3.flow import click
    from bh3.windows import Interrupted

    f = shop(frame, selected=2)
    r = replay(monkeypatch, tmp_path, "realm", Config(), [f, f])
    m = Mission("realm", r.conf)
    m.decide = lambda page: click("错误交易", (1158, 671), tag=tag)
    with pytest.raises(Interrupted, match="复核本局银币"):
        r.drive(m)
    assert not r.controls.keys and not r.controls.clicks


def test_see_entire_row_before_locking_a_gate(monkeypatch, frame):
    from test_realm import apply

    from bh3.doors import Door

    m = Mission("realm", Config())
    hits = []
    monkeypatch.setattr("bh3.realm.detect", lambda f: hits)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    p = gate(frame, floor=10)
    apply(m, p, "er_floor_10")
    for x in (43, 115, 284):
        p.img[156:323, x - 15 : x + 15] = (137, 12, 54)
        p.img[180:294, x - 6 : x + 6] = 255
    assert apply(m, p, "er_survey_left").point[0] < 0
    hits.append(Door("戒律", 644, 246, 131, 133, 0.92))
    near = gate(frame, ("前往", 790, 300), ("戒律的刻印", 149, 348), floor=10)
    assert apply(m, near, "er_centre_back").point[0] < 0
    assert not m.realm.locked
    hits += [Door("螺旋", 796, 222, 65, 70, 0.92), Door("商店", 450, 278, 58, 53, 0.88)]
    assert m.decide(near).tag == "er_centre_back"
    hits[0] = Door("戒律", 644, 246, 64, 69, 0.92)
    d = m.decide(gate(frame, floor=10))
    assert (
        d.tag == "er_compare"
        and d.proof == "商店"
        and "戒律" in d.note
        and "螺旋" in d.note
        and "商店优先" in d.note
    )
    hits.pop()
    hits.append(Door("黄金", 516, 238, 63, 68, 0.87))
    hits[0] = Door("戒律", 644, 246, 64, 69, 0.92)
    assert apply(m, gate(frame, floor=10), "er_compare").proof == "黄金"
    assert m.decide(near).tag != "er_enter"


def test_only_relocate_after_confirmed_stale_gate(monkeypatch, frame):
    from test_realm import apply

    m = Mission("realm", Config())
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    p = gate(frame, ("前往", 790, 300), ("黄金的刻印", 151, 337))
    apply(m, p, "er_floor_9")
    for i in range(3):
        apply(m, p, "er_enter")
        assert m.decide(p).op == "wait"
        m.realm.entered_at -= 6
        assert m.decide(frame()).op == "wait"
        assert m.decide(gate(frame, floor=10)).tag == "er_floor_10"
        assert m.decide(gate(frame, ("是否退出", 657, 377))).op == "stop"
        if i < 2:
            apply(m, p, "er_relocate")
        else:
            assert m.decide(p).op == "stop"


def test_pc_oblique_portals_require_physical_movement_before_interaction(frame, monkeypatch):
    from test_realm import apply

    from bh3.doors import Door

    m = Mission("realm", Config())
    floor = gate(frame, ("前往", 747, 302), ("获得「戒律」的刻印", 134, 347), floor=10)
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    hits = [Door("强敌", 462, 246, 63, 220, 0.93)]
    shapes = [(462, 63, 220), (565, 11, 65)]
    monkeypatch.setattr("bh3.realm_view.portal_shapes", lambda f: shapes)
    monkeypatch.setattr("bh3.realm.detect", lambda f: hits)
    apply(m, floor, "er_floor_10")
    assert apply(m, floor, "er_centre_side").point == (310, 535)
    assert m.realm.locked == "" and not m.realm.entered
    # The view is now frontal. Require a fresh, stable comparison before walking to the chosen gate.
    shapes[:] = [(498, 40, 40), (650, 39, 39), (783, 37, 38)]
    hits[:] = [Door(name, x, 269, w, h, 0.92) for name, (x, w, h) in zip(["戒律", "无限", "旭光"], shapes)]
    centred = gate(frame, floor=10)
    d = apply(m, centred, "er_compare")
    assert "戒律、无限、旭光" in d.note and m.realm.locked == "戒律"
    assert m.decide(centred).proof == "戒律"
    hits[1] = Door("商店", 641, 282, 47, 48, 0.96)
    assert m.decide(centred).proof == "商店"
    assert m.decide(floor).proof == "商店" and m.decide(floor).op != "key"


def test_overview_mirrors_and_does_not_compare_unread_gates(frame, monkeypatch):
    from bh3.doors import Door
    from bh3.realm_view import Overview

    scan = Overview()
    shapes = [(706, 10, 66), (815, 60, 216)]
    monkeypatch.setattr("bh3.realm_view.portal_shapes", lambda f: shapes)
    page = frame()
    step = scan.plan(page, [], ["螺旋", "黄金"], True, False)
    assert step.op == "walk" and step.point == (310, -535)
    scan.commit(step)
    shapes[:] = [(405, 68, 64), (621, 66, 62), (852, 69, 62)]
    detected = [Door("黄金", 405, 210, 68, 64, 0.97)]
    assert scan.plan(page, detected, ["螺旋", "黄金"], False, False).op == "look"
    scan.turns = 5
    assert scan.plan(page, detected, ["螺旋", "黄金"], False, False).op == "wait"
    detected += [Door("戒律", 621, 210, 66, 62, 0.95), Door("螺旋", 852, 210, 69, 62, 0.95)]
    assert scan.plan(page, detected, ["螺旋", "黄金"], False, False).proof == "螺旋"


def test_boss_gate_frames_do_not_exaggerate_measured_height(frame, monkeypatch):
    from bh3.config import VITA_DOORS
    from bh3.doors import Door
    from bh3.realm_view import Overview

    monkeypatch.setattr(
        "bh3.realm_view.portal_shapes", lambda f: [(437, 43, 134), (598, 37, 121), (751, 38, 79)]
    )
    doors = [
        Door("天慧", 436, 267, 46, 44, 0.91),
        Door("真我", 599, 265, 43, 49, 0.70),
        Door("刹那", 750, 267, 43, 44, 0.92),
    ]
    for special in (True, False):
        scan = Overview(centered=True)
        d = scan.plan(frame(), doors, VITA_DOORS.split(), False, special)
        assert d.tag == "er_compare" and d.proof == "真我"
        assert "天慧、真我、刹那" in d.note


def test_withdraw_before_turning_and_keep_row_reference_on_floor_12(frame, monkeypatch):
    from test_realm import apply

    from bh3.doors import Door
    from bh3.realm_arena import Platform

    m = Mission("realm", Config())
    f = gate(frame, ("前往", 744, 301), ("获得无限刻印", 164, 348), floor=12)
    hits = [Door("无限", 657, 249, 64, 138, 0.77)]
    shapes = [(657, 57, 195), (1234, 92, 237)]
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.detect", lambda f: hits)
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    monkeypatch.setattr("bh3.realm_view.platform", lambda f: Platform(301, 304))
    monkeypatch.setattr("bh3.realm_view.portal_shapes", lambda f: shapes)
    apply(m, f, "er_floor_12")
    assert apply(m, f, "er_centre_back").point[0] < 0 and not m.realm.locked
    # Even when the floor briefly resembles a platform edge we must not go
    # straight back to the gate that was just left.
    hits.clear()
    shapes.clear()
    assert m.decide(gate(frame, floor=12)).op == "look"
    hits.extend(
        [
            Door("无限", 380, 229, 40, 52, 0.8),
            Door("螺旋", 590, 221, 58, 68, 0.91),
            Door("浮生", 912, 231, 85, 99, 0.95),
        ]
    )
    floor = gate(frame, floor=12)
    step = apply(m, floor, "er_centre_side")
    assert step.point[0] < 0 and step.point[1] < 0
    hits[:] = [
        Door(k, x, 226, h, h, 0.96) for k, x, h in (("无限", 439, 53), ("螺旋", 635, 56), ("浮生", 810, 50))
    ]
    assert apply(m, floor, "er_compare").proof == "浮生" and m.realm.locked == "浮生"


def test_only_continue_the_real_phyllis_greeting_once(frame):
    from test_realm import apply

    from bh3.inspect import identify

    def greet(*more):
        return frame(
            ("隐藏", 84, 39),
            ("历史", 220, 38),
            ("跳过", 1178, 38),
            ("欢迎来到菲莉丝的商店，请问您需要什么帮助？", 511, 596),
            ("确认/下一步/下一句", 589, 704),
            *more,
        )

    m = Mission("realm", Config())
    assert identify(greet()) == "往世乐土 · 关内商店"
    for word in ("确认复活", "确认购买", "是否离开", "使用水晶"):
        assert m.decide(greet((word, 691, 322))).op not in {"key", "click"}
    assert Mission("realm", Config(realm_shop=False)).decide(greet()).op not in {"key", "click"}
    action = apply(m, greet(), "er_shop_greet")
    assert action.op == "click" and action.point == (592, 591)
    assert m.decide(greet()).op == "wait" and m.realm.shop.opened
    assert m.decide(shop(frame)).tag == "er_shop_scroll"


def test_pc_shop_white_frame_and_clipped_footer(frame):
    from test_realm import apply

    from bh3.realm_shop import offers

    def store(*more):
        words = [
            ("返回", 101, 29),
            ("购买刻印", 107, 100),
            ("升级刻印", 105, 166),
            ("更换配置", 106, 230),
            ("2072", 1203, 40),
            ("本次刷新消耗", 358, 668),
            ("0", 462, 668),
            ("购买刻印", 1144, 674),
            *more,
        ]
        for i, (title, hint) in enumerate(
            [
                ("乐园的宣叙", "能量越多造成的全伤害越高"),
                ("果林的宣叙", "能量恢复效率越高"),
                ("缭乱百花", "闪避技能额外触发一次"),
                ("栖影的C", "星之环的冷却时间降低"),
            ]
        ):
            y = 107 + i * 140
            words.extend([("普通", 1210, y), (title, 458, y), (hint, 730, y + 34), ("229", 1205, y + 68)])
        p = frame(*words)
        p.img[647:694, 1014:1242] = (132, 207, 251)
        return p

    p = store()
    m = Mission("realm", Config(realm_signs="星之环"))
    assert len(offers(p)) == 4
    browse_shop(m, p)
    apply(m, p, "er_shop_select")
    p.img[497:499, 247:1227] = 255
    assert m.decide(p).op == "wait"
    p.img[513:610, 228:230] = 246
    assert m.decide(p).op == "wait"
    p.img[513:610, 1240:1242] = 244
    assert [item.index for item in offers(p) if item.selected] == [4]
    other = Mission("realm", Config(realm_signs="星之环"))
    browse_shop(other, p)
    assert other.decide(p).op == "mark"
    assert m.decide(p).tag == "er_shop_buy"
    p.img[218:220, 247:1227] = 255
    p.img[345:347, 247:1227] = 255
    assert m.decide(p).op == "wait"
    assert not m.realm.shop.pending


def test_shop_reads_whole_list_before_any_purchase_and_relocates_by_identity(frame):
    from test_realm import apply

    def page(entries, amount=520, selected=-1):
        words = [
            ("返回", 93, 35),
            ("购买刻印", 93, 103),
            ("升级刻印", 94, 187),
            ("购买刻印", 1159, 668),
            (str(amount), 1206, 42),
        ]
        for i, (title, effect, price) in enumerate(entries):
            y = 108 + i * 140
            words.extend(
                [("普通", 1204, y), (title, 478, y), (effect, 685, y + 42), (str(price), 1204, y + 69)]
            )
        f = frame(*words, yellow=[(1011, 642, 220, 55)])
        if selected >= 0:
            for y in (78 + selected * 140, 205 + selected * 140):
                f.img[y : y + 2, 344:1214] = 255
        return f

    a = ("黄金宣叙", "全伤害提高", 221)
    b = ("强力护盾", "承受的元素伤害降低", 200)
    c = ("穿透低价", "元素穿透", 239)
    d = ("穿透高价", "元素穿透", 299)
    e = ("物理加成", "物理伤害提升", 100)
    top = page([a, b, c])
    end = page([c, d, e])
    m = Mission("realm", Config(realm_signs="元素穿透 全伤害提高"))
    for p, tag in [
        (end, "er_shop_top"),
        (top, "er_shop_top"),
        (top, "er_shop_scroll"),
        (end, "er_shop_scroll"),
        (end, "er_shop_rank"),
    ]:
        apply(m, p, tag)
        assert not m.realm.shop.selected and not m.realm.shop.pending
    assert len(m.realm.shop.catalog) == 5
    assert "239" in apply(m, end, "er_shop_select").note
    assert m.decide(page([c, d, e], selected=1)).op == "wait"
    apply(m, page([c, d, e], selected=0), "er_shop_buy")
    paid = page([d, e], amount=281)
    apply(m, paid, "er_shop_paid")
    seek = apply(m, paid, "er_shop_find")
    assert seek.point[1] < seek.end[1]
    assert "221" in apply(m, page([a, b], amount=281), "er_shop_select").note
    apply(m, page([a, b], amount=281, selected=0), "er_shop_buy")
    apply(m, page([b, d], amount=60), "er_shop_paid")
    assert m.realm.shop.spent == 460
    assert m.decide(page([b, d], amount=60)).tag == "er_shop_upgrades"


def test_shop_never_buys_on_partial_or_changed_catalog(frame):
    from test_realm import apply

    m = Mission("realm", Config())
    f = shop(frame)
    apply(m, f, "er_shop_top")
    apply(m, f, "er_shop_scroll")
    assert m.decide(shop(frame, price=255)).op == "wait"
    assert m.decide(shop(frame, money=450)).op == "wait"
    assert not m.realm.shop.ready
    assert m.decide(shop(frame, ("水晶", 590, 151))).op == "stop"


def test_white_shop_frame_ornament_cannot_override_or_duplicate_a_price(frame):
    from bh3.realm_shop import price_label
    from bh3.vision import Hit

    f = frame()
    amount = Hit("229", (1176, 389, 63, 37))
    curl = Hit("9", (1230, 428, 12, 12))
    assert price_label(f, [amount, curl], 340) is None
    f.img[310:312, 240:1224] = 255
    f.img[437:439, 240:1224] = 255
    for words in ([amount, curl], [curl, amount]):
        assert price_label(f, words, 340) == (229, 407)
    for box in [(1176, 389, 63, 37), (1230, 428, 12, 24), (1229, 398, 12, 12), (1180, 428, 12, 12)]:
        assert price_label(f, [amount, Hit("0", box)], 340) is None
    assert price_label(f, [curl], 340) is None
    assert price_label(f, [amount, Hit("30", curl.rect)], 340) is None


def test_local_shop_price_confirmation_needs_exact_agreement(frame):
    from bh3.realm_shop import price_label
    from bh3.vision import Hit

    f = frame()
    box = (1179, 321, 59, 38)
    amount = Hit("229", box, 0.85)
    for label, confidence, expected in [("229", 0.91, None), ("228", 0.99, None), ("229", 0.96, (229, 340))]:
        f._crops[((1186, 323, 49, 34), True)] = [Hit(label, box, confidence)]
        assert price_label(f, [amount], 273) == expected
        assert price_label(f, [amount, Hit("321", box)], 273) is None


def upgrade_list(
    frame,
    *more,
    coins=240,
    price=76,
    chosen=0,
    lit=True,
    title="旧梦如昨",
    capped=False,
    effect="每秒元素穿透提高",
    button="升级刻印",
):
    words = [
        ("返回", 98, 32),
        ("购买刻印", 106, 100),
        ("升级刻印", 105, 165),
        ("更换配置", 106, 230),
        (str(coins), 1207, 38),
        (button, 1153, 671),
        ("当前刻印", 928, 673),
        ("食用", 117, 663),
        ("普通", 1208, 107),
        ("溪流的宣叙", 454, 107),
        ("能量越多物理和元素伤害越高", 640, 151),
        ("76", 1217, 198),
        ("普通", 1208, 271),
        (title, 453, 271),
        (effect, 641, 311),
        (str(price), 1217, 340),
        ("普通", 1208, 411),
        ("纵使寻得", 453, 411),
        ("自身受到的全伤害降低", 641, 451),
        ("76", 1217, 479),
        *more,
    ]
    if capped:
        words.append(("已满级", 941, 337))
    f = frame(*words, yellow=[(1011, 642, 224, 56)] if lit else [])
    f.img[140:194, 6:203] = 249
    if chosen:
        top, bottom = [(78, 219), (242, 359), (382, 499)][chosen - 1]
        for y in (top, bottom):
            f.img[y : y + 2, 309:1223] = 251
    return f


def test_upgrade_list_uses_fresh_catalog_and_rereads_every_level(frame):
    from test_realm import apply

    m = Mission("realm", Config())
    store = shop(frame, money=490)
    browse_shop(m, store)
    apply(m, store, "er_shop_select")
    apply(m, shop(frame, money=490, selected=2), "er_shop_buy")
    assert m.decide(upgrade_list(frame)).op == "wait"
    apply(m, shop(frame, money=240, sold=True), "er_shop_paid")
    apply(m, shop(frame, money=240, sold=True), "er_shop_upgrades")
    assert m.realm.shop.upgrading and not m.realm.shop.catalog and not m.realm.shop.ready
    assert m.decide(shop(frame, money=240)).op == "wait"
    f = upgrade_list(frame)
    browse_shop(m, f)
    assert "元素穿透" in apply(m, f, "er_shop_select").note
    for wrong in (
        shop(frame, money=240, selected=2),
        f,
        upgrade_list(frame, chosen=1),
        upgrade_list(frame, chosen=2, lit=False),
        upgrade_list(frame, chosen=2, price=86),
        upgrade_list(frame, chosen=2, capped=True),
        upgrade_list(frame, chosen=2, coins=241),
        upgrade_list(frame, chosen=2, title="另一件刻印"),
        upgrade_list(frame, chosen=2, effect="承受的全伤害降低"),
        upgrade_list(frame, chosen=2, button="更换配置"),
    ):
        assert m.decide(wrong).op == "wait"
    good = upgrade_list(frame, chosen=2)
    assert apply(m, good, "er_shop_upgrade").point == (1153, 671)
    assert m.decide(good).op == "wait"
    assert m.decide(shop(frame, money=164)).op == "wait"
    assert m.decide(upgrade_list(frame, coins=163)).op == "stop"
    changed = upgrade_list(frame, coins=164, price=105, title="旧梦如昨+1", chosen=2)
    apply(m, changed, "er_shop_upgraded")
    assert not m.realm.shop.catalog and m.realm.shop.spent == 326
    browse_shop(m, changed)
    assert apply(m, changed, "er_shop_select").op == "mark"
    assert "105" in apply(m, changed, "er_shop_upgrade").note
    end = upgrade_list(frame, coins=59, price=105, capped=True)
    apply(m, end, "er_shop_upgraded")
    browse_shop(m, end)
    apply(m, end, "er_shop_back")
    assert m.realm.silver == m.realm.shop.spent == 431
    assert m.realm.signets == m.realm.purchases == 1 and m.realm.upgrades == 2


def test_upgrade_takeover_scans_and_scrolls_to_best_before_spending(frame):
    from test_realm import apply

    from bh3.config import REALM_TAKEOVER

    m = Mission("realm", Config(realm_mode=REALM_TAKEOVER))
    top = upgrade_list(frame)
    end = upgrade_list(frame, price=59, title="其他刻印", effect="全伤害提高")
    for page, tag in [
        (end, "er_shop_resume"),
        (end, "er_shop_top"),
        (top, "er_shop_top"),
        (top, "er_shop_scroll"),
        (end, "er_shop_scroll"),
        (end, "er_shop_rank"),
        (end, "er_shop_find"),
    ]:
        apply(m, page, tag)
    assert apply(m, top, "er_shop_select").point == (792, 277)
    for danger in ("金币", "水晶", "充值", "支付", "是否复活", "确定", "快捷购买"):
        assert m.decide(upgrade_list(frame, (danger, 623, 338), chosen=2)).op == "stop"
    assert apply(m, upgrade_list(frame, chosen=2), "er_shop_upgrade").proof.endswith(":76:240")


@pytest.mark.parametrize("options", [{"capped": True}, {"price": 250}, {"effect": "自身受到的全伤害降低"}])
def test_upgrade_unavailable_then_choose_next_rank_only(frame, options):
    from test_realm import apply

    for terms, tag in [("元素穿透", "er_shop_back"), ("元素穿透 元素伤害", "er_shop_select")]:
        m = Mission("realm", Config(realm_signs=terms, realm_fallback=True))
        f = upgrade_list(frame, **options)
        apply(m, f, "er_shop_resume")
        browse_shop(m, f)
        decision = apply(m, f, tag)
        if tag == "er_shop_select":
            assert decision.point == (792, 113)


def test_upgrade_toggle_and_no_upgradable_rows(frame):
    from test_realm import apply

    for config in (Config(realm_shop=False), Config(realm_upgrade=False)):
        assert Mission("realm", config).decide(upgrade_list(frame)).op == "stop"
    m = Mission("realm", Config(realm_upgrade=False))
    f = shop(frame, money=30)
    browse_shop(m, f)
    assert m.decide(f).tag == "er_shop_back"
    m = Mission("realm", Config())
    f = frame(
        ("返回", 98, 34),
        ("升级刻印", 105, 165),
        ("购买刻印", 105, 101),
        ("升级刻印", 1153, 671),
        ("240", 1207, 38),
        ("暂无可升级的刻印", 643, 351),
    )
    apply(m, f, "er_shop_resume")
    assert m.decide(f).tag == "er_shop_back"


def test_upgrade_runner_does_not_count_levels_as_new_signets(frame, monkeypatch, tmp_path):
    from test_integration import replay
    from test_realm_entry import repeat

    from bh3.config import REALM_TAKEOVER

    p = upgrade_list(frame, coins=76)
    done = upgrade_list(frame, coins=0)
    result = frame(("挑战结束", 546, 137), ("最终成绩", 810, 347))
    r = replay(
        monkeypatch,
        tmp_path,
        "realm",
        Config(realm_mode=REALM_TAKEOVER),
        repeat(p, p, p, p, p, upgrade_list(frame, coins=76, chosen=2), done, done, result),
    )
    r.realm_here = True
    assert "0 个刻印 · 升级 1 次" in r.run_mission()
    assert r.controls.clicks == [(1024, 244), (1024, 563), (792, 277), (1153, 671), (98, 32)]
    assert not r.controls.keys and not r.controls.down


def test_sold_rows_distinguish_adjacent_pages_without_available_items(frame):
    from test_realm import apply

    m = Mission("realm", Config())

    def sold(title):
        return frame(
            ("返回", 98, 34),
            ("升级刻印", 105, 165),
            ("购买刻印", 105, 101),
            ("购买刻印", 1153, 671),
            ("240", 1207, 38),
            (title, 457, 112),
            ("已售出", 1199, 175),
        )

    a, b = sold("乐园的宣叙"), sold("果林的宣叙")
    for page, tag in [
        (a, "er_shop_top"),
        (a, "er_shop_scroll"),
        (b, "er_shop_scroll"),
        (b, "er_shop_rank"),
        (b, "er_shop_upgrades"),
    ]:
        apply(m, page, tag)


def test_thin_side_of_gate_at_shop_exit_requires_walking_inward(frame, monkeypatch):
    from test_realm import apply

    from bh3.doors import Door
    from bh3.realm_view import Overview

    shapes = [(874, 9, 153)]
    monkeypatch.setattr("bh3.realm_view.portal_shapes", lambda f: shapes)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    f = gate(frame, ("前往", 744, 301), ("下一层结束后获得旭光的刻印", 201, 326), floor=13)
    m = Mission("realm", Config())
    apply(m, f, "er_floor_13")
    m.realm.shop.done = True
    move = apply(m, f, "er_centre_side")
    assert move.point[0] > 0 and move.point[1] < 0 and not m.realm.locked
    shapes.clear()
    assert m.decide(gate(frame, floor=13)).tag == "er_survey_right"
    shapes[:] = [(369, 13, 157)]
    assert Overview().plan(f, [], [], True, False).point[1] > 0
    shapes.clear()
    hits = [Door(k, x, 220, 63, 65, 0.91) for k, x in (("真我", 420), ("空梦", 655), ("旭光", 831))]
    monkeypatch.setattr("bh3.realm.detect", lambda f: hits)
    assert apply(m, gate(frame, floor=13), "er_compare").proof == "真我"


def test_four_portals_with_shop_must_not_override_visible_platform_edge(frame, monkeypatch):
    from test_realm import apply

    from bh3.doors import Door
    from bh3.realm_arena import Platform

    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    monkeypatch.setattr("bh3.realm_view.portal_shapes", lambda f: [])
    monkeypatch.setattr("bh3.realm_view.platform", lambda f: Platform(546, 331))
    doors = [
        Door(k, x, 222, h, h, 0.94)
        for k, x, h in (("无限", 560, 49), ("天慧", 757, 68), ("救世", 963, 82), ("商店", 1123, 94))
    ]
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    f = gate(frame, floor=12)
    for enabled in (True, False):
        m = Mission("realm", Config(realm_shop=enabled))
        apply(m, f, "er_floor_12")
        monkeypatch.setattr("bh3.realm_view.platform", lambda f: Platform(546, 331))
        step = apply(m, f, "er_ground")
        assert (
            step.point[0] > 0 and step.point[1] > 0 and not m.realm.locked and m.realm.overview.expected == 4
        )
        monkeypatch.setattr("bh3.realm_view.platform", lambda f: Platform(369, 381))
        doors[:] = [Door(k, x, 220, 48, 49, 0.95) for k, x in (("无限", 415), ("天慧", 573), ("救世", 712))]
        assert m.decide(f).op == "look"
        doors.append(Door("商店", 850, 220, 47, 49, 0.88))
        d = apply(m, f, "er_compare")
        assert d.proof == ("商店" if enabled else "救世")
        assert "无限、天慧、救世、商店" in d.note


def test_stall_blocks_middle_exit_and_missed_interaction_rechecks(frame, monkeypatch):
    from test_realm import apply

    from bh3.doors import Door

    hits = [
        Door("商店摊位", 918, 366, 392, 390, 0.94),
        Door("空梦", 1147, 261, 71, 71, 0.94),
        Door("旭光", 657, 264, 57, 61, 0.84),
    ]
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    monkeypatch.setattr("bh3.realm.detect", lambda f: hits)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    m = Mission("realm", Config())
    f = gate(frame, ("商店", 744, 301), floor=13)
    apply(m, f, "er_floor_13")
    apply(m, f, "er_shop_open")
    assert m.decide(f).op == "wait"
    m.realm.shop.open_at -= 5
    apply(m, f, "er_shop_realign")
    apply(m, f, "er_shop_open")
    m.realm.shop.open_at -= 5
    assert m.decide(f).op == "stop"
    m = Mission("realm", Config())
    apply(m, f, "er_floor_13")
    m.realm.shop.done = True
    d = apply(m, f, "er_pass_stall")
    assert d.point[0] > 0 and d.point[1] < 0 and m.realm.overview.expected == 3
    hits.pop(0)
    assert m.decide(f).op != "key" and not m.realm.locked
    hits[:] = [Door(k, x, 220, 62, 69, 0.94) for k, x in (("旭光", 385), ("真我", 615), ("空梦", 847))]
    assert apply(m, f, "er_compare").proof == "真我"


def test_recent_exit_only_suppresses_same_shop_and_balance(tmp_path, frame, monkeypatch):
    from bh3.realm_shop import field_coins, recent_visit, remember_visit

    monkeypatch.setattr("bh3.realm_shop.time.time", lambda: 8500)
    assert field_coins(frame(("×62", 1240, 31))) == 62
    assert field_coins(frame(("00:00", 1112, 30))) is None
    remember_visit(tmp_path, 103, 13, 62)
    assert recent_visit(tmp_path, 103, 13, 62)
    for pid, floor, coins in [(102, 13, 62), (103, 12, 62), (103, 13, 61), (103, 13, None)]:
        assert not recent_visit(tmp_path, pid, floor, coins)
    monkeypatch.setattr("bh3.realm_shop.time.time", lambda: 9500)
    assert not recent_visit(tmp_path, 103, 13, 62)
    (tmp_path / "realm_shop_visit.json").write_text("broken", encoding="utf8")
    assert not recent_visit(tmp_path, 103, 13, 62)


def test_shop_floor_user_view_is_already_aligned(frame, monkeypatch):
    from test_realm import apply

    from bh3.doors import Door

    f = gate(frame, floor=13)
    doors = [
        Door("空梦", 333, 266, 91, 97, 0.97),
        Door("旭光", 938, 269, 67, 80, 0.96),
        Door("真我", 666, 269, 80, 83, 0.94),
    ]
    monkeypatch.setattr(
        "bh3.realm_view.portal_shapes", lambda f: [(337, 92, 179), (666, 73, 145), (937, 61, 154)]
    )
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    m = Mission("realm", Config())
    apply(m, f, "er_floor_13")
    m.realm.shop.done = True
    d = apply(m, f, "er_compare")
    assert "空梦、真我、旭光" in d.note and d.proof == "真我"
    assert apply(m, f, "er_walk").point == (150, 0)
    assert (
        apply(
            m, gate(frame, ("前往", 744, 301), ("下一层获得真我的刻印", 160, 316), floor=13), "er_enter"
        ).proof
        == "真我"
    )


def test_distant_stall_masks_the_middle_door_not_an_excuse_to_back_up(frame):
    from bh3.doors import Door
    from bh3.realm_hud import skill_lit
    from bh3.realm_view import Overview

    o = Overview()
    visible = [
        Door("商店摊位", 637, 307, 166, 148, 0.90),
        Door("旭光", 488, 270, 40, 41, 0.82),
        Door("空梦", 767, 269, 35, 39, 0.72),
    ]
    d = o.pass_stall(visible)
    assert d.tag == "er_pass_stall" and d.point[0] >= 0 and d.point[1] > 0
    o.commit(d)
    visible[0] = Door("商店摊位", 647, 311, 176, 151, 0.93)
    assert o.expected == 3 and o.pass_stall(visible).point[1] > 0
    f = frame()
    f.img[493:500, 1021:1066] = 255
    f.img[555:565, 1012:1059] = (54, 181, 254)
    assert not skill_lit(f)


def test_floor_14_move_in_from_distance_and_ignore_split_glyph(frame, monkeypatch):
    from test_realm import apply

    from bh3.doors import Door

    doors = [
        Door("浮生", 502, 264, 46, 41, 0.83),
        Door("天慧", 655, 264, 40, 45, 0.76),
        Door("繁星", 795, 264, 38, 39, 0.91),
    ]
    shapes = [(501, 38, 121), (555, 13, 44), (653, 29, 41), (799, 21, 70)]
    monkeypatch.setattr("bh3.realm_view.portal_shapes", lambda f: shapes)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    f = gate(frame, floor=14)
    f.img[376:592, 40:1090] = (111, 74, 116)
    m = Mission("realm", Config())
    apply(m, f, "er_floor_14")
    assert apply(m, f, "er_centre_forward").point[0] > 0
    assert m.realm.overview.expected == 3
    shapes.clear()
    doors[:] = [Door(k, x, 265, 70, 74, 0.91) for k, x in (("浮生", 380), ("天慧", 648), ("繁星", 891))]
    assert apply(m, f, "er_compare").proof == "浮生"
