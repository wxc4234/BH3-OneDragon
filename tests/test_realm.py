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
def test_realm_rejects_unrelated_purchases_and_abandonment(frame, risk):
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
    assert new.decide(deep).tag == "er_lite"

    def ready(role):
        return frame(("深层序列", 959, 157), ("支援角色", 839, 317), (role, 222, 519), ("开战", 1154, 653))

    assert new.decide(ready("其他角色")).op == "wait"
    assert new.decide(ready("孑遗千星")).tag == "er_start"
    assert resume.decide(ready("孑遗千星")).op == "stop"


def test_portal_order_and_step(frame, monkeypatch):
    m = Mission("realm", Config(realm_shop=False))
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
    assert [seq.next(HUD(True, ring=True), t).key for t in range(3)] == ["first", "second", "ring"]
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
    assert target(hits, ["真我", "黄金"]).kind == "商店"
    best = target(hits, ["真我", "黄金"], shop=False)
    assert (best.x, best.y) == (700, 260) and best.kind == "真我"
    assert steer(best)[1] > 0
    assert target(hits, ["浮生"], shop=False) is None
    assert target(hits, ["真我", "黄金"], "黄金", shop=False).kind == "黄金"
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


def core_panel(frame, *, row=1, title="黄金的咏叹", detail="每累计回复100点能量"):
    page = frame(
        ("第7层-挑战奖励层", 260, 61),
        ("「黄金」的刻印", 632, 111),
        ("解锁核心刻印", 706, 153),
        ("选择刻印", 1127, 668),
        (title, 704, 211),
        (detail, 891, 241),
        ("提高元素穿透", 896, 346),
        ("黄金的余音", 700, 417),
        ("消耗能量时储存能量", 872, 447),
        ("全伤害提高", 877, 504),
        yellow=[(1011, 646, 231, 49)],
    )
    if row:
        for y in (184, 373) if row == 1 else (389, 550):
            page.img[y : y + 2, 525:1214] = (132, 206, 248)
    return page


def test_pc_core_two_rows_and_highlight_recovery(frame):
    m = Mission("realm", Config())
    page = core_panel(frame)
    options = cards(page)
    assert [c.title for c in options] == ["黄金的咏叹", "黄金的余音"]
    assert options[0].highlighted and not options[1].highlighted
    apply(m, page, "er_floor_7")
    step = apply(m, page, "er_pick_1")
    assert step.op == "mark" and step.point is None
    assert m.decide(core_panel(frame, row=2)).op == "wait"
    assert m.decide(core_panel(frame, row=0)).op == "wait"
    assert m.decide(core_panel(frame, title="黄金的全新刻印")).op == "wait"
    assert m.decide(core_panel(frame, detail="每累计恢复能量")).tag == "er_confirm"


def test_core_second_card_includes_its_entire_description(frame):
    m = Mission("realm", Config(realm_signs="全伤害提高"))
    page = core_panel(frame)
    apply(m, page, "er_floor_7")
    d = apply(m, page, "er_pick_2")
    assert d.point[0] < 622 and 390 < d.point[1] < 550
    assert m.decide(page).op == "wait"
    apply(m, core_panel(frame, row=2), "er_confirm")


def test_select_energy_over_defensive_golden_signet(frame):
    f = frame(
        ("飞鸟的宣叙", 702, 211),
        ("能量越多受到的全伤害越低", 901, 246),
        ("果林的宣叙", 706, 364),
        ("能量越低攻击时的能量回复效率越高", 900, 395),
        ("宝玉的宣叙", 708, 517),
        ("战斗中初始能量和能量上限提高50点", 891, 548),
    )
    assert choose_card(cards(f), ["受到的全伤害", "能量上限"], True).index == 3
    f.words.append(type(f.words[0])("敌人受到的全伤害提高", (681, 259, 218, 24)))
    assert choose_card(cards(f), ["受到的全伤害", "能量上限"], True).index == 1


def test_lite_no_number_uses_doors_only(frame, monkeypatch):
    p = frame(
        ("抵达层数-减负层", 172, 25), ("得分0", 90, 115), ("支援", 1160, 252), icons=[("pause", 28, 25)]
    )
    p.img[663:677, 376:820] = (243, 194, 62)
    m = Mission("realm", Config(realm_mode="仅关内接管"))
    assert identify(p) == "往世乐土 · 关内"
    doors = []
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    assert m.decide(p).op == "wait"
    doors.extend(
        [
            Door("天慧", 421, 267, 54, 54, 0.96),
            Door("救世", 613, 267, 49, 58, 0.93),
            Door("无限", 806, 267, 55, 56, 0.94),
        ]
    )
    d = apply(m, p, "er_walk")
    assert d.proof == "救世" and d.point[0] > 0 and d.point[1] == 0
    doors.append(Door("敌方血条", 511, 166, 111, 11, 0.92))
    assert m.decide(p).op == "wait"
    assert Mission("realm_open", Config()).decide(p).op == "done"


def test_charged_f_before_portals_is_not_an_attack(frame, monkeypatch):
    from bh3.realm_hud import RealmSkills

    def page(n):
        f = frame(
            ("抵达层数-减负层", 173, 26),
            ("得分0", 100, 115),
            (f"{n}/600", 1048, 494),
            ("150/150", 1033, 644),
            ("L", 1034, 663),
            ("F", 1049, 569),
            icons=[("pause", 26, 22)],
        )
        f.img[663:677, 376:820] = (243, 194, 62)
        f.img[500:555, 1028:1064] = (54, 181, 254)
        f.img[515:540, 1032:1051] = 255
        return f

    c = Config(realm_mode="仅关内接管")
    m = Mission("realm", c)
    log = []
    s = RealmSkills(c.keys)
    doors = [Door("救世", 613, 267, 50, 55, 0.95)]
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    assert m.decide(page(599)).tag == "er_f"
    assert Mission("realm", Config(realm_walk=False)).decide(page(600)).tag == "er_f"
    d = apply(m, page(600), "er_f")
    assert d.op == "key" and d.proof == "F:gate"
    s.note_press(600)
    assert m.decide(page(600)).op == "wait"
    assert m.decide(page(5)).op == "wait"
    doors.append(Door("真我", 820, 268, 52, 57, 0.9))
    move = apply(m, page(2), "er_walk")
    assert move.proof == "真我" and move.point[1] > 0
    s.observe(page(5), 4, fighting=False, log=log.append)
    assert s.spent == 1 and s.keys["ring"] == "L" and c.keys["ring"] == "F"
    assert not s.ring
    s.observe(page(600), 7, fighting=True, log=log.append)
    assert s.ring and s.attempts == 1
    dark = page(600)
    dark.img[500:556, 1028:1064] = 0
    apply(m, dark, "er_f_reset")
    assert m.decide(page(200)).tag == "er_f"
    battle = page(10)
    battle.words[0] = type(battle.words[0])("8/17", (141, 23, 67, 27))
    doors[:] = [Door("敌方血条", 620, 155, 143, 20, 0.88)]
    apply(m, battle, "er_floor_8")
    assert apply(m, battle, "er_f").proof == "F:field"
    assert m.decide(battle).op == "battle"


def test_too_close_to_left_and_right_gates(frame, monkeypatch):
    p = frame(("抵达层数-减负层", 173, 26), ("得分0", 100, 115), icons=[("pause", 26, 22)])
    p.img[663:677, 376:820] = (243, 194, 62)
    m = Mission("realm", Config(realm_mode="仅关内接管"))
    doors = []
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    for x in (0, 1045):
        assert m.decide(p).op == "wait"
        p.img[132:345, x : x + 211] = (103, 26, 108)
        p.img[156:288, x + 59 : x + 142] = 255
    assert Mission("realm", Config(realm_walk=False)).decide(p).op == "wait"
    assert apply(m, p, "er_retreat").point == (-205, 0)
    doors.append(Door("救世", 840, 280, 124, 124, 0.91))
    assert m.decide(p).op == "wait"
    doors.append(Door("真我", 359, 281, 128, 126, 0.94))
    assert apply(m, p, "er_walk").point == (0, -104)
    assert steer(Door("真我", 626, 285, 126, 121, 0.94)) == (93, 0)
    doors.clear()
    apply(m, p, "er_retreat")
    apply(m, p, "er_retreat")
    assert m.decide(p).op == "stop"


def test_paused_battle_can_only_resume_once_on_initial_takeover(frame):
    from bh3.realm_hud import pause_button, pause_colors

    def panel(*words):
        p = frame(
            ("往世乐土", 106, 149),
            ("战况报告", 91, 223),
            ("放弃并结算", 428, 665),
            ("放弃战斗", 772, 665),
            ("继续战斗", 1116, 665),
            ("确认/下一步/下一句", 559, 706),
            *words,
            yellow=[(937, 634, 315, 60)],
        )
        p.img[634:694, 251:911] = (110, 132, 255)
        return p

    p = panel()
    assert pause_colors(p)
    assert pause_button(p)
    m = Mission("realm", Config(realm_mode="仅关内接管"))
    assert m.decide(p).op == "stop"
    m.realm.start_paused = True
    assert m.decide(panel(("确认放弃", 611, 316))).op == "stop"
    step = apply(m, p, "er_unpause")
    assert step.point == (1116, 665)
    assert m.decide(p).op == "stop"
    assert not HudReader().scan(p, 4).live
    assert not pause_button(panel(("是否重试", 595, 300)))
    p.img[634:694, 937:1252] = 0
    assert not pause_button(p)


def test_mech_only_j_until_normal_hud_returns_twice(frame):
    from bh3.realm_hud import RealmSkills

    conf = Config()
    skills = RealmSkills(conf.keys)
    skills.keys["ring"] = "L"
    skills.ring = True
    rot = Rotation(Mission("realm", conf).team)
    rot.approached = True

    class Sink:
        def __init__(self):
            self.down = []

        def key(self, k, down):
            if down:
                self.down.append(k)

        def release(self):
            pass

    log = []
    sink = Sink()
    for i in range(120):
        skills.tick(rot, HUD(True, threat=skills.mech, ultimate=True), i * 0.025, sink, log.append)
    assert sink.down[:3] == ["1", "2", "L"]
    assert set(sink.down[3:]) == {"J"} and skills.mech_actions > 12
    f = frame(("E", 1119, 627), ("J", 1202, 700))
    skills.observe_mech(f, HUD(True), log.append, slow=True)
    assert skills.mech
    skills.observe_mech(f, HUD(True), log.append, slow=True)
    assert not skills.mech
    skills.tick(rot, HUD(False), 4, sink, log.append)
    assert not rot.held


def test_normal_glow_does_not_suppress_skills(frame):
    import cv2

    from bh3.realm_hud import RealmSkills, mech_attack

    f = frame(("J", 1203, 700), ("E", 1119, 627), ("L", 1033, 663), ("150/150", 1031, 644))
    cv2.circle(f.img, (1150, 614), 52, (255, 234, 26), 7)
    cv2.circle(f.img, (1150, 614), 20, (255, 255, 255), -1)
    assert mech_attack(f)
    m = Mission("realm", Config())
    skills = RealmSkills(m.conf.keys)
    log = []
    skills.observe(f, 0, fighting=True, log=log.append)
    skills.observe_mech(f, HUD(True, mech=True), log.append, slow=True)
    assert not skills.mech and skills.ring
    f.words.clear()
    from bh3.vision import Hit

    f.words.append(Hit("J", (1141, 666, 17, 12)))
    skills.observe_mech(f, HUD(True), log.append, slow=True)
    assert skills.mech and skills.saw_mech
    assert Rotation(m.team).next(HUD(True, mech=True, threat=True, ultimate=True), 10).key == "attack"


def hp_frame(frame, width):
    f = frame()
    f.img[663:676, 366 : 366 + width] = (249, 207, 61)
    for x in (524, 685):
        f.img[663:676, x : x + 3] = (240, 240, 240)
    return f


def test_realm_dodge_evidence_and_latch(frame):
    from bh3.realm_hud import DodgeWatch, health_width

    full = hp_frame(frame, 480)
    cut = hp_frame(frame, 373)
    assert health_width(full) == 480
    assert health_width(cut) == 373
    watch = DodgeWatch()
    assert not watch.sample(full, 0)
    assert not watch.sample(hp_frame(frame, 478), 0.02)
    assert watch.sample(cut, 0.1) == "生命下降"
    assert watch.sample(cut, 0.2) == "生命下降"
    assert not watch.sample(cut, 0.8)
    assert not watch.sample(full, 0.9)
    flash = hp_frame(frame, 480)
    flash.img[241:462, 380:481] = (255, 184, 87)
    flash.img[321:443, 521:611] = 255
    assert watch.sample(flash, 1.0) == "近身蓝白冲击"
    watch.clear()
    assert not watch.sample(flash, 1.1)
    assert watch.sample(flash, 1.2, red=True) == "红色预警"
    assert not watch.sample(cut, 4.0)


@pytest.mark.parametrize(
    "enabled,enemy,mech,expected",
    [
        (True, True, False, True),
        (False, True, False, False),
        (True, False, False, False),
        (True, True, True, False),
    ],
)
def test_realm_dodge_interrupts_charge_only_in_normal_combat(frame, enabled, enemy, mech, expected):
    from bh3.battle import Beat
    from bh3.realm_hud import RealmSkills

    class Sink:
        def __init__(self):
            self.keys = []

        def key(self, k, down):
            self.keys.append((k, down))

        def release(self):
            pass

    c = Config()
    skills = RealmSkills(c.keys)
    rot = Rotation(Mission("realm", c).team)
    rot.team.auto_dodge = enabled
    rot.held = Beat("weapon", 940, 180)
    rot.release_at = 2
    rot.confirmed = 2
    skills.enemy_until = 3 if enemy else 0
    skills.mech = mech
    log = []
    sink = Sink()
    for t, w in [(1, 405), (1.03, 340), (1.08, 310), (1.16, 310)]:
        skills.tick(rot, HUD(True), t, sink, log.append, frame=hp_frame(frame, w))
    assert skills.dodges == int(expected)
    if expected:
        assert sink.keys == [("E", False), ("K", True), ("K", False)]
        assert "生命下降" in log[0]
    else:
        assert sink.keys == []


def test_turn_only_on_confirmed_clear_even_with_frozen_timer(frame, monkeypatch):
    from bh3.realm_hud import travel_hud

    p = frame(
        ("抵达层数-8/17", 153, 23),
        ("得分7000", 115, 114),
        ("01:05", 615, 126),
        ("3/3", 1120, 615),
        icons=[("pause", 27, 27), ("attack_off", 1167, 615)],
    )
    p.img[663:676, 366:668] = (249, 207, 61)
    assert travel_hud(p)
    doors = []
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    m = Mission("realm", Config(realm_mode="仅关内接管", realm_shop=False))
    apply(m, p, "er_floor_8")
    assert apply(m, p, "er_look_left").point == (-210, 0)
    doors.append(Door("敌方血条", 600, 73, 210, 16, 0.92))
    assert m.decide(p).op == "wait"
    doors[:] = [Door("浮生", 938, 227, 40, 46, 0.93)]
    d = apply(m, p, "er_survey_right")
    assert 22 < d.point[0] < 140 and not m.realm.locked
    doors[:] = [Door("浮生", 639, 214, 45, 50, 0.94)]
    assert apply(m, p, "er_centre_back").point[0] < 0
    apply(m, p, "er_compare")
    assert m.realm.locked == "浮生"
    assert apply(m, p, "er_walk").point[0] > 0
    doors.clear()
    m.realm.turns = 12
    assert m.decide(p).op == "stop"
    m.realm.turns = 0
    m.realm.c.realm_walk = False
    assert m.decide(p).op == "stop"
    m.realm.c.realm_walk = True
    monkeypatch.setattr("bh3.realm.model", lambda: None)
    assert m.decide(p).op == "wait"
    p.words.pop()
    assert not travel_hud(p)
    assert m.decide(p).op == "wait"


def test_camera_drag_releases_alt_even_on_stop(frame, monkeypatch):
    from bh3.doors import camera_changed, landscape
    from bh3.windows import Controls, Interrupted

    f = frame()
    scene = landscape(f)
    f.img[0:120, :] = 255
    assert not camera_changed(scene, f)
    f.img[155:335, 180:450] = 201
    assert camera_changed(scene, f)

    class Window:
        def check(self, bounds, *, grid):
            assert grid

    c = Controls(Window(), None, lambda: None)
    calls = []
    monkeypatch.setattr(c, "key", lambda key, down: calls.append((key, down)))
    monkeypatch.setattr(c, "wait", lambda n: None)
    monkeypatch.setattr(c, "release", lambda: calls.append("released"))

    def abort(start, hold, end):
        assert start == (640, 378) and end == (430, 378)
        raise Interrupted("stop")

    monkeypatch.setattr(c, "click", abort)
    with pytest.raises(Interrupted, match="stop"):
        c.turn_view(-210)
    assert calls == ["released"]
    calls.clear()
    with pytest.raises(Interrupted, match="stop"):
        c.turn_view(-210, unlock=True)
    assert calls == [("LALT", True), "released"]
    with pytest.raises(Interrupted):
        c.turn_view(300)
    assert len(calls) == 2


def test_portal_boss_subtitle_does_not_hide_special_signet(frame, monkeypatch):
    p = frame(
        ("抵达层数-减负层", 176, 25),
        ("得分0", 100, 113),
        ("下一层将与首领敌人作战", 160, 326),
        ("获得「真我」的刻印", 173, 349),
        ("前往", 750, 300),
        icons=[("pause", 27, 27)],
    )
    p.img[663:676, 366:668] = (249, 207, 61)
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    m = Mission("realm", Config())
    m.realm.locked = "真我"
    assert m.decide(p).proof == "真我"
    m.realm.locked = "浮生"
    assert m.decide(p).op == "wait"


def test_signet_header_can_appear_after_selection_with_same_title_and_border(frame):
    m = Mission("realm", Config())
    no_family = panel(frame, family="")
    apply(m, no_family, "er_floor_6")
    apply(m, no_family, "er_pick_3")
    after = panel(frame, family="黄金", lit=True)
    assert m.decide(after).op == "wait"
    for y in (487, 621):
        after.img[y : y + 2, 525:1214] = (132, 206, 248)
    assert m.decide(after).tag == "er_confirm"
    after.words[-3] = type(after.words[0])("另一张刻印", (700, 515, 100, 20))
    assert m.decide(after).op == "wait"


def test_white_disabled_dodge_compensates_for_occluded_attack(frame):
    import cv2

    from bh3.realm_hud import disabled_dodge, travel_hud

    f = frame(("抵达层数-10/17", 157, 22), ("3/3", 1118, 615), icons=[("pause", 27, 26)])
    f.img[663:677, 376:820] = (243, 194, 62)
    assert not travel_hud(f)
    cv2.circle(f.img, (1119, 671), 22, (253, 253, 251), 5)
    assert not disabled_dodge(f)
    cv2.line(f.img, (1103, 687), (1135, 655), (253, 253, 251), 5)
    assert disabled_dodge(f) and travel_hud(f)
    f.words.pop()
    assert not travel_hud(f)
    f.img[641:701, 1089:1149] = 255
    assert not disabled_dodge(f)


def test_clipped_gate_directs_camera_towards_visible_side(frame):
    from bh3.doors import clipped_side

    f = frame()
    assert clipped_side(f) == 0
    for start in (1180, 0):
        f.img[128:345, start : start + 100] = (111, 33, 66)
        f.img[166:244, start + 46 : start + 80] = 255
        assert clipped_side(f) == (1 if start else 0)


def test_return_to_platform_before_scanning_even_without_gates(frame, monkeypatch):
    from bh3.realm_arena import platform
    from bh3.realm_hud import travel_hud

    def ground(left, right, floor):
        f = frame(
            (f"抵达层数-{floor}/17", 158, 24),
            ("得分9000", 104, 118),
            ("3/3", 1119, 610),
            icons=[("pause", 27, 27), ("attack_off", 1167, 615)],
        )
        f.img[272:560, 40:1120] = (169, 214, 93)
        f.img[left:560, 40:570] = (99, 104, 45)
        f.img[right:560, 710:1120] = (99, 104, 45)
        f.img[663:676, 366:809] = (249, 207, 61)
        return f

    m = Mission("realm", Config())
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    doors = []
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    edge = ground(332, 560, 11)
    assert travel_hud(edge) and platform(edge).offset < -120
    apply(m, edge, "er_floor_11")
    move = apply(m, edge, "er_ground")
    assert move.point[0] < 0 and move.point[1] < 0
    centered = ground(374, 382, 11)
    apply(m, centered, "er_centered")
    assert m.decide(centered).op == "look"
    assert m.decide(edge).tag != "er_ground"
    opposite = ground(550, 335, 12)
    doors.append(Door("商店", 606, 223, 83, 95, 0.96))
    apply(m, opposite, "er_floor_12")
    assert apply(m, opposite, "er_ground").point[1] > 0
    apply(m, ground(360, 375, 12), "er_centered")
    assert m.decide(ground(360, 375, 12)).proof == "商店"
    # Without the portal counter a combat frame can never trigger this movement.
    opposite.words.pop()
    m = Mission("realm", Config())
    apply(m, opposite, "er_floor_12")
    assert m.decide(opposite).tag != "er_ground"


def test_undisclosed_portals_can_be_approached_after_f(frame, monkeypatch):
    m = Mission("realm", Config())
    f = frame(
        ("第11层", 159, 22),
        ("得分9000", 94, 116),
        ("3/3", 1119, 610),
        icons=[("pause", 27, 27), ("attack_off", 1167, 615)],
    )
    f.img[663:676, 366:809] = (249, 207, 61)
    apply(m, f, "er_floor_11")
    m.commit(Step("key", "F", tag="er_f", proof="F:gate"))
    gates = [Door("未展开", 612, 241, 42, 47, 0.95)]
    monkeypatch.setattr("bh3.realm.detect", lambda f: gates)
    assert apply(m, f, "er_walk").point[0] > 0 and m.realm.locked == "真我"
    gates.append(Door("商店", 690, 233, 55, 56, 0.89))
    # Leave the interaction zone before comparing the newly opened row.
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    apply(m, f, "er_centre_back")
    gates[0] = Door("真我", 475, 229, 51, 54, 0.94)
    gates[1] = Door("商店", 787, 230, 54, 57, 0.89)
    assert apply(m, f, "er_compare").proof == "商店" and not m.realm.special


def test_boss_timer_instruction_cannot_hide_a_real_failure(frame, monkeypatch):
    from bh3.realm import challenge_risk

    def page(*extra):
        return frame(
            ("第12层", 155, 26),
            ("02:25", 622, 130),
            ("请注意，超时会导致战斗失败", 632, 490),
            *extra,
            icons=[("pause", 27, 27)],
        )

    m = Mission("realm", Config())
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    good = page()
    apply(m, good, "er_floor_12")
    assert challenge_risk(good) is None and m.decide(good).op == "battle"
    for extra in ["战斗失败", "挑战失败", "放弃并结算", "确认复活", "是否复活", "重新挑战本层", "确认购买"]:
        assert m.decide(page((extra, 655, 331))).op == "stop"
    assert challenge_risk(frame(("超时会导致战斗失败", 632, 490)))
    assert m.decide(page(("超时会导致战斗失败，重新挑战本层", 632, 494))).op == "stop"


def blessing_page(frame, *titles, gold=0, footer=False):
    items = [("「真我」的刻印", 642, 119), ("请选择英桀的刻印", 651, 154), ("选择刻印", 1117, 667)]
    for y, title, detail in titles:
        items += [(f"「{title}」的祝福+", 754, y), ("专属", 1210, y), (detail, 901, y + 35)]
    if footer:
        items.append(("「萌愿」的祝福+", 712, 632))
    f = frame(*items)
    if gold:
        f.img[645:694, 1014:1244] = (136, 206, 251)
        for y in (gold - 28, 585):
            f.img[y : y + 2, 510:1240] = (131, 204, 250)
    return f


def test_scroll_long_blessings_then_return_to_best_card(frame):
    m = Mission("realm", Config())
    top = blessing_page(frame, (211, "千星", "星环爆发期间造成的伤害提高"), gold=211, footer=True)
    assert len(cards(top)) == 1 and cards(top)[0].highlighted and cards(top)[0].index == 1
    bottom = blessing_page(frame, (255, "萌愿", "武器技强化"), (431, "闪耀", "必杀技强化"))
    first = apply(m, top, "er_bless_down")
    assert first.point[1] > first.end[1] and len(m.realm.blessings.scores) == 1
    apply(m, bottom, "er_bless_down")
    d = apply(m, bottom, "er_bless_rank")
    assert "3 张" in d.note and "星环爆发" in d.note
    seek = apply(m, bottom, "er_bless_seek")
    assert seek.end[1] > seek.point[1]
    assert apply(m, top, "er_pick_1").op == "mark"
    assert m.decide(bottom).op == "wait"
    assert m.decide(blessing_page(frame, (211, "千星", "星环爆发期间造成的伤害提高"))).op == "wait"
    apply(m, top, "er_confirm")
    assert not m.realm.blessings.active and m.decide(top).op == "wait"


def test_best_blessing_can_be_below_fold_and_needs_unique_frame(frame):
    m = Mission("realm", Config())
    top = blessing_page(frame, (211, "千星", "武器技增强"), gold=211, footer=True)
    bottom = blessing_page(frame, (255, "萌愿", "星环爆发"), (431, "深空", "攻击提高"))
    apply(m, top, "er_bless_down")
    apply(m, bottom, "er_bless_down")
    assert "选第 2 项" in apply(m, bottom, "er_bless_rank").note
    pick = apply(m, bottom, "er_pick_2")
    assert pick.point == (576, 285)
    assert m.decide(bottom).op == "wait"
    selected = blessing_page(frame, (255, "萌愿", "星环爆发"), gold=255)
    apply(m, selected, "er_confirm")


def test_blessing_scan_does_not_accept_a_truncated_first_page_or_an_extra_prompt(frame):
    page = blessing_page(frame, (211, "千星", "武器技"), gold=211, footer=True)
    m = Mission("realm", Config())
    apply(m, page, "er_bless_down")
    assert m.decide(page).op == "stop"
    page.words.append(type(page.words[0])("是否购买", (601, 363, 71, 34)))
    assert m.decide(page).op == "stop"
    assert not m.realm.pending


def test_three_seen_before_moving_cannot_become_a_two_gate_comparison(monkeypatch, frame):
    from bh3.realm_view import Overview

    monkeypatch.setattr("bh3.realm_view.portal_shapes", lambda f: [])
    o = Overview()
    o.commit(Step("walk", "朝场地中间移动", (-265, 150), tag="er_ground", proof="3"))
    two = [Door("戒律", 497, 270, 51, 51, 0.91), Door("无限", 742, 270, 51, 51, 0.88)]
    assert o.plan(frame(), two, ["黄金", "戒律", "无限"], False, False).op == "look"
    o.turns = 5
    assert o.plan(frame(), two, ["黄金", "戒律", "无限"], False, False).op == "wait"
    assert (
        o.plan(
            frame(), two + [Door("黄金", 605, 270, 49, 51, 0.84)], ["黄金", "戒律", "无限"], False, False
        ).proof
        == "黄金"
    )


def test_reverse_strafe_damps_when_crossing_target(frame, monkeypatch):
    m = Mission("realm", Config())
    p = frame(("抵达层数-减负层", 173, 26), ("得分0", 100, 115), icons=[("pause", 26, 22)])
    p.img[663:677, 376:820] = (243, 194, 62)
    doors = [Door("浮生", 555, 264, 64, 76, 0.95)]
    monkeypatch.setattr("bh3.realm.detect", lambda f: doors)
    a = apply(m, p, "er_walk")
    assert a.point[0] == 0 and a.point[1] < 0
    doors[0] = Door("浮生", 714, 264, 63, 77, 0.94)
    b = apply(m, p, "er_walk")
    assert b.point[0] > 0 and 0 < b.point[1] < abs(a.point[1])
    doors[0] = Door("浮生", 641, 266, 110, 115, 0.93)
    assert apply(m, p, "er_walk").settle >= 0.3


def test_walk_out_of_chest_on_violet_platform_before_any_camera_pan(frame, monkeypatch):
    from bh3.realm_arena import violet_platform

    m = Mission("realm", Config())
    f = frame(
        ("抵达层数-15/17", 153, 24),
        ("得分15000", 104, 118),
        ("3/3", 1119, 610),
        icons=[("pause", 27, 27), ("attack_off", 1167, 615)],
    )
    f.img[663:677, 376:820] = (243, 194, 62)
    f.img[305:563, 20:1245] = (100, 63, 94)
    f.img[384:394, 35:1230] = (220, 149, 248)
    f.img[200:550, 675:930] = (31, 154, 207)
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    apply(m, f, "er_floor_15")
    assert violet_platform(f).chest > 300
    d = apply(m, f, "er_ground")
    assert d.point[0] > 0 and "宝箱" in d.note
    assert not m.realm.locked and not m.realm.turns
    f.img[200:563] = 0
    f.img[340:563, 20:1245] = (100, 63, 94)
    f.img[418:428, 35:1230] = (220, 149, 248)
    assert m.decide(f).op == "look"
    assert violet_platform(frame()) is None


def test_violet_ground_avoids_open_edge_and_limits_motion():
    from bh3.realm_arena import VioletPlatform, violet_step

    for view, sign in [(VioletPlatform(303, 409, 0, 92, 35), -1), (VioletPlatform(415, 310, 0, 32, 86), 1)]:
        step = violet_step(view, 0, visible=False, near=False)
        assert step.op == "walk" and step.point[1] * sign > 0
        assert violet_step(view, 3, visible=False, near=False) is None


def test_occluded_refresh_count_requires_arrows_and_both_disabled_buttons(frame):
    import cv2

    from bh3.realm_hud import refresh_arrows, travel_hud

    f = frame(("抵达层数-15/17", 157, 22), icons=[("pause", 27, 26), ("attack_off", 1167, 615)])
    f.img[663:677, 376:820] = (243, 194, 62)
    cv2.circle(f.img, (1119, 580), 14, (253, 253, 251), 4)
    assert refresh_arrows(f) and not travel_hud(f)
    cv2.circle(f.img, (1119, 671), 22, (253, 253, 251), 5)
    cv2.line(f.img, (1103, 687), (1135, 655), (253, 253, 251), 5)
    assert travel_hud(f)
    f.img[560:601, 1099:1140] = 255
    assert not travel_hud(f)


def test_support_portrait_never_steers_camera(frame):
    from bh3.doors import portal_shapes

    f = frame()
    f.img[222:318, 1168:1232] = (111, 33, 66)
    f.img[248:307, 1188:1212] = 255
    assert not portal_shapes(f)
    f.img[222:318, 117:187] = (111, 33, 66)
    f.img[248:307, 136:160] = 255
    assert portal_shapes(f) == [(148, 24, 59)]


def test_orbit_walks_in_one_direction_stops_on_gates_and_resets_next_floor(frame, monkeypatch):
    m = Mission("realm", Config())
    hits = []
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.detect", lambda f: hits)
    f = frame(("第15层", 151, 22), icons=[("pause", 26, 27)])
    apply(m, f, "er_floor_15")
    for _ in range(2):
        apply(m, f, "er_look_left")
    for _ in range(3):
        move = apply(m, f, "er_orbit_step")
        assert move.point[1] > 300 and not m.realm.locked
        assert apply(m, f, "er_orbit_turn").point[0] < 0
    apply(m, f, "er_orbit_step")
    hits[:] = [
        Door("空梦", 333, 266, 91, 97, 0.97),
        Door("旭光", 938, 269, 67, 80, 0.96),
        Door("真我", 666, 269, 80, 83, 0.94),
    ]
    assert apply(m, f, "er_compare").proof == "真我"
    assert apply(m, f, "er_walk").point[0] > 0
    apply(m, frame(("第16层", 151, 22), icons=[("pause", 26, 27)]), "er_floor_16")
    assert m.realm.overview.orbit_steps == 0


def test_orbit_limit_and_ignore_missing_hud(monkeypatch, frame):
    from bh3.realm_view import ORBIT_SEGMENTS

    m = Mission("realm", Config())
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    f = frame(("第15层", 151, 22), icons=[("pause", 26, 27)])
    apply(m, f, "er_floor_15")
    m.realm.turns = 2
    for _ in range(ORBIT_SEGMENTS):
        apply(m, f, "er_orbit_step")
        apply(m, f, "er_orbit_turn")
    assert m.decide(f).op == "stop"
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: False)
    assert m.decide(f).op == "wait"
    assert m.decide(frame(("是否复活", 625, 314))).op == "stop"


def test_zoom_gates_deduplicates_and_maps_overlap_without_overriding_base(frame, monkeypatch):
    from bh3.doors import zoom_gates

    base = [Door("浮生", 498, 264, 42, 45, 0.86)]
    calls = iter(
        [
            [
                Door("旭光", 830, 350, 65, 68, 0.91),
                Door("敌方血条", 500, 341, 81, 22, 0.96),
                Door("真我", 1080, 350, 65, 71, 0.84),
            ],
            [
                Door("真我", 227, 352, 65, 70, 0.91),
                Door("商店", 650, 351, 68, 72, 0.88),
                Door("无限", 1058, 350, 78, 89, 0.56),
            ],
            [],
        ]
    )
    monkeypatch.setattr("bh3.doors.infer", lambda session, img: next(calls))
    result = zoom_gates(None, frame(), base)
    assert [(d.kind, d.x) for d in result] == [("浮生", 498), ("真我", 648), ("商店", 902)]
    assert len(base) == 1 and result[1].h == 43 and result[1].y == 264


def test_visible_wall_demands_back_move_and_obstacle_interrupts_orbit(frame):
    from bh3.realm_arena import VioletPlatform, violet_step
    from bh3.realm_view import Overview

    move = violet_step(VioletPlatform(382, 448, 398, 74, 63), 0, visible=False, near=False)
    assert move.point[0] < -600 and move.point[1] < 0
    f = frame()
    f.img[112:508, 350:678] = (31, 164, 210)
    o = Overview(orbit_steps=3)
    for _ in range(2):
        d = o.centre(f)
        assert d.tag == "er_unblock" and d.point[0] > 600
        o.commit(d)
    assert o.centre(f) is None


def test_boss_duel_anchor_after_shop_and_on_takeover(frame, monkeypatch):
    from bh3.realm import boss_anchor

    hits = []
    monkeypatch.setattr("bh3.realm.detect", lambda f: hits)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)

    def exit_frame(*extra, counter="抵达层数-16/17", anchor="启动传送锚点", go="前往"):
        return frame(
            (counter, 153, 23),
            (anchor, 102, 295),
            ("下一层将与首领敌人决战，请做好战", 185, 325),
            ("斗准备", 78, 348),
            (go, 745, 301),
            *extra,
            icons=[("pause", 26, 27)],
        )

    m = Mission("realm", Config())
    p = exit_frame()
    apply(m, p, "er_floor_16")
    assert boss_anchor(p)
    assert m.decide(p).tag == "er_enter" and m.decide(p).proof == "首领"
    # A reward family in the same caption takes priority over a boss subtitle.
    reward = exit_frame(("获得「真我」的刻印", 160, 375))
    assert not boss_anchor(reward) and m.decide(reward).proof == "真我"
    for invalid in (
        exit_frame(("商店", 174, 385)),
        exit_frame(anchor=""),
        exit_frame(go=""),
        exit_frame(("确认复活", 640, 360)),
    ):
        assert m.decide(invalid).tag != "er_enter"
    m.realm.c.realm_walk = False
    assert m.decide(p).op == "stop"
    m.realm.c.realm_walk = True
    hits.append(Door("敌方血条", 644, 176, 213, 15, 0.98))
    assert m.decide(p).tag != "er_enter"
    hits.clear()
    m.realm.locked = "浮生"
    assert m.decide(p).tag != "er_enter"
    m.realm.locked = "首领"
    m.realm.shop.done = True
    assert apply(m, p, "er_enter").proof == "首领"
    assert m.decide(p).op == "wait"


def test_fleeting_timer_during_ring_never_sends_input_or_masks_a_dialog(frame, monkeypatch):
    monkeypatch.setattr("bh3.realm.detect", lambda f: [])
    m = Mission("realm", Config(realm_mode="仅关内接管"))
    stage = frame(("抵达层数-17/17", 153, 23), ("02:29", 619, 126), icons=[("pause", 27, 27)])
    apply(m, stage, "er_floor_17")
    warning = ("请注意，超时会导致战斗失败", 633, 490)
    transient = frame(warning)
    # The clock can vanish while the ring activation animation is playing.
    assert m.decide(transient).op == "wait" and m.decide(transient).tag == "er_timer_check"
    assert m.decide(stage).op == "battle"
    for extra in ["战斗失败", "挑战失败", "放弃并结算", "确认复活", "重新挑战本层", "确认购买", "直接结算"]:
        assert m.decide(frame(warning, (extra, 655, 331))).op == "stop"
    for words in [(("挑战失败", 633, 489),), (("超时会导致战斗失败", 643, 314),)]:
        assert m.decide(frame(*words)).op == "stop"
    assert Mission("realm", Config()).decide(transient).op == "stop"


def test_final_row_never_switches_to_infinity_on_single_miss(frame, monkeypatch):
    hits = [
        Door("真我", 252, 290, 34, 40, 0.88),
        Door("无限", 398, 290, 36, 41, 0.92),
        Door("鏖灭", 541, 290, 38, 42, 0.9),
    ]
    monkeypatch.setattr("bh3.realm.detect", lambda f: hits)
    monkeypatch.setattr("bh3.realm.model", lambda: True)
    monkeypatch.setattr("bh3.realm.travel_hud", lambda f: True)

    def page(*words):
        return frame(("抵达层数-17/17", 153, 23), ("得分20000", 112, 117), *words, icons=[("pause", 27, 27)])

    m = Mission("realm", Config())
    f = page()
    apply(m, f, "er_floor_17")
    apply(m, f, "er_final_lock")
    assert apply(m, f, "er_final_aim").point[0] < 0
    hits[:] = [
        Door("无限", 750, 290, 37, 38, 0.94),
        Door("鏖灭", 894, 290, 40, 42, 0.95),
        Door("戒律", 1092, 290, 51, 50, 0.88),
    ]
    assert apply(m, f, "er_final_check").op == "mark"
    assert apply(m, f, "er_final_recover").point == (215, 0)
    hits.clear()
    assert abs(apply(m, f, "er_final_seek").point[0]) < 70
    hits.append(Door("真我", 644, 285, 54, 59, 0.96))
    assert apply(m, f, "er_final_walk").point[0] > 0
    hits.clear()
    assert m.decide(page(("前往", 744, 301), ("下一层将与梅比乌斯决战", 181, 324))).tag == "er_final_back"
    text = (("前往", 744, 301), ("启动传送锚点", 104, 292), ("与爱莉希雅决战", 172, 342))
    assert m.decide(page(*text, ("是否结算", 635, 345))).tag != "er_enter"
    assert apply(m, page(*text), "er_enter").proof == "真我"
    assert m.decide(page(*text)).op == "wait"


def test_zoom_small_centre_consensus_and_conflict(frame, monkeypatch):
    from bh3.doors import zoom_gates

    base = [Door("黄金", 640, 270, 40, 37, 0.72)]
    for partial in (True, False):
        crops = iter(
            [
                [Door("商店", 1067, 360, 68, 62, 0.88)],
                [],
                [] if partial else [Door("商店", 640, 320, 90, 84, 0.93)],
            ]
        )
        monkeypatch.setattr("bh3.doors.infer", lambda session, img, crops=crops: next(crops))
        (only,) = zoom_gates(None, frame(), base)
        assert only.disputed is partial
        assert only.kind == ("黄金" if partial else "商店")
    assert not base[0].disputed


def test_disputed_distant_shop_changes_scale_before_comparison(frame):
    from bh3.realm_view import Overview

    route = Overview(orbit_steps=3, orbit_turns=3, turns=4)
    uncertain = Door("黄金", 645, 270, 41, 37, 0.74, disputed=True)
    assert target([uncertain], ["黄金"]) is None
    d = route.plan(frame(), [uncertain], ["黄金"], False, False)
    assert d.tag == "er_centre_forward" and d.point[0] > 0
    route.commit(d)
    shop = Door("商店", 649, 280, 80, 78, 0.95)
    assert route.plan(frame(), [shop], ["黄金"], False, False).proof == "商店"
