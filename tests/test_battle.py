# SPDX-License-Identifier: LicenseRef-MITNC-1.0
import pytest

from bh3.battle import HUD, HudReader, Rotation, parse_combo
from bh3.config import KEYS, TEAM_POINTS, TEAM_RECTS, Config, Team
from bh3.flow import Mission


class Fake:
    def __init__(self):
        self.log = []

    def key(self, k, down):
        self.log.append((k, down))

    def release(self):
        self.log.append("release")


@pytest.mark.parametrize("pos", range(1, 5))
def test_slot(frame, pos):
    c = Config()
    c.selection["sortie"] = pos
    m = Mission("sortie", c)
    prepare = frame(("预设队伍", 503, 119), ("开始战斗", 1164, 666))
    assert m.decide(prepare).tag == "team_open"
    picker = frame(("预设队伍", 1176, 38))
    choose = m.decide(picker)
    assert choose.point == TEAM_POINTS[pos]
    m.commit(choose)
    assert m.decide(prepare).op == "stop"
    x, y, *_ = TEAM_RECTS[pos]
    selected = frame(("预设队伍", 1176, 35), ("确认", 1140, 655), icons=[("preset_selected", x + 10, y + 12)])
    d = m.decide(selected)
    assert d.tag == "team_ok"
    m.commit(d)
    assert m.decide(prepare).tag == "launched"
    assert m.decide(frame(("装备将被锁定", 663, 320), ("确认", 712, 502))).op == "stop"


def test_incorrect_team_name(frame):
    c = Config()
    c.selection["sortie"] = 1
    c.teams[1].expected = "冰伤队"
    m = Mission("sortie", c)
    assert m.decide(frame(("预设队伍", 1176, 38), ("火伤队", 352, 123))).op == "wait"
    assert m.decide(frame(("预设队伍", 1176, 38), ("冰伤队", 352, 123))).tag == "team_choose"


def test_hud_rejects_pause_without_evidence(frame):
    hud = HudReader()
    assert not hud.scan(frame(icons=[("pause", 38, 52)]), 1).live
    both = frame(icons=[("pause", 38, 52), ("dodge_hud", 993, 473)])
    assert hud.scan(both, 2).live
    off = frame(icons=[("pause", 38, 52), ("dodge_hud", 993, 473), ("attack_off", 1163, 615)])
    assert hud.scan(off, 3).disabled


def test_interrupt_during_charge():
    r = Rotation(Team("test", 0, style="自定义", combo="蓄力:700 普攻*3", approach=False))
    sink = Fake()
    for now in [0, 0.045, 0.128]:
        r.tick(HUD(True), now, sink, KEYS["纯键盘"])
    assert sink.log == [("J", True)]
    r.tick(HUD(False), 0.13, sink, KEYS["纯键盘"])
    assert sink.log[-1] == "release" and r.held is None
    r.tick(HUD(True), 0.16, sink, KEYS["纯键盘"])
    assert len(sink.log) == 2


def test_reactions():
    r = Rotation(Team("test", 1, style="识别角色", approach=False))
    assert r.next(HUD(True, threat=True), 0.01).key == "dodge"
    assert r.next(HUD(True, ring=True), 0.03).key == "ring"
    assert r.next(HUD(True, role="真理之律者", ultimate=True), 10).key == "ultimate"
    assert r.last_role == "真理之律者"
    assert (
        Rotation(Team("test", 1, style="不开环", approach=False)).next(HUD(True, ring=True), 0.03).key
        != "ring"
    )


@pytest.mark.parametrize("s", ["Alt+F4", "等待:500", "普攻*0", "普攻*21", "蓄力:5000", "按键:1", ""])
def test_invalid(s):
    with pytest.raises(ValueError):
        parse_combo(s)


def test_practice_never_enters_ranked_battle(frame, bridge_frame):
    m = Mission("practice", Config())
    assert "practice" not in m.conf.enabled
    assert m.decide(bridge_frame).tag == "entry"
    assert m.decide(frame(("挑战", 534, 104), ("记忆战场", 774, 288))).op != "click"
    assert m.decide(frame(("战术课堂", 122, 512))).tag == "lesson_hub"
    ranked = [("战场减负", 925, 663), ("战斗开始", 1112, 665)]
    assert m.decide(frame(*ranked)).op == "wait"
    practice = m.decide(frame(*ranked, ("训练模式", 451, 557)))
    assert practice.tag == "training_tab"
    m.commit(practice)
    assert m.decide(frame(*ranked)).op == "wait"
    for risk in ["消耗5体力", "使用挑战书", "正式挑战", "锁定装备", "确认讨伐", "确认购买"]:
        assert m.decide(frame(("进入训练", 1173, 638), (risk, 639, 332))).op == "stop"
    entry = m.decide(frame(("进入训练", 1173, 638)))
    assert entry.tag == "practice_prep"


def test_no_false_arena_victory(frame):
    from bh3.inspect import identify

    menu = frame(
        ("战场减负", 916, 677),
        ("今日剩余挑战次数", 1157, 621),
        ("战斗开始", 1117, 674),
        ("再挑战成功1次可获得", 1149, 527),
        icons=[("back", 14, 17)],
    )
    assert identify(menu) == "记忆战场"
    assert Mission("practice", Config()).decide(menu).tag == "exit_arena"


def test_classroom_goes_only_to_named_lesson(frame):
    m = Mission("practice", Config())
    index = frame(
        ("星之环教学", 604, 101),
        ("机制教学", 849, 104),
        ("全部", 739, 168),
        ("孑遗千星", 333, 252),
        ("次生银翼", 348, 378),
    )
    step = m.decide(index)
    assert step.point == (333, 252)
    m.commit(step)
    assert (
        m.decide(frame(("付费关卡", 310, 299), ("消耗体力", 988, 605), ("自由训练", 893, 531))).op == "stop"
    )
    assert m.decide(frame(("战斗开始", 1140, 661))).op == "wait"
    assert m.decide(frame(("自由训练", 867, 515))).tag == "lesson_free"


def test_completed_tutorial_only(frame):
    known = [
        ("角色教学", 567, 143),
        ("孑遗千星", 617, 193),
        ("基础战斗教学1", 650, 317),
        ("基础战斗教学2", 984, 317),
        ("点击播放视频", 1025, 428),
    ]
    f = frame(*known)
    m = Mission("practice", Config())
    assert m.decide(f).op == "wait"
    f.img[295:320, 736:754] = (165, 239, 65)
    assert Mission("practice", Config(lesson="次生银翼")).decide(f).tag != "lesson_1"
    d = m.decide(f)
    assert d.tag == "lesson_1" and d.point == (650, 317)
    m.commit(d)
    assert m.decide(f).op == "wait"
    assert m.decide(frame(("体力消耗", 393, 230), ("战斗开始", 1029, 651))).op == "stop"
    assert m.decide(frame(icons=[("pause", 25, 19)])).op == "battle"


def test_practice_prepare_requires_classroom(frame):
    sheet = [
        ("基础战斗教学1", 182, 124),
        ("通过教学关卡一步步熟悉孑遗千星的战", 236, 437),
        ("可能掉落", 630, 182),
        ("战斗准备", 1102, 674),
    ]
    yellow = [(966, 646, 273, 52)]
    m = Mission("practice", Config())
    assert m.decide(frame(*sheet, ("体力消耗", 807, 660), yellow=yellow)).op == "stop"
    go = m.decide(frame(*sheet, yellow=yellow))
    assert go.tag == "lesson_prepare"
    ready = frame(("开战", 1180, 677), yellow=yellow)
    assert m.decide(ready).op != "click"
    m.commit(go)
    assert m.decide(ready).op == "stop"
    free = frame(("开战", 1116, 668), ("试用", 103, 435), ("消耗体力-0", 754, 670), yellow=yellow)
    free.local_text = lambda *args, **kw: True
    assert m.decide(free).tag == "launched"
    assert m.decide(frame(("今日挑战次数", 721, 669), ("开战", 1180, 677), yellow=yellow)).op == "stop"


@pytest.mark.parametrize(
    "cost", ["消耗体力-6", "消耗体力-10", "消耗体力-01", "体力消耗", "消耗体力", "消耗体力-0/1", "挑战书×1"]
)
def test_no_paid_trial(frame, cost):
    f = frame(
        ("试用", 102, 441),
        ("孑遗千星作为队长", 150, 575),
        (cost, 750, 674),
        ("开战", 1120, 669),
        yellow=[(990, 632, 249, 57)],
    )
    f.local_text = lambda *args, **kw: True
    assert Mission("practice", Config()).decide(f).op == "stop"


def test_two_validations_of_zero_stamina(frame):
    f = frame(
        ("试用", 102, 441),
        ("孑遗千星作为队长", 150, 575),
        ("消耗体力-0", 750, 674),
        ("开战", 1120, 669),
        yellow=[(990, 632, 249, 57)],
    )
    m = Mission("practice", Config())
    f.local_text = lambda *args, **kw: False
    assert m.decide(f).op == "stop"
    f.local_text = lambda *args, **kw: True
    assert m.decide(f).tag == "launched"
    from bh3.vision import Hit

    f.words.append(Hit("消耗5体力", (306, 316, 253, 28), 0.66))
    assert m.decide(f).op == "stop"


def test_follow_real_classroom_cue(frame):
    import cv2

    from bh3.battle import Tutorial, teaching_hint
    from bh3.vision import template

    f = frame(
        ("孑遗千星", 122, 297),
        ("跳跃", 449, 220),
        ("普通攻击", 527, 219),
        ("普通攻击", 604, 219),
        icons=[("pause", 37, 21)],
    )
    f.img[654:666, 428:806] = (243, 191, 79)
    cv2.circle(f.img, (1133, 497), 65, (255, 170, 68), 22)
    role = cv2.resize(template("vita")[0], None, fx=0.64, fy=0.64)
    h, w = role.shape[:2]
    f.img[620 : 620 + h, 1171 : 1171 + w] = role
    assert teaching_hint(f) == "跳跃"
    assert HudReader().scan(f, 0).role == "孑遗千星"
    assert Mission("practice", Config()).decide(f).op == "battle"
    hints = Tutorial()
    assert hints.read(f, 0) == "跳跃"
    policy = Rotation(Team("教学", 0))
    assert policy.next(HUD(True, hint="跳跃"), 1).key == "jump"
    policy.last["jump"] = 1
    assert policy.next(HUD(True, hint="跳跃"), 1.4).key == "attack"
    assert policy.next(HUD(True, hint="武器技"), 2).key == "weapon"


def test_dialog_only_in_training(frame):
    from bh3.battle import lesson_speech
    from bh3.inspect import identify
    from bh3.vision import Hit

    f = frame(
        ("孑遗千星", 103, 295),
        ("孑遗千星的分支攻击", 579, 112),
        ("确认/下一步/下一句", 573, 704),
        icons=[("pause", 31, 29)],
    )
    assert not lesson_speech(f)
    f.img[92:214, 307:1180] = 255
    assert lesson_speech(f)
    assert identify(f) == "教学说明"
    assert not HudReader().scan(f, 0).live
    assert Mission("practice", Config()).decide(f).op == "battle"
    f.words.append(Hit("是否退出关卡", (538, 352, 105, 32)))
    assert not lesson_speech(f)
    assert Mission("practice", Config()).decide(f).op == "stop"


def test_blue_exit_only_when_instructed(frame):
    from bh3.training import advance, end_notice, find_beacon, interaction
    from bh3.vision import Hit

    f = frame(("孑遗千星", 92, 290), ("与蓝圈交互即可结束关卡", 610, 489), icons=[("pause", 32, 24)])
    f.img[654:666, 428:806] = (243, 191, 79)
    f.img[306:364, 790:800] = (243, 161, 104)
    f.img[279:364, 804:807] = (243, 161, 104)
    f.img[311:389, 196:221] = (255, 173, 79)
    assert end_notice(f) and not interaction(f)
    target = find_beacon(f)
    assert 790 <= target.x <= 806 and target.bottom in range(362, 368)
    forward, right = advance(target)
    assert forward > right > 0
    assert Mission("practice", Config()).decide(f).op == "battle"
    f.words.append(Hit("结束关卡", (910, 325, 125, 41)))
    assert interaction(f)


def test_exit_after_camera_turn(frame):
    from bh3.training import Beacon, advance, find_beacon

    near = frame(("与蓝圈交互即可结束关卡", 610, 489))
    near.img[444:576, 286:396] = (243, 161, 104)
    current = find_beacon(near, Beacon(768, 550, 118, 140))
    assert current and current.x < 365
    forward, side = advance(current)
    assert forward == 0 and -100 < side < 0
