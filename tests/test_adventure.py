# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Open-world task replays. All clicks and reads are in memory."""

import json

import pytest
from test_activity import HOME, bar, check_stream
from test_integration import replay
from test_vision import screen

from bh3.adventure import WORLDS, board_world, label
from bh3.config import DAILY, PRESETS, Config
from bh3.flow import Mission
from bh3.inspect import identify
from bh3.run import Gate
from bh3.vision import Frame, template


def board(frame, k="hq", *, n=1, count="待完成1/5", lite=True, extra=()):
    icons = [(f"ow_board_{k}", 10, 579), HOME]
    for i in range(n):
        icons.append((f"ow_full_{k}", 350 + i * 148, 345))
    items = [("冒险委托", 172, 92), *extra]
    if count:
        items.append((count, 886, 107))
    if lite:
        items.append(("一键减负", 1145, 558))
    return frame(*items, icons=icons, yellow=[(1040, 532, 203, 55)] if lite else [])


def one_confirm(frame, text="消耗1张加速券完成1个冒险委托"):
    return frame(("冒险委托", 637, 119), (text, 623, 329), ("减负", 642, 566), yellow=[(541, 532, 198, 60)])


def commit(m, f, tag):
    step = m.decide(f)
    assert step.tag == tag, (tag, step)
    assert step.corroborates(m.decide(f))
    m.commit(step)
    return step


@pytest.mark.parametrize("k", list(WORLDS))
def test_maps_and_one_lite(k, frame, bridge_frame):
    world = WORLDS[k]
    m = Mission("adventure", Config(adventure_world=world))
    commit(m, bridge_frame, "entry")
    commit(m, frame(("出击", 526, 99), ("开放世界", 167, 412)), "ow_enter")
    if k == "hq":
        menu = frame(("冒险委托", 238, 142), icons=[("ow_menu_hq", 484, 53)])
    elif k == "sakura":
        menu = frame(("冒险委托", 238, 141), icons=[("ow_menu_sakura", 443, 93)])
    elif k == "apho":
        menu = frame(("委托", 782, 658), icons=[("ow_menu_apho", 228, 463)])
    else:
        menu = frame(("查看委托", 841, 369), icons=[("ow_menu_apho2", 145, 14)])
    assert label(menu) == "开放世界 · " + world
    commit(m, menu, "ow_world")
    commit(m, menu, "ow_board")
    b = board(frame, k)
    assert board_world(b) == k and identify(b) == "冒险委托 · " + world
    assert commit(m, b, "ow_lite").point == (1145, 558)
    assert m.decide(b).op != "click"
    commit(m, one_confirm(frame), "ow_confirm")
    assert m.decide(one_confirm(frame)).op == "stop"
    commit(m, frame(("委托任务奖励", 622, 449), ("确定", 641, 565)), "ow_reward")
    commit(m, b, "finish")
    assert m.decide(b).note == "返回舰桥"
    assert m.decide(bridge_frame).op == "done"


def test_pick_one_by_reward_without_reroll(frame):
    before = board(frame, n=0, count="已接取0/5", lite=False, extra=[("选择", 434, 360), ("选择", 662, 370)])
    m = Mission("adventure", Config())
    commit(m, before, "ow_world")
    commit(m, before, "ow_choose")
    assert m.decide(before).op != "click"
    picker = frame(
        ("接取冒险委托", 157, 105),
        ("接取", 220, 651),
        ("接取", 646, 651),
        ("接取", 1051, 651),
        ("刷新", 1162, 105),
        ("免费", 1005, 101),
        icons=[("ow_hq_ae", 164, 552), ("ow_hq_crystal", 600, 543)],
        yellow=[(102, 620, 235, 63), (505, 620, 250, 63), (926, 620, 271, 63)],
    )
    assert identify(picker) == "冒险委托 · 接取"
    choice = commit(m, picker, "ow_pick")
    assert choice.point == (646, 651) and "水晶" in choice.note
    assert m.decide(picker).op != "click"
    confirm = frame(
        ("是否消耗30体力接取该冒险委托", 645, 326), ("确定", 802, 477), yellow=[(699, 452, 212, 50)]
    )
    assert Mission("adventure", Config()).decide(confirm).op == "stop"
    commit(m, confirm, "ow_accept")
    assert m.decide(before).op != "click"
    commit(m, board(frame), "ow_lite")
    commit(m, one_confirm(frame), "ow_confirm")
    # A different reward preference should change only the candidate, never touch refresh.
    c = Config(adventure_reward="逆熵·虚数核心")
    m2 = Mission("adventure", c)
    commit(m2, before, "ow_world")
    commit(m2, before, "ow_choose")
    assert commit(m2, picker, "ow_pick").point == (220, 651)


def test_multiple_pending_never_use_bulk(frame):
    b = board(frame, n=3, count="待完成3/5")
    m = Mission("adventure", Config())
    commit(m, b, "ow_world")
    assert commit(m, b, "ow_one").point[0] < 450
    assert m.decide(one_confirm(frame, "加速完成委托")).op == "stop"
    assert m.decide(one_confirm(frame, "完成3个冒险委托")).op == "stop"
    assert m.decide(one_confirm(frame)).tag == "ow_confirm"
    for count in ("待完成3/5", "待完成2/5", "", "已接取5/5"):
        b = board(frame, n=0, count=count)
        another = Mission("adventure", Config())
        commit(another, b, "ow_world")
        assert another.decide(b).tag == "unconfirmed"
    conflict = board(frame, n=2, count="待完成1/5")
    another = Mission("adventure", Config())
    commit(another, conflict, "ow_world")
    assert another.decide(conflict).tag == "unconfirmed"


def test_incomplete_number_cannot_confirm(frame):
    b = board(frame, n=1, count="")
    m = Mission("adventure", Config())
    commit(m, b, "ow_world")
    commit(m, b, "ow_lite")
    assert m.decide(one_confirm(frame, "一键减负")).op == "stop"
    assert m.decide(one_confirm(frame)).tag == "ow_confirm"


@pytest.mark.parametrize(
    "text",
    [
        "一键减负全部委托",
        "完成2个冒险委托",
        "本次减负5项",
        "加速券×4",
        "是否消耗3张休假券",
        "购买1个加速券",
        "支付确认",
        "加速券不足",
        "加速完成消耗水晶",
        "是否消耗星石",
        "体力不足",
        "批量减负",
        "完成所有冒险委托",
        "消耗五张加速券",
        "金币补全",
        "更换地图",
        "权限激活确认",
        "完成1个委托，消耗2张加速券",
        "代币减负",
        "重置委托",
        "一键减负5/5",
    ],
)
def test_adventure_forbidden_confirmation(frame, text):
    m = Mission("adventure", Config())
    b = board(frame)
    commit(m, b, "ow_world")
    commit(m, b, "ow_lite")
    assert m.decide(one_confirm(frame, text)).op == "stop"


def test_ignore_guild_and_untrusted_dialogs(frame):
    m = Mission("adventure", Config())
    assert m.decide(one_confirm(frame)).op != "click"
    for word in ("委托申请次数", "舰团奖池", "委托回收", "模拟作战室", "战场减负", "材料远征减负"):
        assert m.decide(board(frame, extra=[(word, 234, 352)])).op == "stop"
    assert Mission("commission", Config()).decide(board(frame)).op != "click"
    other = Mission("adventure", Config(adventure_world="天命总部"))
    assert other.decide(board(frame, "sakura")).tag == "unconfirmed"
    read_only = Mission("adventure", Config(adventure_accept=False))
    empty = board(frame, n=0, count="待完成0/5", lite=False, extra=[("选择", 618, 426)])
    commit(read_only, empty, "ow_world")
    assert read_only.decide(empty).tag == "unconfirmed"


def test_ocr_board_and_confirm():
    pixels = screen([(85, 92, "冒险委托"), (700, 95, "待完成1/5"), (1080, 533, "一键减负")])
    pixels[533:573, 1050:1070] = (75, 225, 255)
    pixels[533:573, 1200:1241] = (75, 225, 255)
    for name, x, y in [("ow_board_apho2", 12, 574), ("ow_full_apho2", 356, 325)]:
        icon, _ = template(name)
        pixels[y : y + icon.shape[0], x : x + icon.shape[1]] = icon
    b = Frame(pixels)
    assert identify(b) == "冒险委托 · 后崩坏书二"
    m = Mission("adventure", Config())
    commit(m, b, "ow_world")
    commit(m, b, "ow_lite")
    dialog = screen(
        [(563, 105, "冒险委托"), (428, 294, "消耗1张加速券完成1个冒险委托"), (601, 548, "确认减负")]
    )
    dialog[541:586, 570:596] = (75, 225, 255)
    dialog[541:586, 712:740] = (75, 225, 255)
    commit(m, Frame(dialog), "ow_confirm")


def test_two_frame_guard_rejects_changed_board(frame):
    m = Mission("adventure", Config())
    single = board(frame)
    many = board(frame, n=3, count="待完成3/5")
    commit(m, single, "ow_world")
    gate = Gate()
    assert not gate.consider(m.decide(single))
    assert not gate.consider(m.decide(many))
    assert not gate.consider(m.decide(single))


def transaction(frame, bridge_frame):
    hub = frame(("出击", 519, 98), ("开放世界", 159, 409))
    b = board(frame)
    reward = frame(("冒险委托任务奖励", 652, 444), ("确认", 632, 569))
    return (
        [bridge_frame] * 2
        + [hub] * 2
        + [b] * 4
        + [one_confirm(frame)] * 2
        + [reward] * 2
        + [b] * 4
        + [bridge_frame] * 2
    )


@pytest.mark.parametrize("after", [600, 640, 510, None])
def test_full_replay_stops_after_one(frame, bridge_frame, monkeypatch, tmp_path, after):
    stream = check_stream(bridge_frame, bar(frame, 510))
    stream += transaction(frame, bridge_frame)
    stream += check_stream(bridge_frame, bar(frame, after))
    r = replay(monkeypatch, tmp_path, "adventure", Config(), stream)
    note = r.run_mission()
    assert "1 单" in note
    if after is None or after == 510:
        assert r.activity_issue and "adventure" in r.skipped
    else:
        assert r.reached and "adventure" in r.reserved
    for code in ("materials", "mirage", "arena_lite", "adventure"):
        r.code = code
        r.run_mission()
    assert r.controls.clicks.count((1145, 558)) == 1
    assert r.controls.clicks.count((642, 566)) == 1
    assert not r.controls.keys


def test_two_separate_commissions_with_intermediate_review(frame, bridge_frame, monkeypatch, tmp_path):
    stream = check_stream(bridge_frame, bar(frame, 400))
    for v in (500, 600):
        stream += transaction(frame, bridge_frame)
        stream += check_stream(bridge_frame, bar(frame, v))
    r = replay(monkeypatch, tmp_path, "adventure", Config(), stream)
    assert "2 单" in r.run_mission()
    assert r.controls.clicks.count((1145, 558)) == 2
    assert r.reached and not r.skipped


def test_old_settings_preserve_selection_and_new_bounds(tmp_path):
    c = Config()
    c.save(tmp_path)
    path = tmp_path / "settings.json"
    old = json.loads(path.read_text("utf-8"))
    old["order"].remove("adventure")
    old = {k: v for k, v in old.items() if not k.startswith("adventure_")}
    path.write_text(json.dumps(old), "utf-8")
    assert Config.load(tmp_path) == c
    assert "adventure" not in c.enabled
    assert "adventure" in DAILY and PRESETS["冒险委托与领奖"] == ["adventure", "daily", "activity"]
    for value in (0, 6, True, 2.5, None):
        with pytest.raises(ValueError):
            Config(adventure_limit=value).validate()
    with pytest.raises(ValueError):
        Config(adventure_world="其他").validate()
