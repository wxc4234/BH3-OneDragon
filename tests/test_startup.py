# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Use simulated Windows handles, process starts, UAC responses and frames. No real actions."""

import ctypes
import json
import os
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from bh3 import run, startup, ui, windows
from bh3.config import Config, load_records, period, save_json
from bh3.flow import Mission
from bh3.run import Runner, Stopped, Switches
from bh3.windows import Interrupted, MissingWindow, NotReady


def install_at(path):
    path.mkdir(parents=True, exist_ok=True)
    (path / "BH3_Data").mkdir()
    (path / "UnityPlayer.dll").touch()
    game = path / "BH3.exe"
    game.touch()
    return game


def test_old_config_honors_explicit_opt_out(tmp_path):
    cfg = Config()
    assert cfg.launch
    cfg.save(tmp_path)
    file = tmp_path / "settings.json"
    saved = json.loads(file.read_text("utf8"))
    saved["auto_admin"] = False
    saved["launch"] = False
    save_json(file, saved)
    new = Config.load(tmp_path)
    assert not new.launch and not hasattr(new, "auto_admin")


def test_packaged_entry_never_relaunches_panel(monkeypatch):
    import app

    display = Mock(return_value=0)
    monkeypatch.setattr(app, "FROZEN", True)
    monkeypatch.setattr(app.sys, "argv", ["panel.exe"])
    monkeypatch.setattr(ui, "show", display)
    monkeypatch.setattr(windows, "dpi_aware", lambda: None)
    monkeypatch.setattr(startup, "start_source_panel", lambda: pytest.fail("double launch"))
    assert app.main() == 0
    display.assert_called_once_with(None)


def test_packaged_exe_cannot_elevate_itself(monkeypatch):
    monkeypatch.setattr(startup, "FROZEN", True)
    with pytest.raises(RuntimeError, match="二次启动"):
        startup.start_source_panel()


@pytest.mark.parametrize("result,ok", [(42, True), (5, False)])
def test_source_requests_elevation_before_ui(monkeypatch, result, ok):
    shell = Mock(return_value=result)
    monkeypatch.setattr(
        startup,
        "ctypes",
        SimpleNamespace(
            windll=SimpleNamespace(shell32=SimpleNamespace(ShellExecuteW=shell)),
            c_void_p=ctypes.c_void_p,
            c_wchar_p=ctypes.c_wchar_p,
            c_int=ctypes.c_int,
            c_ssize_t=ctypes.c_ssize_t,
        ),
    )
    monkeypatch.setattr(startup, "FROZEN", False)
    monkeypatch.setattr(
        startup, "sys", SimpleNamespace(executable=r"C:\Test App\panel.exe", argv=["app.py", "--run"])
    )
    assert startup.start_source_panel() is ok
    _, verb, exe, args, cwd, _ = shell.call_args.args
    assert verb == "runas" and cwd == str(startup.ROOT)
    assert args.endswith("--source-panel") and "--run" not in args
    assert Path(exe).name == "pythonw.exe"
    assert "-E -s" in args and "app.py" in args


def test_discovery_only_accepts_one_complete_client(monkeypatch, tmp_path):
    root = tmp_path / "米哈游启动器"
    game = install_at(root / "games" / "Honkai Impact 3rd Game")
    roots = [root, root, game.parent]
    monkeypatch.setattr(startup, "installation_roots", lambda: iter(roots))
    assert startup.detect_game() == str(game)
    other = install_at(tmp_path / "other")
    roots.append(other.parent)
    assert not startup.detect_game()
    (other.parent / "UnityPlayer.dll").unlink()
    assert startup.detect_game() == str(game)
    cfg = Config(game_exe=str(game))
    monkeypatch.setattr(ui, "detect_game", lambda: pytest.fail("manual selection should be kept"))
    assert str(game) in ui.launch_summary(cfg)


@pytest.mark.parametrize(
    "path",
    [
        "",
        "BH3.exe",
        r"..\BH3.exe",
        r"C:\foo\launcher.exe",
        r"\\server\share\BH3.exe",
        r"\\?\C:\Game\BH3.exe",
        r"C:\x\..\BH3.exe",
        r"C:\Game\BH3.exe -x",
    ],
)
def test_no_invalid_paths(monkeypatch, path):
    monkeypatch.setattr(startup, "subprocess", SimpleNamespace(Popen=lambda *a, **k: pytest.fail("spawned")))
    with pytest.raises(ValueError):
        startup.start_game(path)


def test_spawn_sanitizes_dll_directory_and_arguments(tmp_path, monkeypatch):
    game = install_at(tmp_path / "游戏 & Test")
    popen = Mock()
    set_dll = Mock(return_value=1)
    monkeypatch.setattr(startup, "FROZEN", True)
    monkeypatch.setattr(startup, "sys", SimpleNamespace(_MEIPASS="bundle"))
    monkeypatch.setattr(
        startup,
        "ctypes",
        SimpleNamespace(
            windll=SimpleNamespace(kernel32=SimpleNamespace(SetDllDirectoryW=set_dll)),
            c_wchar_p=ctypes.c_wchar_p,
            c_int=ctypes.c_int,
        ),
    )
    monkeypatch.setattr(startup, "subprocess", SimpleNamespace(Popen=popen))
    startup.start_game(str(game))
    popen.assert_called_once_with([str(game)], cwd=game.parent, shell=False, close_fds=True)
    assert [call.args for call in set_dll.call_args_list] == [(None,), ("bundle",)]
    popen.side_effect = PermissionError(13, "denied")
    with pytest.raises(OSError, match="启动 BH3.exe 失败"):
        startup.start_game(str(game))
    assert set_dll.call_args.args == ("bundle",)


@pytest.fixture
def connection(tmp_path, monkeypatch):
    seen = []
    now = [0.0]

    def advance(t):
        now[0] += t

    monkeypatch.setattr(run, "time", SimpleNamespace(monotonic=lambda: now[0]))
    game = Mock()
    spawn = Mock(return_value=Mock(poll=Mock(return_value=None)))
    running = Mock(return_value=False)
    find = Mock(return_value=game)
    monkeypatch.setattr(run, "Window", SimpleNamespace(find=find))
    monkeypatch.setattr(run, "game_running", running)
    monkeypatch.setattr(run, "start_game", spawn)
    cfg = Config(game_exe=r"C:\Game\BH3.exe")
    r = Runner(cfg, Switches(), lambda _c, _s, line: seen.append(line), directory=tmp_path)
    r.log_path.parent.mkdir()
    r.delay = advance
    return SimpleNamespace(r=r, game=game, spawn=spawn, running=running, find=find, seen=seen, now=now)


@pytest.mark.parametrize("running,launch,starts", [(False, True, 1), (True, True, 0), (False, False, 0)])
def test_connect_cold_or_loading_game(connection, running, launch, starts):
    t = connection
    t.r.conf.launch = launch
    t.running.return_value = running
    t.find.side_effect = [MissingWindow(), MissingWindow(), MissingWindow(), t.game]
    t.r.connect()
    assert t.r.window is t.game and t.r.cold_start is launch
    assert t.spawn.call_count == starts
    assert len(t.seen) == 1
    if starts:
        t.spawn.assert_called_once_with(t.r.conf.game_exe)
    t.game.activate.assert_called_once()
    t.game.check.assert_called_once_with(grid=True)


def test_background_game_never_starts_another(connection):
    t = connection
    t.game.check.side_effect = [NotReady("不在前台"), NotReady("遮挡"), None]
    t.r.connect()
    assert t.r.window is t.game and not t.r.cold_start
    t.spawn.assert_not_called()
    t.game.activate.assert_called_once()


def test_ambiguous_or_inaccessible_window_does_not_launch(connection):
    t = connection
    t.find.side_effect = Interrupted("多个崩坏3")
    with pytest.raises(Interrupted, match="多个"):
        t.r.connect()
    t.find.side_effect = MissingWindow()
    t.running.side_effect = NotReady("无法核实")
    with pytest.raises(NotReady, match="无法核实"):
        t.r.connect()
    t.spawn.assert_not_called()


def test_process_exits_early(connection):
    t = connection
    t.find.side_effect = MissingWindow()
    t.spawn.return_value.poll.return_value = 1
    with pytest.raises(Interrupted, match="退出码 1"):
        t.r.connect()
    assert 8 <= t.now[0] < 10
    t.spawn.assert_called_once()


def test_cold_start_timeout_and_stop(connection):
    t = connection
    t.find.side_effect = MissingWindow()
    with pytest.raises(Interrupted, match="连接超时"):
        t.r.connect()
    assert 180 <= t.now[0] < 181
    t.r.switches.stop.set()
    with pytest.raises(Stopped):
        t.r.connect()
    t.spawn.assert_called_once()


def test_process_snapshot_abi_and_close(monkeypatch):
    assert ctypes.sizeof(windows.ProcessEntry) == 568
    closed = []

    def first(_handle, entry):
        entry._obj.exe = "BH3.EXE"
        return True

    def lookup(dll, name, *args):
        return {"CreateToolhelp32Snapshot": lambda *_: 42, "Process32FirstW": first, "Process32NextW": None}[
            name
        ]

    monkeypatch.setattr(windows, "api", lookup)
    monkeypatch.setattr(windows, "close_handle", closed.append)
    assert windows.game_running() and closed == [42]


def test_cold_start_after_daily_signin(connection, monkeypatch, tmp_path, frame, bridge_frame):
    from test_integration import Replay

    t = connection
    r = t.r
    t.find.side_effect = [MissingWindow(), t.game]
    qr = frame(("请扫码登录", 600, 344))
    title = frame(("点击任意位置进入游戏", 600, 590))
    loading = frame(("正在加载", 600, 540))
    port = Replay([qr, qr, title, title, loading, bridge_frame, bridge_frame])
    port.w, port.h = 1280, 720
    r.switches.monitor = lambda: None
    monkeypatch.setattr(run, "admin", lambda: True)
    monkeypatch.setattr(run, "engine", lambda: None)
    monkeypatch.setattr(run, "Camera", lambda *a, **k: nullcontext(port))
    monkeypatch.setattr(run, "Controls", lambda *a, **k: port)
    monkeypatch.setattr(run, "Frame", lambda f: f)
    save_json(tmp_path / "completed.json", {"login": period("login")})
    r.run_mission = Mock(return_value="领取完成")
    assert r.run(["mail"])
    assert port.clicks == [title.words[0].xy] and not port.keys
    assert sum("本人在小米渠道扫码" in line for line in t.seen) == 1
    assert list(r.results) == ["mail"]
    assert load_records(tmp_path) == {"login": period("login"), "mail": period("mail")}
    t.spawn.assert_called_once()
    r.run_mission.assert_called_once()


def test_entry_only_never_claims_rewards_or_dismisses_unknowns(frame):
    mission = Mission("login", Config())
    mission.entry_only = True
    assert mission.decide(frame(("十二月签到奖励", 635, 34), ("领取", 760, 653))).op == "stop"
    assert mission.decide(frame(("确认购买", 560, 300))).op == "stop"
    assert mission.decide(frame(("请扫码登录", 600, 300), ("点击任意位置进入", 600, 520))).op == "login"
    assert mission.decide(frame()).op == "wait"


@pytest.mark.parametrize(
    "as_admin,ui_access,accepted", [(True, False, True), (False, False, False), (True, True, False)]
)
def test_release_manifest_requires_admin_only(as_admin, ui_access, accepted, monkeypatch):
    from PyInstaller.utils.win32 import winmanifest

    from tools.build import verify_manifest

    manifest = winmanifest.create_application_manifest(uac_admin=as_admin, uac_uiaccess=ui_access)
    monkeypatch.setattr(winmanifest, "read_manifest_from_executable", lambda _: manifest)
    if accepted:
        verify_manifest("test.exe")
    else:
        with pytest.raises(RuntimeError, match="requireAdministrator"):
            verify_manifest("test.exe")


def test_source_uac_declined_never_opens_ui(monkeypatch):
    import app

    prompt = Mock(return_value=False)
    monkeypatch.setattr(app, "FROZEN", False)
    monkeypatch.setattr(app.sys, "argv", ["app.py"])
    monkeypatch.setattr(startup, "admin", lambda: False)
    monkeypatch.setattr(startup, "start_source_panel", prompt)
    monkeypatch.setattr(ui, "show", lambda *args: pytest.fail("ordinary panel opened"))
    assert app.main() == 1
    prompt.assert_called_once_with()
