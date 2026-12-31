# SPDX-License-Identifier: LicenseRef-MITNC-1.0
import ctypes
from datetime import datetime, timedelta, timezone

import pytest

from bh3.config import Config, period
from bh3.lock import single_instance
from bh3.run import Interrupted, Runner, Switches
from bh3.selftest import check
from bh3.windows import Header, Input, vk_for


def test_check():
    assert "通过" in check()


def test_config_roundtrip(tmp_path):
    settings = Config()
    settings.order.reverse()
    settings.selection["sortie"] = 3
    settings.save(tmp_path)
    assert Config.load(tmp_path) == settings
    settings.keys["ultimate"] = "J"
    with pytest.raises(ValueError):
        settings.validate()


def test_reset():
    t = datetime(2026, 12, 28, 3, 59, tzinfo=timezone(timedelta(hours=8)))
    after = t + timedelta(minutes=2)
    assert period("daily", t) == "2026-12-27"
    assert period("quiz", t) == "2026-12-21"
    assert period("quiz", after) == "2026-12-28"
    assert "mail" not in Config().plan({"mail": "2026-12-27"}, t)


def test_abi_and_lock():
    assert ctypes.sizeof(Input) == 40
    assert ctypes.sizeof(Header) == 40
    assert vk_for("J") == 74 and vk_for("SHIFT") == 160
    with pytest.raises(ValueError):
        vk_for("ESC")
    with single_instance(), pytest.raises(RuntimeError), single_instance():
        pass


class Port:
    def __init__(self, images):
        self.images = images
        self.index = 0
        self.actions = []
        self.bounds = (0, 0, 1280, 720)

    def read(self):
        return self.images[self.index]

    def check(self, *args, **kwargs):
        pass

    def click(self, point, hold, end):
        self.actions.append(point)
        self.index += 1


def test_runner_mail_with_verified_return(tmp_path, monkeypatch, bridge_frame, frame):
    mail = frame(("邮件数", 276, 655), ("一键领取", 1135, 659), yellow=[(1001, 648, 229, 55)])
    disabled = frame(
        ("邮件数", 276, 655), ("一键领取", 1135, 659), grey=[(1001, 648, 229, 55)], icons=[("home", 175, 16)]
    )
    p = Port([bridge_frame, mail, disabled, bridge_frame])
    r = Runner(Config(), Switches(), lambda *a: None, directory=tmp_path)
    r.log_path.parent.mkdir()
    r.controls = r.window = r.camera = p
    r.code = "mail"
    r.delay = lambda n: None
    monkeypatch.setattr("bh3.run.Frame", lambda f: f)
    assert "无更多" in r.run_mission()
    assert len(p.actions) == 3 and p.index == 3


def test_stop_before_frame(tmp_path):
    flags = Switches()
    flags.stop.set()
    r = Runner(Config(), flags, lambda *a: None, directory=tmp_path)
    r.code = "coins"
    with pytest.raises(Interrupted):
        r.run_mission()
