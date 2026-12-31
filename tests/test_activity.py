# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Daily goal invariants, exercised without opening a game or sending desktop input."""

from datetime import datetime, timedelta, timezone

import cv2
import pytest
from test_integration import replay
from test_vision import screen

from bh3.activity import read_activity
from bh3.config import ACTIVITY_TASKS, Config, period
from bh3.flow import Mission
from bh3.inspect import diagnose
from bh3.run import Gate, Interrupted
from bh3.vision import Frame, Hit

HOME = ("home", 174, 14)
ALL = (1080, 84, 175, 64)
BASE = [("作战任务", 151, 128), ("每日历练值", 280, 683), ("一键领取", 1174, 112)]


def bar(frame, score, *, claim=False, extra=(), icons=()):
    rows = BASE + list(extra)
    if score is not None:
        rows.append((str(score), 268, 623))
    if claim:
        rows.append(("领取", 658, 250))
    return frame(
        *rows,
        icons=[HOME, *icons],
        yellow=[ALL, (593, 224, 131, 55)] if claim else [],
        grey=[] if claim else [ALL],
    )


def check_stream(bridge_frame, f):
    # entry, return decision, home click, confirmed bridge. All actions use paired frames.
    return [bridge_frame] * 2 + [f] * 4 + [bridge_frame] * 2


@pytest.mark.parametrize(
    "score,expected",
    [
        ("0", 0),
        ("０", 0),
        ("599", 599),
        ("600", 600),
        ("625", 625),
        ("60/600", 60),
        ("６００／６００", 600),
        ("1O0", None),
        ("-60", None),
        ("60/700", None),
        ("60/6O0", None),
        ("/600", None),
        ("05", None),
    ],
)
def test_local_current_value_only(frame, score, expected):
    f = bar(frame, score, extra=[("600", 1220, 615), ("每周历练值600", 267, 500), ("600/600", 1040, 280)])
    assert read_activity(f) == expected


def test_caption_and_proofs(frame):
    assert read_activity(frame(("每日历练值：360/600", 317, 672))) == 360
    assert read_activity(frame(("390", 271, 620))) is None
    assert read_activity(bar(frame, 470, extra=[("320", 295, 649)])) is None
    assert read_activity(bar(frame, None, icons=[("activity_claimed", 495, 661)])) is None
    assert read_activity(bar(frame, None, icons=[("activity_claimed", 1203, 661)])) == 600
    assert read_activity(bar(frame, None, icons=[("activity_all", 1192, 635)])) == 600
    assert read_activity(bar(frame, None, extra=[("舰长您已经达成了所有历练值奖励", 590, 662)])) == 600
    assert read_activity(bar(frame, None, extra=[("请明日再来", 897, 658)])) == 600
    assert read_activity(frame(("每日历练值", 271, 667), ("600", 1215, 619))) is None
    f = bar(frame, None)
    f.words.append(Hit("420", (225, 615, 64, 32), 0.63))
    assert read_activity(f) is None
    assert "600" in "".join(diagnose(bar(frame, 610)).details)


@pytest.mark.parametrize("value", [0, 440, 599, 600, 660])
def test_ocr_counter_on_scaled_screens(value):
    pixels = screen(
        [(53, 108, "作战任务"), (226, 600, f"{value}/600"), (206, 667, "每日历练值"), (1152, 598, "600")]
    )
    f = Frame(cv2.resize(pixels, (2560, 1440), interpolation=cv2.INTER_LINEAR))
    assert read_activity(f) == value, [(h.label, h.score, h.xy) for h in f.words]


def test_click_only_one_not_claim_all(frame):
    m = Mission("daily", Config())
    ui = frame(
        *BASE,
        ("510", 250, 626),
        ("领取", 670, 250),
        ("历练值+180", 521, 244),
        ("领取", 680, 411),
        ("历练值+90", 512, 408),
        yellow=[ALL, (600, 220, 150, 60), (600, 380, 150, 60)],
    )
    d = m.decide(ui)
    assert d.tag == "daily_claim" and d.point == (680, 411)
    m.commit(d)
    assert m.decide(ui).tag == "unconfirmed"
    capped = m.decide(bar(frame, 600, claim=True))
    assert capped.op == "return" and capped.points == 600
    assert not m.decide(bar(frame, 650, claim=True)).point
    for v in [None, 390, 600]:
        f = frame(*BASE, (str(v), 279, 615), yellow=[ALL])
        assert Mission("daily", Config()).decide(f).op != "click"


def test_two_frames_must_agree_on_value(frame):
    m = Mission("daily", Config())
    gate = Gate()
    for value in (510, 520, 600, 515):
        assert not gate.consider(m.decide(bar(frame, value, claim=True)))
    assert gate.consider(m.decide(bar(frame, 515, claim=True)))


@pytest.mark.parametrize("score", [600, 610, None])
def test_guard_applies_to_all_plans_and_manual_reruns(score, frame, bridge_frame, tmp_path, monkeypatch):
    r = replay(
        monkeypatch, tmp_path, "adventure", Config(skip=False), check_stream(bridge_frame, bar(frame, score))
    )
    r.records = {"daily": period("daily"), "activity": period("activity")}
    r.in_queue = True
    for code in sorted(ACTIVITY_TASKS | {"practice", "daily"}):
        r.code = code
        note = r.run_mission()
        if score:
            assert "600" in note and (code == "daily" or code in r.reserved)
        else:
            assert code in r.skipped
    assert len(r.controls.clicks) == 2 and not r.controls.keys
    assert not (tmp_path / "completed.json").exists()


def test_earning_the_last_points_never_opens_attack(frame, bridge_frame, tmp_path, monkeypatch):
    ready = bar(frame, 540, claim=True)
    loot = frame(("领取奖励", 610, 142), ("确认", 636, 552))
    full = bar(frame, 600, claim=True)
    stream = [bridge_frame] * 2 + [ready] * 2 + [loot] * 2 + [full] * 4 + [bridge_frame] * 2
    r = replay(monkeypatch, tmp_path, "materials", Config(), stream)
    assert "600" in r.run_mission() and r.reached
    assert r.controls.clicks[1:3] == [(658, 250), (636, 552)]
    assert len(r.controls.clicks) == 4 and not any(p[0] > 980 for p in r.controls.clicks)
    assert r.run_mission() and r.reached
    assert "materials" in r.reserved


def test_no_automatic_claim_if_deselected(frame, bridge_frame, tmp_path, monkeypatch):
    r = replay(
        monkeypatch,
        tmp_path,
        "adventure",
        Config(enabled=["adventure"]),
        check_stream(bridge_frame, bar(frame, 430, claim=True)),
    )
    assert "勾选" in r.run_mission()
    assert len(r.controls.clicks) == 2 and r.code in r.skipped


@pytest.mark.parametrize("code", ["arena_lite", "mirage", "adventure"])
def test_multi_round_budget(monkeypatch, tmp_path, code):
    r = replay(monkeypatch, tmp_path, code, Config(rounds=6), [])
    history = []
    readings = iter([445, 535, 610])

    def drive(m):
        history.append(m.code)
        if m.code == "daily":
            m.points = next(readings)
            return f"历练值 {m.points}"
        if code == "arena_lite":
            m.hits["checkpoint"] = 1
            m.hits["boss1" if not m.hits["boss1"] else "boss2"] = 1
        m.hits["ow_reward"] = 1
        return "已核实"

    r.drive = drive
    r.run_mission()
    assert r.reached and history == ["daily", code, "daily", code, "daily"]
    assert code in r.reserved
    r.code = "quiz"
    assert "600" in r.run_mission() and "quiz" in r.reserved


def test_day_rollover_and_stale_evidence(frame, bridge_frame, monkeypatch, tmp_path):
    r = replay(monkeypatch, tmp_path, "adventure", Config(), [])
    t = datetime(2026, 12, 28, 3, 59, tzinfo=timezone(timedelta(hours=8)))
    r.day = period("daily", t)
    monkeypatch.setattr("bh3.run.period", lambda key: period(key, t + timedelta(minutes=2)))
    with pytest.raises(Interrupted, match="04:00"):
        r.run_mission()
    assert r.controls.clicks == []
    m = Mission("daily", Config())
    m.minimum_points = 500
    assert m.decide(bar(frame, 420, claim=True)).tag == "unconfirmed"


def test_reached_keeps_guild_jobs_and_chests_in_queue(frame, bridge_frame, tmp_path, monkeypatch):
    """Run the actual queue, camera and input replaced by a deterministic recording port."""
    from contextlib import nullcontext

    from test_integration import Replay

    from bh3.config import TASKS, load_records

    ending = bar(frame, 600, claim=True)
    stream = check_stream(bridge_frame, ending)
    jobs = frame(("打工确认", 633, 88), grey=[(652, 581, 315, 66)], icons=[HOME])
    commission = frame(("委托回收", 143, 111), ("今日剩余次数0/8", 1173, 652), icons=[HOME])
    mail = frame(("邮件数", 224, 660), ("一键领取", 1137, 667), grey=[(1010, 640, 232, 66)], icons=[HOME])
    stream += check_stream(bridge_frame, jobs)
    stream += check_stream(bridge_frame, commission)
    stream += check_stream(bridge_frame, mail)
    chest = bar(frame, 600, icons=[("activity_reward", 491, 641)])
    chest.img[657:672, 367:480] = (255, 179, 28)
    loot = frame(("领取奖励", 611, 146), ("确定", 637, 548))
    complete = bar(frame, None, extra=[("达成了所有历练值奖励", 736, 652)])
    stream += [bridge_frame] * 2 + [chest] * 2 + [loot] * 2 + [complete] * 4 + [bridge_frame] * 2

    r = replay(monkeypatch, tmp_path, "", Config(), stream)
    port = r.camera
    assert isinstance(port, Replay)
    port.w, port.h = 1280, 720
    monkeypatch.setattr("bh3.run.Camera", lambda *args, **kw: nullcontext(port))
    monkeypatch.setattr("bh3.run.Controls", lambda *args, **kw: port)
    monkeypatch.setattr("bh3.run.admin", lambda: True)
    monkeypatch.setattr("bh3.run.engine", lambda: None)
    r.connect = lambda: None
    r.switches.monitor = lambda: None
    events = []
    r.event = lambda *args: events.append(args)
    keep = ["jobs", "commission", "mail", "daily", "activity"]
    guarded = ["adventure", "materials", "exp_send", "frontier", "quiz", "mirage", "arena_lite"]
    assert set(guarded) == ACTIVITY_TASKS
    assert not any(TASKS[k].section == "舰团" for k in ACTIVITY_TASKS)
    assert r.run(guarded + keep)
    assert set(load_records(tmp_path)) == set(keep)
    assert set(r.reserved) == set(guarded)
    assert all((code, "reserved") in [e[:2] for e in events] for code in guarded)
    assert any("收取第 1 档" in e[2] for e in events)
    assert not port.keys and not r.skipped and len(port.clicks) == 12
    assert (658, 250) not in port.clicks


def test_single_boss_then_back_for_activity(frame):
    m = Mission("arena_lite", Config())
    b = frame(("战场减负", 926, 667), icons=[("arena_selected", 27, 83)])
    b.img[640:688, 836:996] = (240, 199, 5)
    for tag in ("reducing1", "arena_click"):
        step = m.decide(b)
        assert step.tag == tag
        m.commit(step)
    assert m.decide(b).op == "wait"
    confirm = frame(("挑战进度", 552, 225), yellow=[(510, 488, 255, 72)])
    step = m.decide(confirm)
    assert step.tag == "arena_confirm"
    m.commit(step)
    assert m.decide(confirm).op != "click"
    after = frame(("战场减负", 926, 669), ("已减负", 912, 243))
    step = m.decide(after)
    assert step.tag == "boss1"
    m.commit(step)
    assert m.decide(after).tag == "checkpoint"


def test_goal_from_chest_stops_later_custom_order(frame, bridge_frame, tmp_path, monkeypatch):
    completed = bar(frame, None, extra=[("请明日再来", 914, 656)])
    r = replay(monkeypatch, tmp_path, "activity", Config(), check_stream(bridge_frame, completed))
    r.run_mission()
    assert r.reached
    r.code = "adventure"
    assert "600" in r.run_mission() and r.code in r.reserved


def test_card_title_does_not_make_second_row_a_loot_button(frame):
    f = bar(frame, 600, extra=[("领取奖励", 672, 236), ("领取", 644, 395)])
    for key in ["daily", "activity", "quiz"]:
        decision = Mission(key, Config()).decide(f)
        assert decision.tag != "loot" and decision.point != (644, 395)
    m = Mission("daily", Config())
    m.commit(m.decide(bar(frame, 520, claim=True)))
    assert m.decide(f).points == 600
