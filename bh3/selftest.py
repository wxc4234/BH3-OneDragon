# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Offline integrity and smoke checks. No connection to the game."""

import json
from hashlib import sha256

import cv2
import numpy as np

from .config import ACTIVITY_GOAL, TASKS, Config
from .doors import WEIGHTS, detect
from .flow import Mission
from .paths import RES
from .vision import Frame, Hit, engine, template

OCR_DIGESTS = {
    "det.onnx": "d73e0058b7a8086bbd57f3d10b8bcd4ff95363f67e06e2762b5e814fe9c9410e",
    "rec.onnx": "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634",
    "ppocrv6_dict.txt": "b5f2bfe2bdd9448429e3e82b51c789775d9b42f2403d082b00662eb77e401c5d",
}


def check():
    manifest = json.loads((RES / "templates.json").read_text(encoding="utf8"))
    files = manifest["files"]
    for alias, info in files.items():
        data = (RES / "templates" / (alias + ".png")).read_bytes()
        if sha256(data).hexdigest() != info["sha256"]:
            raise ValueError("模板校验不通过 " + alias)
        template(alias)
    for name, digest in OCR_DIGESTS.items():
        if sha256((RES / "ocr" / name).read_bytes()).hexdigest() != digest:
            raise ValueError("OCR 校验不通过 " + name)
    ocr = engine()
    for alias, expected in (("attack", "出击"), ("activity_end", "请明日再来")):
        words = ocr.read(template(alias)[0])
        if not any(w.label == expected and w.score > 0.85 for w in words):
            raise ValueError("OCR 自检失败")
    config = Config()
    config.validate()
    dark = Frame(np.zeros((720, 1280, 3), np.uint8), words=[])
    if any(Mission(code, config).decide(dark).op in {"click", "walk", "key"} for code in TASKS):
        raise RuntimeError("空白帧触发了操作")
    protected = Frame(dark.img, words=[Hit("确认购买", (520, 263, 101, 48))])
    if any(Mission(code, config).decide(protected).op != "stop" for code in TASKS):
        raise RuntimeError("购买确认保护失效")
    title = Hit("点击任意处进入游戏", (528, 517, 226, 40))
    entry = Mission("login", config)
    entry.entry_only = True
    if entry.decide(Frame(dark.img, words=[title])).tag != "enter":
        raise RuntimeError("登录后入口识别失败")
    challenge = Frame(dark.img, words=[title, Hit("请扫码登录", (516, 341, 140, 32))])
    if entry.decide(challenge).op != "login" or not challenge.scan().private:
        raise RuntimeError("登录等待或悬浮隐私保护失效")
    counter = dark.img.copy()
    counter[217:279, 570:740] = (75, 225, 255)
    words = [Hit("每日历练值", (210, 663, 129, 31)), Hit("领取", (620, 231, 52, 28))]
    daily = Mission("daily", config)
    for amount, expected in [(ACTIVITY_GOAL - 1, "daily_claim"), (ACTIVITY_GOAL, "finish")]:
        screen = Frame(counter, words=[*words, Hit(str(amount), (214, 604, 76, 39))])
        if daily.decide(screen).tag != expected:
            raise RuntimeError("每日历练值停止线失效")
    board = dark.img.copy()
    icon, _ = template("ow_board_hq")
    board[580 : 580 + icon.shape[0], 11 : 11 + icon.shape[1]] = icon
    board[533:588, 1042:1249] = (75, 225, 255)
    adventure = Mission("adventure", config)
    for n, expected in [(3, "unconfirmed"), (1, "ow_lite")]:
        screen = Frame(
            board, words=[Hit(f"待完成{n}/5", (717, 96, 119, 31)), Hit("一键减负", (1086, 546, 116, 34))]
        )
        if n == 3:
            adventure.commit(adventure.decide(screen))
        if adventure.decide(screen).tag != expected:
            raise RuntimeError("冒险委托单项减负保护失效")
    menu = [
        Hit("出击", (525, 88, 55, 33)),
        Hit("挑战", (698, 86, 60, 36)),
        Hit("往世乐土", (451, 619, 104, 39)),
        Hit("万象虚境", (850, 619, 100, 35)),
        Hit("挑战书:10/10", (1098, 622, 126, 29)),
    ]
    for code in ("realm", "realm_open", "realm_reward"):
        mission = Mission(code, config)
        target = mission.decide(Frame(dark.img, words=menu))
        if target.tag != "er_open" or target.point != (503, 638):
            raise RuntimeError("出击菜单挑战书计数干扰了乐土入口")
        modal = Frame(dark.img, words=[*menu, Hit("使用挑战书", (530, 320, 115, 35), 0.86)])
        if mission.decide(modal).op != "stop":
            raise RuntimeError("未拦截乐土入口上方的挑战书提示")
    deep = Frame(dark.img, words=[Hit("深层序列", (80, 36, 150, 30)), Hit("普通战斗", (1090, 538, 100, 36))])
    saved = Frame(
        dark.img,
        words=[
            Hit("当前挑战进度", (678, 145, 221, 35)),
            Hit("继续挑战", (922, 508, 110, 42)),
            Hit("直接结算", (672, 508, 110, 42)),
        ],
    )
    shallow = Frame(
        dark.img, words=[Hit("浅层序列", (80, 36, 150, 30)), Hit("开始战斗", (1090, 538, 100, 36))]
    )
    for page, tag in ((deep, "er_normal"), (saved, "er_continue")):
        if (
            Mission("realm", config).decide(page).tag != tag
            or Mission("realm_open", config).decide(page).op != "done"
        ):
            raise RuntimeError("深层序列入口保护失效")
    setup = Mission("realm", config)
    tick, _ = template("er_buff_check")
    for selected, expected, pos in (
        (0, "er_buff", (1186, 425)),
        (1, "er_buff", (1186, 486)),
        (2, "er_lite", (931, 567)),
    ):
        view = dark.img.copy()
        words = [*deep.words, Hit("减负战斗", (868, 546, 126, 43))]
        for i, y in enumerate((425, 486)):
            words.append(Hit("15", (108, y - 15, 33, 30)))
            if i < selected:
                view[y - 15 : y - 15 + tick.shape[0], 1173 : 1173 + tick.shape[1]] = tick
            else:
                cv2.rectangle(view, (1166, y - 19), (1207, y + 21), (51, 49, 44), 2)
        action = setup.decide(Frame(view, words))
        if action.tag != expected or action.point != pos:
            raise RuntimeError("两项 15 负荷增益或减负战斗自检失败")
        setup.commit(action)
    if Mission("realm", config).decide(shallow).op != "stop":
        raise RuntimeError("浅层入口保护失效")
    extra = "可选传送门模型未安装"
    if WEIGHTS.is_file():
        if detect(dark):
            raise RuntimeError("空白画面出现传送门误识别")
        extra = "乐土传送门模型校验与推理通过"
    return f"离线自检通过 · {len(files)} 张模板 · 中文 OCR · {len(TASKS)} 项任务 · 登录与扫码保护通过 · 600 即停与单笔委托通过 · 深层序列入口、15 + 15 和减负战斗通过 · 空白帧无点击 · 购买保护通过 · {extra}"
