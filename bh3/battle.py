# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Battle HUD evidence, interruptible action sequences and priority reactions.

One tick can start at most one hold. The caller checks a fresh frame between ticks.
No synthetic key is held during OCR, on a menu, or when the HUD disappears.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np

from .config import Team
from .vision import Frame


@dataclass(frozen=True)
class Beat:
    key: str
    hold: int = 55
    rest: int = 95


# Timings are in milliseconds. Labels are finite, never shell commands or raw key names.
BEATS = {
    "普攻": Beat("attack", 55, 90),
    "蓄力": Beat("attack", 560, 160),
    "武器技": Beat("weapon", 70, 215),
    "必杀": Beat("ultimate", 105, 270),
    "长按必杀": Beat("ultimate", 480, 300),
    "长按武器": Beat("weapon", 650, 230),
    "闪避": Beat("dodge", 62, 215),
    "开环": Beat("ring", 70, 260),
    "切一": Beat("first", 65, 300),
    "切二": Beat("second", 65, 300),
    "前进": Beat("forward", 450, 60),
    "左移": Beat("left", 220, 50),
    "右移": Beat("right", 220, 50),
    "后退": Beat("back", 220, 50),
    "跳跃": Beat("jump", 65, 200),
    "助战": Beat("support", 65, 240),
    "等待": Beat("", 200, 0),
}


def parse_combo(text: str) -> tuple[Beat, ...]:
    if len(text) > 1024:
        raise ValueError("连招过长")
    result = []
    for part in re.split(r"[\s,，、→]+", text.strip()):
        m = re.fullmatch(r"([\u4e00-\u9fff]+)(?:[:：](\d{1,4}))?(?:\*(\d{1,2}))?", part)
        if not m or m[1] not in BEATS:
            raise ValueError(f"未识别的动作“{part[:20]}”，可用 普攻*4 蓄力:520 等待:300")
        beat = BEATS[m[1]]
        hold = int(m[2] or beat.hold)
        n = int(m[3] or 1)
        if not 30 <= hold <= 2000 or not 1 <= n <= 20 or len(result) + n > 100:
            raise ValueError("按住时长应在 30–2000 ms，重复 1–20 次，总动作不超过 100 个")
        result.extend([Beat(beat.key, hold, beat.rest)] * n)
    if not any(b.key for b in result):
        raise ValueError("连招至少需要一个有效动作")
    return tuple(result)


ROTATIONS = {
    "均衡轮换": "武器技 普攻*5 蓄力 必杀 普攻*4 切一 武器技 普攻*4 必杀 蓄力 切二 武器技 普攻*6 开环 必杀 蓄力 普攻*3",
    "单人持续": "武器技 普攻*6 蓄力 普攻*4 必杀 普攻*6 武器技 蓄力 普攻*4 开环",
    "蓄力爆发": "普攻*3 蓄力:760 武器技 蓄力:850 必杀 普攻*3 蓄力:900 开环",
    "武器优先": "武器技 普攻*3 武器技 普攻*4 长按必杀 武器技 普攻*3 开环",
    "不开环": "武器技 普攻*6 蓄力 必杀 普攻*5 切一 武器技 普攻*5 切二 普攻*6 蓄力",
    "识别角色": "武器技 普攻*5 蓄力 必杀 普攻*4 切一 普攻*4 切二",
    "千星开环": "武器技 普攻*5 蓄力:550 普攻*5 必杀 武器技 普攻*5",
    "孑遗千星": "武器技 蓄力:560 普攻*5 必杀 普攻*6 蓄力:530",
    "浮生·渡尘之羽": "普攻*6 蓄力:540 普攻*5 武器技 普攻*5",
    "嗨♪爱愿妖精": "武器技 普攻*4 蓄力:500 必杀 普攻*4 武器技 普攻*5",
    "真理之律者": "武器技 普攻*3 蓄力:580 必杀 普攻*5 蓄力:650 武器技",
    "炽愿吉星": "武器技 普攻*4 蓄力:580 必杀 普攻*5 蓄力:460",
}
SEQUENCES = {k: parse_combo(s) for k, s in ROTATIONS.items()}
ROLES = {
    "truth": "真理之律者",
    "vita": "孑遗千星",
    "hua": "浮生·渡尘之羽",
    "elysia": "嗨♪爱愿妖精",
    "spark": "炽愿吉星",
}


@dataclass(frozen=True)
class HUD:
    live: bool
    anchor: bool = False
    disabled: bool = False
    role: str = ""
    ultimate: bool = False
    ring: bool = False
    threat: bool = False
    gauge: bool = False
    hint: str = ""
    mech: bool = False
    charging: bool = False


def hp_numbers(f: Frame):
    roi = (317, 618, 590, 96)
    pattern = r"[1-9]\d{1,5}/[1-9]\d{1,5}"
    return bool(f.text(pattern, roi, 0.73))


def has_health_bar(f):
    # A bar is only supporting evidence. It must coincide with an in-game pause or objective icon.
    crop = f.crop((268, 596, 695, 121))
    b, g, r = cv2.split(crop)
    band = ((g > 138) & (g.astype(np.int16) - r > 32) & (b > 48)) | (
        (b > 160) & (b.astype(np.int16) - r > 58) & (g > 92)
    )
    band = cv2.morphologyEx(band.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 42), np.uint8))
    return np.count_nonzero(band) > 340 and band.sum(axis=1).max() >= 90


def red_warning(f):
    # An optional heuristic for incoming red cue arcs, restricted to the centre of the arena.
    roi = f.crop((370, 210, 540, 315))
    b, g, r = cv2.split(roi)
    mask = (r > 219) & (g < 103) & (b < 116)
    return float(mask.mean())


TEACHING = {
    "跳跃": "跳跃",
    "普通攻击": "普攻",
    "普攻": "普攻",
    "攻击": "普攻",
    "蓄力": "蓄力",
    "蓄力攻击": "蓄力",
    "长按攻击": "蓄力",
    "长按普攻": "蓄力",
    "分支攻击": "蓄力",
    "分支": "蓄力",
    "武器技": "武器技",
    "武器技能": "武器技",
    "武器主动": "武器技",
    "武器": "武器技",
    "必杀技": "必杀",
    "必杀": "必杀",
    "长按武器技能": "长按武器",
    "长按武器": "长按武器",
    "长按必杀": "长按必杀",
    "闪避": "闪避",
    "星环爆发": "开环",
    "星之环": "开环",
    "星之环爆发": "开环",
}
GUIDE_AREA = (178, 192, 936, 59)
GLOW_BUTTONS = {
    "跳跃": (1133, 497),
    "武器技": (1119, 582),
    "必杀": (1208, 554),
    "普攻": (1203, 650),
    "闪避": (1106, 672),
}


def white_panel(f):
    return f.color((330, 95, 777, 116), (237, 237, 237), (255, 255, 255), 33000)


def lesson_speech(f):
    return bool(
        white_panel(f)
        and f.match("pause", (0, 0, 140, 113), 0.77)
        and f.text("确认.*下一步|下一句|下一步.*下一句", (359, 677, 408, 43), 0.65)
        and f.text(
            "攻击|普通状态|能量|闪避|必杀|武器|技能|孑遗|跳跃|战斗|练习|教学|完成|结束|伤害|星之环|分支|灵识|强化状态|试试",
            (267, 58, 917, 218),
            0.68,
        )
        and not f.text("是否|重试|复活|退出关卡|确定要|充值|购买|账号|密码|验证码|放弃|暂停菜单")
    )


def guide_scores(f):
    """Cyan circle around the next instruction. Ignore already completed steps."""
    import re

    def cyan(x, y, w, h):
        patch = f.crop((x, y, w, h))
        return cv2.countNonZero(cv2.inRange(patch, (211, 150, 12), (255, 255, 157)))

    result = []
    for hit in f.words:
        if not hit.inside(GUIDE_AREA) or hit.score < 0.65:
            continue
        text = re.sub("[^一-龥]", "", hit.label)
        if text in TEACHING:
            x, y = hit.xy
            result.append((TEACHING[text], cyan(x - 38, y - 80, 76, 67), x, y))
    return result


def glow_scores(f):
    scores = {}
    for name, (x, y) in GLOW_BUTTONS.items():
        # Outer bright cyan band persists during animations. The inner skill icon
        # and its changing cooldown number must not affect the score.
        y0 = max(0, y - 81)
        x0 = max(0, x - 81)
        bgr = f.crop((x0, y0, 162, 162))
        mask = cv2.inRange(bgr, (212, 144, 0), (255, 255, 147))
        cv2.circle(mask, (x - x0, y - y0), 43, 0, -1)
        circle = np.zeros_like(mask)
        cv2.circle(circle, (x - x0, y - y0), 81, 255, -1)
        scores[name] = cv2.countNonZero(mask & circle)
    return scores


def teaching_hint(f):
    candidates = guide_scores(f)
    glow = glow_scores(f)
    key = max(glow, key=glow.get)
    if candidates:
        word, count, _, _ = max(candidates, key=lambda t: t[1])
        if count >= 245:
            return word
    if (
        glow[key] > 2600
        and glow[key] > 1.5 * sorted(glow.values())[-2]
        and (candidates or f.text("状态|教学|攻击|释放|跳跃|技能", (10, 212, 361, 264)))
    ):
        return key
    return ""


class Tutorial:
    """Use the moving cyan prompt first, re-read Chinese captions in idle frames."""

    def __init__(self):
        self.checked = -10.0
        self.current = ""
        self.last_lit = -10.0

    def read(self, f, now):
        scores = glow_scores(f)
        lit = max(scores, key=scores.get)
        if scores[lit] > 3250 and scores[lit] > 1.55 * sorted(scores.values())[-2]:
            self.last_lit = now
            if not (self.current == "长按武器" and lit == "武器技") and not (
                self.current == "蓄力" and lit == "普攻"
            ):
                self.current = lit
        elif now - self.last_lit > 0.45:
            self.current = ""
        if now - self.checked >= 1.45 or (not self.current and now - self.checked > 0.61):
            self.checked = now
            hint = teaching_hint(f)
            if hint:
                self.current = hint
                self.last_lit = now
        return self.current


class HudReader:
    def __init__(self):
        self.last_role = ""
        self.last_role_check = -10.0
        self.last_visual = -10.0
        self.signals = (False,) * 5
        self.last_red = None
        self.last_number = -100.0
        self.number_seen = -100.0

    def scan(self, f: Frame, now: float, permit_ocr: bool = False, detect_role: bool = True) -> HUD:
        pause = f.match("pause", (0, 0, 200, 146), 0.77, scales=(1.0, 0.92, 1.08))
        objective = f.icon("abyss_hud|arena_hud", (0, 39, 130, 173), 0.84) if not pause else None
        if not (pause or objective):
            self.number_seen = -100.0
            self.last_red = None
            self.last_role = ""
            self.last_visual = -10.0
            return HUD(False)
        if white_panel(f) and not has_health_bar(f):
            return HUD(False, True, True)
        if f.match("attack_off", (1128, 564, 152, 156), 0.77, scales=(1.0, 0.9, 1.1, 0.82, 1.18)):
            return HUD(False, True, True)
        if now - self.last_role_check > 0.65 and detect_role:
            self.last_role_check = now
            self.last_role = ""
            for alias, name in ROLES.items():
                if f.match(
                    alias, (1146, 578, 134, 142), 0.78, scales=(0.64, 0.62, 0.66, 0.68, 0.72, 0.8, 1.0, 0.9)
                ):
                    self.last_role = name
                    break
        active = bool(has_health_bar(f) or f.match("dodge_hud", (937, 416, 229, 198), 0.79) or self.last_role)
        if not active and permit_ocr and now - self.last_number > 0.75:
            self.last_number = now
            if hp_numbers(f):
                self.number_seen = now
        if not active and now - self.number_seen > 0.95:
            return HUD(False, True)
        red = red_warning(f)
        danger = self.last_red is not None and red > 0.009 and red - self.last_red > 0.006
        self.last_red = red
        ring = ultimate = gauge = False
        if now - self.last_visual > 0.22:
            self.last_visual = now
            ring = bool(f.icon("ring|elf|elysia_ring", (944, 514, 185, 195), 0.82))
            ultimate = bool(f.icon("hua_ult|hua_ring|elysia_ult", (1107, 409, 173, 222), 0.82))
            gauge = bool(f.match("vita_gauge", (289, 540, 642, 147), 0.85, scales=(1.0, 0.8, 0.65)))
            mech = bool(f.match("vita_mech", (431, 570, 186, 120), 0.84, scales=(1.0, 0.9, 0.8, 0.64)))
            charge = bool(f.match("vita_build", (314, 546, 569, 113), 0.86, scales=(1.0, 0.9, 0.8, 0.64)))
            self.signals = ring, ultimate, gauge, mech, charge
        ring, ultimate, gauge, mech, charge = self.signals
        return HUD(
            True, True, False, self.last_role, ultimate, ring, danger, gauge, mech=mech, charging=charge
        )


class Rotation:
    """A clock-driven action planner. The game input adapter is injected by the runner."""

    def __init__(self, team: Team):
        self.team = team
        self.base = parse_combo(team.combo) if team.style == "自定义" else SEQUENCES[team.style]
        self.seq = self.base
        self.idx = 0
        self.last: dict[str, float] = {}
        self.last_role = ""
        self.was_active = False
        self.approached = False
        self.confirmed = 0
        self.held: Beat | None = None
        self.release_at = 0.0
        self.ready_at = 0.0
        self.moves = 0
        self.burst = []

    def interrupt(self, controls):
        controls.release()
        self.held = None
        self.burst.clear()
        self.confirmed = 0
        self.was_active = False

    def next(self, hud: HUD, now: float):
        def ready(key, seconds):
            return now - self.last.get(key, -100.0) >= seconds

        if self.team.style == "识别角色" and self.last_role != hud.role:
            self.last_role = hud.role
            self.seq = SEQUENCES.get(hud.role, self.base)
            self.idx = 0
        if hud.hint and hud.hint in BEATS:
            if hud.hint == "跳跃" and not ready("jump", 1.2):
                return BEATS["普攻"]
            if hud.hint == "武器技" and not ready("weapon", 0.55):
                return BEATS["普攻"]
            return BEATS[hud.hint]
        if self.team.style == "千星开环" and hud.mech:
            # The mech has a single J attack. Never insert a queued ult, a dodge,
            # movement or a charge between its repeated attack prompts.
            self.approached = True
            self.burst.clear()
            return Beat("attack", 46, 36)
        if self.team.auto_dodge and hud.threat and ready("dodge", 1.65):
            return BEATS["闪避"]
        if self.team.approach and not self.approached:
            self.approached = True
            return BEATS["前进"]
        if self.team.style == "千星开环":
            if self.burst:
                return self.burst.pop(0)
            if hud.ring and ready("ring", 8) and ready("burst", 8):
                self.last["burst"] = now
                # Within ER the two team switches call the two stage supports.
                self.burst = [Beat("second", 65, 80), Beat("ring", 66, 40)]
                return Beat("first", 65, 80)
            if hud.ultimate and ready("ultimate", 2.6):
                return BEATS["必杀"]
            if hud.gauge and ready("weapon", 1.35):
                return Beat("weapon", 940, 180)
            if hud.charging and ready("weapon", 1.06):
                return BEATS["武器技"]
            if hud.charging or hud.gauge:
                return BEATS["普攻"]
        if self.team.style not in ("自定义", "千星开环"):
            if hud.ultimate and ready("ultimate", 2.0):
                return BEATS["必杀"]
            if hud.ring and self.team.style != "不开环" and ready("ring", 6.0):
                return BEATS["开环"]
            if hud.gauge and hud.role == "孑遗千星" and ready("weapon", 1.8):
                return BEATS["武器技"]
        beat = self.seq[self.idx]
        self.idx = (self.idx + 1) % len(self.seq)
        return beat

    def tick(self, hud: HUD, now: float, controls, keys: dict[str, str]):
        if not hud.live or hud.disabled:
            self.interrupt(controls)
            return None
        self.confirmed += 1
        if self.confirmed < 2:
            return None
        self.was_active = True
        evasive = (
            self.team.style == "千星开环"
            and self.team.auto_dodge
            and hud.threat
            and not hud.mech
            and now - self.last.get("dodge", -100.0) >= 1.65
        )
        if evasive and self.held and self.held.key in ("attack", "weapon", "forward"):
            # A cue may arrive just after a long charge began. Release before K.
            self.release_at = now
        if self.held:
            if now < self.release_at:
                return None
            if self.held.key:
                controls.key(keys[self.held.key], False)
            self.ready_at = now + self.held.rest / 1000
            self.held = None
        if not evasive and now < self.ready_at:
            return None
        beat = self.next(hud, now)
        if beat.key:
            controls.key(keys[beat.key], True)
            self.last[beat.key] = now
            self.moves += 1
        self.held = beat
        self.release_at = now + beat.hold / 1000
        return beat
