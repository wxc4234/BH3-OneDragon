# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""No game connection. Synthetic screens plus optional upstream sample and local ONNX."""

from pathlib import Path

import numpy as np
import pytest

from bh3.battle import HUD, HudReader, Rotation
from bh3.config import REALM_MODES, Config, priorities
from bh3.doors import WEIGHTS, Door, decode, detect, steer, target
from bh3.flow import Mission, Step
from bh3.inspect import identify
from bh3.realm import cards, choose_card, floor_number
from bh3.run import Gate
from bh3.vision import Frame, read_image


def apply(m, f, tag):
    d = m.decide(f)
    assert d.tag == tag, d
    m.commit(d)
    return d


def panel(frame, family="繁星", floor=6, third="受到的全伤害提高", lit=False):
    f = frame(
        (f"第{floor}层", 216, 59),
        (f"「{family}」的刻印", 650, 115),
        ("请选择英桀的刻印", 610, 166),
        ("武器技命中", 723, 215),
        ("物理和元素", 769, 244),
        ("伤害提高", 689, 267),
        ("极限闪避技能", 730, 370),
        ("全伤害减少", 748, 395),
        ("使用必杀技", 725, 521),
        (third, 824, 556),
        ("选择刻印", 1132, 674),
    )
    if lit:
        f.img[644:696, 1011:1245] = (136, 206, 251)
    return f


def test_proof_on_real_signet_sample():
    src = Path(".work/Maa_bbb/assets/resource/base/image/周常/往世乐土/刻印选择/普通优先级定制/素材.png")
    if not src.is_file():
        pytest.skip("本地上游样本未导入")
    f = Frame(read_image(src))
    assert identify(f) == "往世乐土 · 刻印"
    assert floor_number(f) == 6
    assert [c.index for c in cards(f)] == [1, 2, 3]
    m = Mission("realm", Config())
    apply(m, f, "er_floor_6")
    apply(m, f, "er_pick_3")
    assert m.decide(f).op == "wait"
    assert choose_card(cards(f), ["武器技"], False).index == 1
    assert choose_card(cards(f), ["闪避"], False).index == 2
    if WEIGHTS.is_file():
        assert detect(f) == []


def test_signet_selection_and_change(frame):
    m = Mission("realm", Config())
    f = panel(frame)
    apply(m, f, "er_floor_6")
    d = apply(m, f, "er_pick_3")
    assert d.point[1] > 495
    assert m.decide(f).op == "wait"
    changed = panel(frame, third="每次攻击提高全伤害", lit=True)
    assert m.decide(changed).op == "wait"
    apply(m, panel(frame, lit=True), "er_confirm")
    assert m.realm.signets == 1
    assert m.decide(f).op == "wait"
    assert m.decide(panel(frame, floor=9)).op == "wait"
    assert m.decide(panel(frame, floor=4)).op == "wait"
    apply(m, panel(frame, floor=7), "er_floor_7")
    assert m.decide(f).op == "wait"


def test_selection_gate_checks_identity():
    gate = Gate()
    one = Step("click", "第 3 项", (818, 561), tag="er_pick_3", proof="a")
    two = Step("click", "第 3 项", (818, 561), tag="er_pick_3", proof="b")
    assert not gate.consider(one)
    assert not gate.consider(two)
    assert gate.consider(two)


def test_special_priority_and_deny(frame):
    c = Config(realm_fallback=False, realm_exclusive="机甲 星之环")
    f = panel(frame, "真我", third="机甲期间全伤害提高")
    m = Mission("realm", c)
    apply(m, f, "er_floor_6")
    assert m.decide(f).tag == "er_pick_3"
    assert m.decide(panel(frame, "真我")).op == "stop"
    assert Mission("realm", Config(realm_doors="浮生 真我")).realm.select(panel(frame)).op == "stop"
    c = Config()
    c.vita_preset()
    m = Mission("realm", c)
    assert m.team.style == "千星开环"
    assert m.realm.select(f).tag == "er_pick_3"


@pytest.mark.parametrize("raw", ["", "炎龙 真我", "真我 真我", "黄金 123"])
def test_priorities_no_regex(raw):
    with pytest.raises(ValueError):
        priorities(raw, doors=True)


@pytest.mark.parametrize(
    "risk",
    [
        "确认购买",
        "是否消耗挑战书",
        "失败后是否复活",
        "挑战失败",
        "消耗20体力",
        "放弃并结算",
        "重新挑战本层",
        "重置挑战",
        "确认退出",
        "请输入验证码",
    ],
)
def test_realm_never_buys_or_abandons(frame, risk):
    for code in ("realm", "realm_reward"):
        m = Mission(code, Config(realm_mode=REALM_MODES[2], realm_expected="孑遗千星"))
        f = frame(
            ("选择刻印", 1140, 675),
            ("请选择英桀的刻印", 630, 142),
            ("深层序列", 855, 104),
            ("支援角色", 820, 366),
            ("孑遗千星", 204, 541),
            ("开战", 1108, 657),
            (risk, 752, 403),
        )
        assert m.decide(f).op == "stop"


def test_lobby_navigation_and_weekly_never_starts(frame, bridge_frame):
    m = Mission("realm_reward", Config())
    for f, tag in [
        (bridge_frame, "entry"),
        (frame(("挑战", 679, 119)), "er_tab"),
        (frame(("挑战", 679, 119), ("往世乐土", 795, 424)), "er_open"),
        (frame(("追忆之皿", 1185, 323), ("快速出击", 1190, 660), ("周奖励", 1178, 86)), "er_week"),
        (
            frame(("深层序列奖励", 598, 111), ("一键领取", 1137, 653), yellow=[(989, 616, 225, 74)]),
            "er_collect",
        ),
    ]:
        apply(m, f, tag)
    d = apply(m, frame(("深层序列奖励", 601, 108), ("已领取", 902, 634)), "finish")
    assert d.op == "return"
    assert m.decide(bridge_frame).op == "done"
    assert (
        Mission("realm_reward", Config()).decide(frame(("快速出击", 1176, 624), ("装甲强化", 1175, 236))).op
        == "wait"
    )
    assert (
        Mission("realm_reward", Config()).decide(frame(("当前挑战进度", 794, 133), ("继续挑战", 955, 521))).op
        == "stop"
    )


def test_resume_never_creates_or_overwrites(frame, bridge_frame):
    new = Mission("realm", Config(realm_mode=REALM_MODES[2], realm_expected="孑遗千星"))
    resume = Mission("realm", Config(realm_mode=REALM_MODES[1]))
    assert Mission("realm", Config()).decide(bridge_frame).tag == "entry"
    assert Mission("realm", Config(realm_mode="仅关内接管")).decide(bridge_frame).op == "wait"
    old = frame(("当前挑战进度", 781, 197), ("继续挑战", 989, 528), ("直接结算", 723, 532))
    assert new.decide(old).op == "stop"
    d = resume.decide(old)
    assert d.tag == "er_continue" and d.point == (989, 528)
    deep = frame(("深层序列", 956, 142), ("普通战斗", 1127, 589), ("减负战斗", 882, 588))
    assert resume.decide(deep).op == "stop"
    assert new.decide(deep).tag == "er_normal"

    def ready(role):
        return frame(("深层序列", 959, 157), ("支援角色", 839, 317), (role, 222, 519), ("开战", 1154, 653))

    assert new.decide(ready("其他角色")).op == "wait"
    assert new.decide(ready("孑遗千星")).tag == "er_start"
    assert resume.decide(ready("孑遗千星")).op == "stop"


def test_portal_order_and_step(frame, monkeypatch):
    m = Mission("realm", Config())
    f = frame(
        ("6/17", 187, 47),
        ("请选择下一层传送锚点", 660, 108),
        ("黄金", 317, 173),
        ("浮生", 655, 174),
        ("真我", 901, 181),
    )
    apply(m, f, "er_floor_6")
    assert m.decide(f).point == (901, 181)
    field = frame(("6/17", 187, 47), icons=[("pause", 39, 37)])
    doors = [
        Door("商店", 590, 266, 120, 156, 0.95),
        Door("浮生", 882, 271, 71, 157, 0.9),
        Door("黄金", 338, 273, 60, 118, 0.92),
    ]
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    d = apply(m, field, "er_walk")
    assert d.point[1] > 0 and d.proof == "浮生"

    def gate(kind):
        return frame(
            ("6/17", 188, 47), (kind + "的刻印", 183, 317), ("前往", 1143, 444), icons=[("pause", 39, 37)]
        )

    assert m.decide(gate("黄金")).op == "wait"
    assert m.decide(gate("商店")).op == "stop"
    apply(m, gate("浮生"), "er_enter")
    assert m.decide(gate("浮生")).op == "wait"
    apply(m, frame(("7/17", 186, 47), icons=[("pause", 39, 37)]), "er_floor_7")
    assert not m.realm.locked
    doors.append(Door("敌方血条", 500, 185, 75, 27, 0.84))
    hud = frame(("7/17", 189, 47), icons=[("pause", 39, 37)])
    assert m.decide(hud).op == "battle"


def test_vita_cycle_and_hud(frame):
    c = Config()
    c.vita_preset()
    style = Mission("realm", c).team
    style.approach = False
    seq = Rotation(style)
    assert [seq.next(HUD(True, ring=True), t).key for t in range(5)] == [
        "first",
        "second",
        "support",
        "ring",
        "ultimate",
    ]
    assert seq.next(HUD(True, mech=True, ring=True), 10).key == "attack"
    assert seq.next(HUD(True, gauge=True), 15).hold == 940
    assert seq.next(HUD(True, charging=True), 18).key == "weapon"
    f = frame(icons=[("pause", 31, 23), ("dodge_hud", 991, 470), ("vita_mech", 484, 614)])
    assert HudReader().scan(f, 10).mech
    assert Mission("assist", c).team.style != "千星开环"


def test_predictions_nms_and_missing():
    raw = np.zeros((1, 29, 8400), np.float32)
    for i, (label, x, score) in enumerate(
        [(2, 350, 0.96), (2, 353, 0.85), (6, 155, 0.4), (19, 65, 0.8), (10, 576, 0.87)]
    ):
        raw[0, :4, i] = [x, 270, 40, 63]
        raw[0, 4 + label, i] = score
    hits = decode(raw)
    assert len(hits) == 3
    best = target(hits, ["真我", "黄金"])
    assert (best.x, best.y) == (700, 260) and best.kind == "真我"
    assert steer(best)[1] > 0
    assert target(hits, ["浮生"]) is None
    assert target(hits, ["真我", "黄金"], "黄金").kind == "黄金"
    assert target([*hits, Door("敌方血条", 636, 55, 368, 33, 0.92)], ["真我"]) is None
    assert target([], ["黄金"]) is None
    with pytest.raises(ValueError):
        decode(raw[:, :, :10])


def test_realm_result_requires_real_run(frame):
    f = frame(("挑战结束", 572, 146), ("最终得分", 827, 295))
    m = Mission("realm", Config())
    assert m.decide(f).op == "wait"
    m.commit(Step("mark", "第17层", tag="er_floor_17"))
    assert m.decide(f).op == "done"
    assert m.decide(frame(("挑战成功", 645, 213), ("本层成绩", 714, 478))).op != "done"
