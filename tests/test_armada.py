# SPDX-License-Identifier: LicenseRef-MITNC-1.0
import pytest

from bh3.config import ARMADA_FREE, TASKS, Config
from bh3.flow import Mission


@pytest.mark.parametrize("code", ARMADA_FREE)
def test_armada_entry(bridge_frame, frame, code):
    assert not TASKS[code].cost
    assert code in Config().enabled
    m = Mission(code, Config())
    d = m.decide(bridge_frame)
    assert d.tag == "entry" and "舰团" in d.note
    m.commit(d)
    hub = frame(("委托回收", 495, 661), ("舰团贡献", 840, 659), ("模拟作战室", 1127, 153))
    assert (
        m.decide(hub).point
        == {"armada_week": (840, 659), "armada_pool": (495, 661), "sim_reward": (1127, 153)}[code]
    )
    assert m.decide(frame(("申请加入", 650, 424), ("创建舰团", 651, 513))).tag == "unconfirmed"


def test_pool_never_submits_or_changes_preferences(frame):
    m = Mission("armada_pool", Config())
    f = frame(
        ("申请新委托", 173, 648),
        ("舰团奖池", 1170, 183),
        ("提交委托", 962, 656),
        yellow=[(820, 612, 235, 74)],
    )
    assert m.decide(f).tag == "pool"
    for label in ["保存选择", "查看上次分配", "已领取", "领取", "申请新委托", "提交委托", "一键申请"]:
        f = frame(("舰团奖池", 167, 133), (label, 920, 655), yellow=[(787, 623, 262, 74)])
        assert (m.decide(f).op == "click") == (label == "领取")
    assert m.decide(frame(("提交委托", 781, 564), ("放入舰团奖励池", 652, 539))).op == "wait"


def test_armada_week(frame):
    m = Mission("armada_week", Config())
    for name, op in [("armada_reward", "click"), ("armada_none", "return"), ("armada_taken", "return")]:
        f = frame(("舰团贡献进度", 215, 132), icons=[(name, 195, 180)])
        assert m.decide(f).op == op


def test_free_sim_never_reduces(frame):
    hub = frame(("模拟作战室", 171, 116), ("一键减负", 1132, 661), yellow=[(1050, 630, 161, 70)])
    assert Mission("sim_reward", Config()).decide(hub).op == "return"
    assert Mission("sim", Config()).decide(hub).tag == "sim_lite"
    loot = frame(("模拟作战室", 171, 116), ("领取奖励", 1132, 274), yellow=[(1050, 265, 161, 63)])
    assert Mission("sim_reward", Config()).decide(loot).tag == "sim_claim"


def test_commission_only_with_game_selection(frame, bridge_frame):
    m = Mission("commission", Config())
    assert "commission" not in Config().enabled
    for row, tag in [
        (bridge_frame, "entry"),
        (frame(("委托回收", 503, 650)), "commission"),
        (frame(("申请新委托0/8", 179, 650), ("剩余8/8", 1190, 663), yellow=[(53, 623, 245, 69)]), "request"),
        (frame(("一键申请", 1130, 145)), "apply"),
    ]:
        d = m.decide(row)
        assert d.tag == tag
        m.commit(d)

    def screen(n):
        return frame(
            ("申请新委托", 144, 652), ("提交", 962, 642), (f"{n}/8", 1190, 663), yellow=[(850, 625, 200, 66)]
        )

    for n in range(8, 0, -1):
        f = screen(n)
        d = m.decide(f)
        assert d.tag == f"submit_{n}"
        m.commit(d)
        assert m.decide(f).op == "wait"
        confirm = frame(("提交委托", 799, 567), yellow=[(719, 526, 187, 68)])
        check = m.decide(confirm)
        assert check.tag == f"verify_{n}"
        m.commit(check)
        assert m.decide(confirm).op == "wait"
        pool = m.decide(frame(("放入舰团奖励池", 643, 533)))
        assert pool.tag == f"pool_{n}"
        m.commit(pool)
        change = m.decide(screen(n - 1))
        assert change.tag == f"credited_{n}"
        m.commit(change)
    assert m.decide(screen(0)).op == "return"
    assert m.decide(screen(8)).op == "stop"


@pytest.mark.parametrize(
    "msg", ["快捷补全道具", "材料不足", "请选择材料", "保税仓库", "确认购买", "一键补齐"]
)
def test_no_refills_or_preferences(frame, msg):
    f = frame(
        ("申请新委托", 150, 655),
        ("一键提交", 937, 654),
        ("8/8", 1186, 660),
        (msg, 645, 374),
        yellow=[(857, 619, 186, 77)],
    )
    assert Mission("commission", Config()).decide(f).op == "stop"


def test_application_priority_and_first_only(frame):
    title = [
        ("委托申请次数:0/1", 184, 129),
        ("回收委托:进阶学习芯片", 303, 203),
        ("委托报酬", 871, 206),
        ("接受", 1124, 423),
    ]
    bright = [(1036, 242, 161, 57)]
    f = frame(*title, yellow=bright)
    assert Mission("commission", Config()).decide(f).tag == "unconfirmed"
    m = Mission("commission", Config(first_commission=True))
    assert m.decide(frame(*title, ("一键申请", 1140, 122), yellow=bright)).tag == "apply"
    assert m.decide(frame(*title)).op == "wait"
    d = m.decide(f)
    assert d.tag == "accept" and d.point[1] < 300
    m.commit(d)
    assert m.decide(f).op == "wait"
    for title in ["快捷补全道具", "购买道具", "快捷补全道具需要60水晶"]:
        g = frame((title, 650, 357), ("确定", 852, 548))
        assert m.decide(g).op == "stop"
        m.conf.refill = True
        assert m.decide(g).op == "stop"


def test_refill_view_only_for_verified_first_slot(frame):
    f = frame(
        ("回收委托", 133, 125),
        ("申请新委托1/1", 202, 649),
        ("今日剩余次数", 1198, 635),
        ("8/8", 1188, 669),
        ("提交", 944, 649),
        grey=[(832, 615, 210, 66)],
    )
    m = Mission("commission", Config(first_commission=True, refill=True))
    assert m.decide(f).op != "click"
    f.img[154:334, 51:70] = 255
    assert Mission("commission", Config()).decide(f).op != "click"
    step = m.decide(f)
    assert step.tag == "refill_8" and step.point == (123, 226)
    m.commit(step)
    assert m.decide(f).op == "wait"
    assert m.decide(frame(("快捷补全道具", 931, 456), ("消耗水晶", 566, 350))).op == "stop"


def quick_dialog(frame, amount="2", price="14000", currency=True):
    f = frame(
        ("快捷购买", 640, 128),
        ("崩坏碎片×1", 689, 210),
        ("舰长还差崩坏碎片×2在此处快捷补全道具", 809, 468),
        (amount, 478, 562),
        (price + "购买", 915, 565),
        ("最大", 644, 567),
        ("舰团奖池", 1204, 228),
        ("提交", 944, 648),
        icons=[("gold_coin", 804, 545)] if currency else [],
        yellow=[(724, 533, 341, 66), (600, 542, 87, 48)],
    )
    f.local_text = lambda *args, **kw: f.text("^" + amount + "$", (421, 527, 115, 77))
    return f


def test_coin_max_and_no_duplicate(frame):
    f = quick_dialog(frame)
    for code in TASKS:
        assert Mission(code, Config()).decide(f).op == "stop"
    m = Mission("commission", Config(first_commission=True, refill=True, refill_max=True))
    assert m.decide(f).op == "stop"
    m.hits["refill_8"] = 1
    d = m.decide(f)
    assert d.tag == "max_8" and d.point == (644, 567)
    m.commit(d)
    assert m.decide(f).op == "wait"
    purchase = m.decide(quick_dialog(frame, "99", "693000"))
    assert purchase.tag == "gold_8" and "693000" in purchase.note
    m.commit(purchase)
    assert m.decide(f).op == "wait"


@pytest.mark.parametrize("kw", [{"amount": "5"}, {"price": "20000"}, {"currency": False}])
def test_gold_strict(frame, kw):
    m = Mission("commission", Config(first_commission=True, refill=True))
    m.hits["refill_8"] = 1
    assert m.decide(quick_dialog(frame, **kw)).op == "stop"


def test_explicit_max_gold_mode(frame):
    f = quick_dialog(frame, "99", "693000")
    m = Mission("commission", Config(first_commission=True, refill=True, refill_max=True))
    m.hits["refill_8"] = 1
    m.commit(m.decide(quick_dialog(frame)))
    decision = m.decide(f)
    assert decision.tag == "gold_8" and "693000" in decision.note
    for qty, price in [("99", "69000"), ("88", "616000"), ("999", "6993000")]:
        assert m.decide(quick_dialog(frame, qty, price)).op == "stop"
    m.conf.refill_max = False
    assert m.decide(f).op == "stop"
