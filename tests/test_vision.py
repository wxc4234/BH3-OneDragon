# SPDX-License-Identifier: LicenseRef-MITNC-1.0
import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from bh3.config import Config
from bh3.flow import Mission
from bh3.inspect import identify
from bh3.vision import Frame, canonical, template


def screen(text):
    im = Image.new("RGB", (1280, 720), (47, 64, 96))
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 25)
    for x, y, s in text:
        draw.text((x, y), s, font=font, fill=(255, 255, 255))
    return np.ascontiguousarray(np.array(im)[:, :, ::-1])


def test_scale_and_bad_ratio():
    assert canonical(np.zeros((1440, 2560, 3), np.uint8)).shape == (720, 1280, 3)
    with pytest.raises(ValueError):
        canonical(np.zeros((1080, 2560, 3), np.uint8))


@pytest.mark.parametrize("factor", [1.0, 1.5, 2.0])
def test_live_like_signin(factor):
    pixels = screen([(538, 7, "十二月 签到奖励"), (38, 96, "每日签到"), (54, 168, "月卡福利")])
    im = Image.fromarray(pixels[:, :, ::-1])
    d = ImageDraw.Draw(im)
    d.rectangle((630, 645, 865, 707), fill=(255, 225, 75))
    d.text((731, 655), "领取", font=ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 28), fill=(20, 28, 43))
    frame = Frame(cv2.resize(np.array(im)[:, :, ::-1], None, fx=factor, fy=factor))
    assert identify(frame) == "每日签到"
    step = Mission("login", Config()).decide(frame)
    assert step.tag == "signin" and 637 < step.point[0] < 865


def test_dangerous_overlay_on_real_icons():
    pixels = screen([(450, 237, "是否消耗水晶购买体力"), (705, 477, "确认购买"), (31, 588, "家园小队")])
    t, _ = template("coin")
    pixels[102 : 102 + t.shape[0], 303 : 303 + t.shape[1]] = t
    frame = Frame(pixels)
    assert Mission("coins", Config()).decide(frame).op == "stop"


def test_no_input_during_xiaomi_login():
    frame = Frame(screen([(490, 294, "请扫码登录"), (511, 449, "点击刷新二维码")]))
    assert Mission("login", Config()).decide(frame).op == "login"
