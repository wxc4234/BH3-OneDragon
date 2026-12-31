# SPDX-License-Identifier: LicenseRef-MITNC-1.0
import pytest

from bh3.config import TASKS, Config
from bh3.flow import Mission
from bh3.inspect import identify
from bh3.run import Gate, Interrupted


def test_login_claim(frame, bridge_frame):
    m = Mission("login", Config())
    assert m.decide(frame(("请扫码登录小米账号", 600, 400))).op == "login"
    assert m.decide(frame(("正在加载", 576, 562))).op == "wait"
    s = frame(
        ("十二月签到奖励", 670, 34),
        ("每日签到", 70, 95),
        ("领取", 765, 678),
        ("出击", 1130, 360),
        icons=[("bridge", 948, 386)],
        yellow=[(623, 643, 238, 59)],
    )
    assert identify(s) == "每日签到"
    assert m.decide(s).tag == "signin"
    m.commit(m.decide(s))
    assert m.decide(s).op == "wait"
    assert m.decide(bridge_frame).op == "done"


@pytest.mark.parametrize(
    "text",
    [
        "确认购买",
        "是否消耗60水晶",
        "请输入验证码",
        "装备将被锁定",
        "是否复活",
        "体力不足",
        "充值中心",
        "永久删除",
        "网络连接失败",
        "确认分解",
        "是否确认下载",
    ],
)
def test_no_click_on_risky_overlay(text, bridge_frame):
    from bh3.vision import Hit

    bridge_frame.words.append(Hit(text, (506, 264, 185, 46)))
    for code in TASKS:
        assert Mission(code, Config()).decide(bridge_frame).op in ("stop", "login")


@pytest.mark.parametrize(
    "code",
    [
        "coins",
        "exp_collect",
        "mail",
        "jobs",
        "materials",
        "activity",
        "daily",
        "pass",
        "armada_pool",
        "arena_lite",
    ],
)
def test_home_queue(code, bridge_frame):
    assert identify(bridge_frame) == "舰桥"
    d = Mission(code, Config()).decide(bridge_frame)
    assert d.op == "click" and d.tag == "entry"


def test_no_click_on_unknown(frame):
    for code in TASKS:
        assert Mission(code, Config()).decide(frame()).op != "click"


def test_two_frames_budget(frame):
    gate = Gate()
    m = Mission("mail", Config())
    ready = frame(("邮件数", 232, 654), ("一键领取", 1130, 665), yellow=[(1007, 644, 234, 58)])
    disabled = frame(("邮件数", 231, 654), ("一键领取", 1130, 665), grey=[(1007, 644, 234, 58)])
    a = m.decide(ready)
    assert a.tag == "mail_claim"
    assert not gate.consider(a)
    assert not gate.consider(m.decide(disabled))
    assert m.decide(disabled).op == "return"
    assert not gate.consider(a)
    assert gate.consider(a)
    with pytest.raises(Interrupted, match="重复"):
        for _ in range(10):
            gate.consider(a)


def test_jobs_and_dorm(frame):
    home = frame(("家园小队", 101, 664), ("打工", 976, 646), icons=[("coin", 321, 112)])
    c = Mission("coins", Config())
    assert c.decide(home).tag == "coin"
    assert c.decide(frame(("家园小队", 102, 665))).op == "return"
    j = Mission("jobs", Config())
    assert j.decide(home).op == "click"
    claim = frame(("一键打工", 994, 662), yellow=[(1088, 638, 172, 68)])
    assert j.decide(claim).tag == "job_claim"
    assert j.decide(frame(("打工确认", 632, 75), yellow=[(656, 581, 315, 68)])).tag == "dispatch"
    assert j.decide(frame(("打工确认", 632, 75), grey=[(656, 581, 315, 68)])).op == "return"


def test_exp_collect_does_not_dispatch(frame):
    collect = Mission("exp_collect", Config())
    send = Mission("exp_send", Config())
    f = frame(("一键远征", 1125, 664), ("开始远征", 931, 205))
    assert collect.decide(f).op == "return"
    assert send.decide(f).tag == "quick_exp"
    assert collect.decide(frame(("远征派遣", 812, 608))).op == "wait"
    assert collect.decide(frame(("完成远征", 932, 206))).tag == "exp_claim"


def test_materials(frame, bridge_frame):
    m = Mission("materials", Config())
    for f, tag in [
        (bridge_frame, "entry"),
        (frame(("挑战", 684, 102), ("材料远征", 544, 310)), "mat_open"),
        (frame(("一键减负", 1148, 668), icons=[("material_hub", 1081, 96)]), "mat_lite"),
        (frame(("一键减负", 636, 131), ("减负", 637, 528), yellow=[(477, 494, 300, 60)]), "mat_confirm"),
    ]:
        d = m.decide(f)
        assert d.tag == tag
        m.commit(d)
    assert m.decide(frame(("减负", 631, 534), yellow=[(478, 487, 300, 65)])).op == "stop"
    assert m.decide(frame(("体力补充", 631, 134), ("购买", 674, 523))).op == "stop"
    assert m.decide(frame(("次数已耗尽", 701, 497))).op == "return"


def test_tasks(frame, bridge_frame):
    m = Mission("daily", Config())
    base = [("作战任务", 128, 135), ("一键领取", 1167, 110), ("每日历练值", 310, 645)]
    assert m.decide(frame(*base, yellow=[(1082, 70, 179, 61)])).tag == "unconfirmed"
    one = frame(*base, ("420", 261, 621), ("领取", 657, 244), yellow=[(580, 210, 155, 61)])
    assert m.decide(one).tag == "daily_claim"
    disabled = frame(*base, ("510", 261, 621), grey=[(1082, 70, 179, 61)])
    d = m.decide(disabled)
    assert d.op == "return"
    m.commit(d)
    assert m.decide(frame(icons=[("home", 165, 15)])).op == "click"
    assert m.decide(bridge_frame).op == "done"


def test_activity(frame):
    f = frame(("每日历练值", 280, 660), icons=[("activity_reward", 491, 641), ("activity_claimed", 670, 637)])
    f.img[657:672, 367:480] = (255, 179, 28)
    assert Mission("activity", Config()).decide(f).tag == "chest1"


def test_monthly_requires_existing_entitlement(frame):
    title = [("每日签到", 91, 117), ("月卡福利", 94, 194), ("每累计领取15次月卡后", 478, 495)]
    gold = [(605, 628, 283, 66)]
    active = frame(*title, ("剩余28天", 307, 446), ("领取", 687, 660), ("x60", 811, 657), yellow=gold)
    assert identify(active) == "月卡福利"
    m = Mission("login", Config())
    d = m.decide(active)
    assert d.tag == "monthly" and d.point == (687, 660)
    m.commit(d)
    assert m.decide(active).op == "wait"
    for s in ("续费", "购买", "开通月卡", "购买30元", "领取"):
        test = frame(*title, (s, 695, 659), yellow=gold)
        assert Mission("login", Config()).decide(test).op != "click"


def test_abyss_notice_requires_two_signals(frame):
    m = Mission("login", Config())
    assert m.decide(frame(("超弦空间结算", 640, 125))).op == "wait"
    notice = frame(("超弦空间结算", 640, 132), ("关卡积分", 347, 509))
    assert identify(notice) == "超弦空间结算通知"
    assert m.decide(notice).tag == "notice"
    assert Mission("mail", Config()).decide(notice).op != "click"


def test_no_preview_of_locked_pass_levels(frame):
    f = frame(("先锋凭证", 291, 227), ("66级", 261, 111), ("67级", 401, 179), ("68级", 501, 179))
    f.img[285:331, 381:430] = 255
    d = Mission("pass", Config()).decide(f)
    assert d.op == "return" and "尚未解锁" in d.note
    f.words[1] = type(f.words[1])("68级", (246, 101, 30, 20))
    assert Mission("pass", Config()).decide(f).point == (401, 267)
