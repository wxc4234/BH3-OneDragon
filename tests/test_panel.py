# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Offscreen Qt tests use isolated temporary directories, no desktop input or elevation."""

from __future__ import annotations

import os
from copy import deepcopy

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from bh3.config import DAILY, PRESETS, TASKS, Config, period
from bh3.ui import NAV, Confirm, Window, Work, plan_details, setup_app


@pytest.fixture(scope="module")
def app():
    return setup_app()


@pytest.fixture
def win(tmp_path, app):
    c = Config()
    w = Window(c, {"login": period("login")}, directory=tmp_path, preview=True)
    w.show()
    app.processEvents()
    yield w
    w.close()
    app.processEvents()


def test_panel_draft_and_nav(win, app):
    assert win.value() == Config()
    assert not win.modified and win.worker is None
    for i in range(len(NAV)):
        win.nav.button(i).click()
        app.processEvents()
        assert win.stack.currentIndex() == i and win.title.text() == NAV[i][1]
    assert win.queue.items["login"].badge.text() == "已核验"
    assert not (win.folder / "settings.json").exists()
    win.begin("commission")
    win.probe()
    assert win.worker is None


def test_presets_filter_and_order(win):
    q = win.queue
    q.select_preset(list(PRESETS).index("推荐日常") + 1)
    assert win.modified and q.selected() == DAILY
    assert q.filter == "已选"
    q.set_filter("舰团")
    assert q.visible_order() == ["armada_pool", "commission", "armada_week", "sim_reward", "sim"]
    start = q.order.copy()
    q.items["armada_pool"].down.click()
    assert q.visible_order()[:2] == ["commission", "armada_pool"]
    assert [q.tasks.itemAt(i).widget() for i in range(len(q.order))] == [q.items[k] for k in q.order]
    q.items["armada_pool"].up.click()
    assert q.order == start
    q.select_preset(list(PRESETS).index("清空选择") + 1)
    assert not q.start.isEnabled() and q.selected() == []
    assert not win.value().enabled


def test_guild_cost_dependencies(win):
    g = win.guild
    assert not g.refill.isEnabled() and not g.maximum.isEnabled()
    for ctrl in (g.first, g.refill, g.maximum):
        ctrl.click()
    c = win.value()
    assert c.refill and c.first_commission and c.refill_max
    assert "693,000" in plan_details(c, ["commission"])
    assert "金币不限额" in g.warning.text()
    assert "金币不限额" in win.queue.items["commission"].summary.text()
    g.first.click()
    c = win.value()
    assert not c.refill and not c.refill_max
    assert "金币" not in plan_details(c, ["commission"])


def test_combo_selection_and_validation(win):
    area = win.combat
    area.tabs.button(3).click()
    assert area.editors.currentIndex() == 3
    editor = area.editors.currentWidget()
    editor.name.setText("远程输出")
    assert "远程输出" in win.realm.scheme.itemText(3)
    editor.expected.setText("火伤队")
    editor.style_pick.setCurrentText("自定义")
    editor.chain.setPlainText("普攻*3 武器技 等待:400 必杀")
    editor.style_pick.setCurrentText("识别角色")
    editor.style_pick.setCurrentText("自定义")
    assert editor.chain.toPlainText().startswith("普攻*3")
    area.assign["sortie"].setCurrentIndex(3)
    c = win.value()
    assert c.selection["sortie"] == 3
    assert c.teams[3].combo.endswith("必杀")
    assert "火伤队" in plan_details(c, ["sortie"])
    editor.chain.setPlainText("错误按键")
    with pytest.raises(ValueError):
        win.value()


def test_vita_ui_does_not_change_other_teams(win):
    teams = deepcopy(win.value().teams)
    win.realm.vita_preset()
    win.realm.enter.setCurrentIndex(2)
    win.realm.scheme.setCurrentIndex(4)
    c = win.value()
    assert c.realm_vita and c.realm_mode == "新开深层序列"
    assert c.realm_expected == "孑遗千星" and "机甲" in c.realm_exclusive
    assert c.teams == teams
    assert c.selection["realm"] == 4
    assert "孑遗千星专用循环" in plan_details(c, ["realm"])
    assert not win.realm.role.isEnabled()
    assert not win.worker


def test_key_pairs_and_save_actual_temporary(win):
    win.settings.keys["attack"].setCurrentText("Q")
    with pytest.raises(ValueError):
        win.value()
    win.settings.reset_keys()
    win.preview = False
    try:
        assert win.save()
        assert Config.load(win.folder) == win.value()
    finally:
        win.preview = True


def test_startup_switches_and_detection(win, monkeypatch):
    s = win.settings
    assert s.launch.isChecked() and not hasattr(win, "relaunch")
    path = r"C:\Games\Honkai Impact 3rd Game\BH3.exe"
    monkeypatch.setattr("bh3.ui_pages.detect_game", lambda: path)
    s.discover.click()
    assert win.value().game_exe == path
    assert win.modified
    s.launch.click()
    assert not win.value().launch
    win.save()
    assert "自动启动已关闭" in win.queue.tail.placeholderText()


def test_queue_progress_while_running(win):
    q = win.queue
    q.set_busy(True, ["login", "mail"])
    assert not q.left.isEnabled() and not q.start.isVisible()
    q.event_line("login", "running", "开始登舰")
    q.event_line("login", "paused", "等待继续")
    assert q.pause.text().startswith("继续")
    q.event_line("login", "running", "继续")
    q.event_line("login", "done", "完成")
    assert q.meter.current == 1 and q.meter.total == 2 and q.items["login"].badge.text() == "已核验"
    q.event_line("mail", "error", "停止")
    q.set_busy(False)
    assert q.items["mail"].badge.text() == "需检查" and q.left.isEnabled()


def test_confirmation_is_cancel_by_default(win, app):
    dialog = Confirm(win, win.value(), ["commission"], True)
    dialog.show()
    app.processEvents()
    assert not dialog.go.isDefault()
    dialog.reject()
    assert not dialog.result()


def test_log_and_no_inputs(win):
    win.report("mail", "waiting", "等待邮件打开")
    win.queue.full.click()
    assert win.stack.currentWidget() == win.history and "等待邮件打开" in win.history.view.toPlainText()
    folder = win.history.folder
    folder.mkdir()
    (folder / "example.log").write_text("测试日志", encoding="utf8")
    win.history.list_files()
    win.history.choices.setCurrentIndex(1)
    assert win.history.view.toPlainText() == "测试日志"
    win.history.add("第二行")
    assert win.history.view.toPlainText() == "测试日志"
    win.history.choices.setCurrentIndex(0)
    assert "第二行" in win.history.view.toPlainText()


def test_worker_isolation_and_failure(app, tmp_path, monkeypatch):
    c = Config()
    seen = []
    task = Work(c, ["mail"], tmp_path)
    c.keys["attack"] = "Z"
    assert task.config.keys["attack"] == "J"

    def fail(self, plan):
        raise RuntimeError("模拟连接失败")

    monkeypatch.setattr("bh3.ui.Runner.run", fail)
    task.message.connect(lambda k, s, t: seen.append((k, s, t)))
    task.start()
    assert task.wait(5000)
    app.processEvents()
    assert "模拟连接失败" in task.problem and seen[0][1] == "error"
    assert task.flags.finished.is_set()


def test_ui_compact_geometry(win, app):
    win.resize(1000, 610)
    for i in range(len(NAV)):
        win.navigate(i)
        app.processEvents()
        assert win.centralWidget().width() <= 1005
        assert win.stack.width() >= 735
    assert len(win.queue.items) == len(TASKS)


def test_adventure_settings_and_stop_policy(win):
    a = win.adventure
    assert "600" in win.subtitle.text()
    a.world.setCurrentText("天命总部")
    a.limit.setValue(2)
    a.reward.setCurrentText("空间透镜")
    c = win.value()
    assert c.adventure_world == "天命总部" and c.adventure_limit == 2
    assert c.adventure_reward == "空间透镜"
    details = plan_details(c, ["adventure", "materials", "daily"])
    assert all(word in details for word in ("600", "2 单", "天命总部", "空间透镜", "家园打工", "舰团"))
    a.accept.click()
    assert not a.reward.isEnabled() and not win.value().adventure_accept
    assert "只处理已接" in plan_details(win.value(), ["adventure"])
    q = win.queue
    q.set_busy(True, ["adventure", "mail"])
    q.event_line("adventure", "reserved", "达标")
    assert q.meter.current == 1 and q.items["adventure"].badge.text() == "达标留存"
    q.set_busy(False)
    assert "adventure" not in q.records


def test_deep_default_and_independent_buttons(win, monkeypatch):
    from bh3.config import REALM_AUTO, REALM_RESUME, REALM_TAKEOVER

    page = win.realm
    assert page.enter.currentText() == REALM_AUTO and page.run.text() == "自动挑战"
    assert page.role.text() == "孑遗千星" and page.auto_buff.isChecked()
    assert "15 + 15" in page.auto_buff.text()
    assert "减负战斗" in page.help.text() and "15 + 15" in plan_details(win.value(), ["realm"])
    requested = []
    monkeypatch.setattr(win, "start_one", requested.append)
    page.open_stage.click()
    page.run.click()
    page.claim.click()
    assert requested == ["realm_open", "realm", "realm_reward"]
    assert "正式挑战进度" in plan_details(win.value(), ["realm"])
    for mode in (REALM_RESUME, REALM_TAKEOVER):
        page.enter.setCurrentText(mode)
        assert not page.auto_buff.isEnabled()
        assert win.value().realm_mode == mode


def test_open_only_keeps_panel_minimized(win, app, monkeypatch):
    monkeypatch.setattr(Work, "start", lambda self: None)
    win.start_work(win.value(), ["realm_open"], "run")
    app.processEvents()
    assert win.isMinimized()
    win.worker.success = True
    win.finish()
    app.processEvents()
    assert win.isMinimized() and win.stack.currentWidget() == win.realm
    assert "已打开" in win.flag.text() and win.hud is None


def test_realm_saved_buff_status_is_local_and_validated(win):
    from bh3.config import save_json

    page = win.realm
    record = win.folder / "realm_buffs.json"
    page.load_buff_record(win.folder)
    assert page.buff_record.isHidden()
    for invalid in ([], {}, {"负荷": [15, 15], "合计": 30, "入口": "其他文字"}):
        save_json(record, invalid)
        page.load_buff_record(win.folder)
        assert page.buff_record.isHidden()
    save_json(record, {"负荷": [15, 15], "合计": 30, "入口": "减负战斗"})
    page.load_buff_record(win.folder)
    assert not page.buff_record.isHidden()
    assert "15 + 15 = 30" in page.buff_record.text() and "减负战斗" in page.buff_record.text()
    page.auto_buff.click()
    assert not win.value().realm_auto_buff
    page.vita_preset()
    assert win.value().realm_auto_buff


def test_realm_upgrades_are_explicit_and_bound_to_shop(win):
    page = win.realm
    assert page.shop.isChecked() and page.upgrade.isEnabled() and page.upgrade.isChecked()
    assert "购买和升级刻印" in plan_details(win.value(), ["realm"])
    page.upgrade.click()
    assert not win.value().realm_upgrade and "购买和升级刻印" not in plan_details(win.value(), ["realm"])
    page.shop.click()
    assert not page.upgrade.isEnabled() and not win.value().realm_shop
    page.shop.click()
    assert page.upgrade.isEnabled() and not page.upgrade.isChecked()
