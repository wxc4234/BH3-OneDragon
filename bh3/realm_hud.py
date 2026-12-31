# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""PC Realm HUD zones. Do not treat movement, menus or a portal as a combat target."""

from __future__ import annotations

from dataclasses import replace

import cv2
import numpy as np

from .battle import has_health_bar

GAUGE = (1007, 477, 92, 30)
F_KEY = (1041, 564, 17, 11)
L_KEY = (1025, 657, 17, 11)
RING = (985, 626, 100, 28)
F_BUTTON = (1009, 493, 80, 72)


def pause_button(f):
    """Only the PC Realm report, with three distinct buttons in the expected order."""
    if not (
        f.text("^往世乐土$", (0, 105, 219, 92), 0.81)
        and f.text("^战况报告$", (0, 192, 226, 70), 0.81)
        and f.text("^放弃并结算$", (242, 631, 329, 68), 0.81)
        and f.text("^放弃战斗$", (587, 631, 329, 68), 0.81)
        and pause_colors(f)
    ):
        return None
    if f.text(
        "是否|确认|失败|复活|重试|重新开始|重新挑战|支付|购买|消耗水晶|直接结算|退出战斗", (0, 0, 1280, 699)
    ):
        return None
    return f.text("^继续战斗$", (974, 632, 268, 64), 0.88)


def pause_colors(f):
    # J is also the hotkey to abandon a run on this menu. Check every fast frame.
    return f.yellow((937, 634, 315, 60), 8300) and f.color(
        (251, 634, 660, 60), (233, 96, 71), (255, 172, 155), 13800
    )


def lite_field(f):
    return bool(
        f.text("减负层", (57, 0, 357, 72), 0.69)
        and f.match("pause", (0, 0, 188, 152), 0.78)
        and (f.text("支援", (1080, 177, 194, 245), 0.72) or f.text("得分", (2, 76, 236, 89), 0.7))
        and has_health_bar(f)
    )


def reading(f, expr, roi, *, single=False):
    return f.text(expr, roi, 0.70) or f.local_text(expr, roi, single=single, confidence=0.73)


def key_badge(f, key, roi):
    if hit := reading(f, "^" + key + "$", roi, single=True):
        return hit
    x, y, w, h = roi
    return f.local_text("^" + key + "$", (x + 3, y, w - 6, h), single=True, confidence=0.66)


def full_charge(f):
    return bool(reading(f, "^600/600$", GAUGE))


def skill_lit(f):
    # The L ring can glow below F and the charge text sits above it.
    # Require orange and white inside the F disk itself on the same frame.
    return (
        f.color(F_BUTTON, (222, 135, 9), (255, 238, 112), 150)
        and f.color((1023, 506, 52, 47), (215, 211, 220), (255, 255, 255), 164)
        and f.color((1019, 504, 61, 49), (222, 135, 9), (255, 238, 112), 72)
    )


def mech_attack(f):
    """The PC mech moves J towards the centre and replaces E/Q with one glowing circle."""
    tile = f.crop((1080, 544, 140, 140))
    cyan = cv2.inRange(tile, (201, 154, 0), (255, 255, 177))
    cv2.circle(cyan, (70, 70), 42, 0, -1)
    # Require arcs in multiple quadrants. A nearby normal skill or a single
    # flash of the scenery cannot establish mech mode.
    if sum(cv2.countNonZero(cyan[y : y + 70, x : x + 70]) >= 125 for y in (0, 70) for x in (0, 70)) < 3:
        return False
    centre = tile[43:97, 43:97]
    return np.count_nonzero(cv2.inRange(centre, (202, 202, 202), (255, 255, 255))) >= 156


def normal_buttons(f):
    # During the mech sequence J moves from (1203, 700) to (1149, 672).
    return bool(
        key_badge(f, "J", (1195, 695, 17, 11))
        or key_badge(f, "E", (1111, 622, 17, 11))
        or key_badge(f, "Q", (1199, 592, 17, 11))
    )


def pc_mech(f, hud):
    # The normal weapon button also has cyan arcs. Check the new key position.
    return bool(
        (hud.mech or mech_attack(f)) and key_badge(f, "J", (1141, 666, 17, 12)) and not normal_buttons(f)
    )


def ult_lit(f):
    area = (1176, 523, 62, 62)
    return bool(
        f.color(area, (241, 141, 37), (255, 224, 169), 370)
        and f.color(area, (244, 235, 205), (255, 255, 255), 310)
    )


def refresh_stock(f):
    # After a clear, E is replaced by the limited portal reroll counter.
    roi = (1091, 602, 60, 25)
    return f.text(r"^[0-3]/3$", roi, 0.71) or f.local_text(
        r"^[0-3]/3$", (1105, 609, 31, 15), single=True, confidence=0.67
    )


def disabled_dodge(f):
    """Locate the white slashed circle on K even when a portal shows through the J icon."""
    white = cv2.inRange(f.crop((1060, 629, 108, 85)), (217, 217, 217), (255, 255, 255))
    if not 350 <= cv2.countNonZero(white) <= 4250:
        return False
    # The K button shifts left on the PC travel HUD. Match its glyph, not its background.
    for radius in (22, 21, 23, 20):
        glyph = np.zeros((55, 55), np.uint8)
        cv2.circle(glyph, (27, 27), radius, 255, 5)
        delta = round(radius * 0.707)
        cv2.line(glyph, (27 - delta, 27 + delta), (27 + delta, 27 - delta), 255, 5)
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(white, glyph, cv2.TM_CCOEFF_NORMED))
        if score >= 0.70:
            centre = white[y + 16 : y + 39, x + 16 : x + 39]
            diagonal = np.fliplr(centre)
            if sum(np.count_nonzero(np.diag(diagonal, k)) for k in (-1, 0, 1)) >= 46:
                return True
    return False


def arrow_profile(f):
    """Two white curved arrows above E. The 3/3 text can be lost in bright floor cracks."""
    icon = cv2.inRange(f.crop((1099, 560, 41, 41)), (210, 210, 210), (255, 255, 255))
    yy, xx = np.ogrid[-20:21, -20:21]
    radius = xx * xx + yy * yy
    white = icon > 0
    band = white & (radius >= 9 * 9) & (radius <= 19 * 19)
    return (
        np.count_nonzero(band),
        np.count_nonzero(white & (radius < 8 * 8)),
        [np.count_nonzero(band[y : y + 20, x : x + 20]) for y in (0, 21) for x in (0, 21)],
    )


def refresh_arrows(f):
    area, centre, quadrants = arrow_profile(f)
    return 150 <= area <= 589 and centre < 76 and min(quadrants) >= 18


def travel_hud(f):
    if not (
        f.text("得分|抵达层数", (0, 0, 340, 145), 0.68)
        and f.match("pause", (0, 0, 164, 124), 0.78)
        and has_health_bar(f)
    ):
        return False
    dodge = disabled_dodge(f)
    attack = bool(f.match("attack_off", (1058, 593, 208, 127), 0.55, scales=(1.0, 0.93, 0.86, 1.07, 0.8)))
    return bool((dodge or attack) and (refresh_stock(f) or (dodge and attack and refresh_arrows(f))))


def health_width(f):
    """Width of the PC cyan player HP bar, ignoring segment dividers and the trailing damage flash."""
    patch = f.crop((366, 664, 480, 10))
    b, g, r = cv2.split(patch)
    cyan = (b > 165) & (g > 135) & (b.astype(np.int16) - r > 60) & (g.astype(np.int16) - r > 34)
    band = (cyan.sum(axis=0) >= 6).astype(np.uint8)[None, :]
    if band[0, :8].sum() < 5:
        return None
    filled = cv2.morphologyEx(band, cv2.MORPH_CLOSE, np.ones((1, 7), np.uint8))[0]
    width = int(filled.argmin()) if not filled.all() else len(filled)
    return width if width >= 9 else None


def blue_warning(f):
    """Rapid blue/white strike across the player area, without reading persistent HUD effects."""
    patch = f.crop((346, 232, 535, 342))[::4, ::4]
    b, g, r = cv2.split(patch)
    blue = (b > 207) & (g > 128) & (b.astype(np.int16) - r > 67)
    white = (r > 222) & (b > 241) & (g > 221)
    return float(blue.mean()), float(white.mean())


class DodgeWatch:
    """Retain brief cues until the next usable input frame. Drop them at every scene change."""

    def __init__(self):
        self.hp = None
        self.previous = None
        self.last = -10.0
        self.pending_until = -10.0
        self.cue = ""

    def sample(self, f, now, *, red=False):
        if now - self.last > 1.1:
            self.hp = self.previous = None
        hp = health_width(f)
        blue, white = blue_warning(f)
        reason = ""
        if hp is not None and self.hp is not None and self.hp - hp >= 5:
            reason = "生命下降"
        elif red:
            reason = "红色预警"
        elif (
            self.previous is not None
            and now - self.last < 0.42
            and blue - self.previous[0] > 0.045
            and white - self.previous[1] > 0.016
        ):
            reason = "近身蓝白冲击"
        if hp is not None:
            self.hp = hp
        self.last = now
        self.previous = blue, white
        if reason and (now > self.pending_until or reason == "生命下降"):
            self.cue = reason
            self.pending_until = now + 0.67
        return self.cue if now <= self.pending_until else ""

    def clear(self):
        self.cue = ""
        self.pending_until = -10.0


def field_info(f):
    from .config import REALM_DOORS
    from .doors import detect, flanked, portal_shapes
    from .realm_arena import ground_step, platform, violet_platform
    from .realm_shop import field_coins

    output = []
    for label, present in (
        ("减负层", lite_field(f)),
        ("近门分列两侧", flanked(f)),
        ("机甲普攻", mech_attack(f)),
        ("常规 E/J", normal_buttons(f)),
        ("传送门刷新次数", refresh_stock(f)),
        ("传送门刷新箭头", refresh_arrows(f)),
        ("战后找门界面", travel_hud(f)),
        ("闪避已禁用", disabled_dodge(f)),
        ("攻击禁用", f.match("attack_off", (1058, 593, 208, 127), 0.55, scales=(1.0, 0.93, 0.86, 1.07, 0.8))),
        ("层数标签", f.text("抵达层数|减负层", (0, 0, 391, 90))),
        ("暂停键", f.match("pause", (0, 0, 188, 152), 0.78)),
        ("生命条", has_health_bar(f)),
        ("助战能量已满", full_charge(f)),
        ("助战图标已亮", skill_lit(f)),
        ("星环满能", reading(f, r"^150/150$", RING)),
        ("助战键 F", key_badge(f, "F", F_KEY)),
        ("星环键 L", key_badge(f, "L", L_KEY)),
    ):
        if present:
            output.append(label)
    if (hp := health_width(f)) is not None:
        output.append(f"当前生命条约 {hp / 480:.0%}")
    for symbol in (
        "前往",
        "下一层",
        "传送",
        "强敌",
        "首领",
        "商店",
        "刻印",
        "抵达层数",
        *REALM_DOORS.split(),
    ):
        hit = f.text(symbol, (0, 0, 1280, 579), 0.6)
        if hit:
            output.append(f"{symbol}（{hit.xy[0]}, {hit.xy[1]} · {hit.score:.0%}）")
    if travel_hud(f) and (coins := field_coins(f)) is not None:
        output.append(f"关内银币 {coins}")
    if travel_hud(f) and (ground := platform(f)):
        output.append(f"场地边缘高度 {ground.left}、{ground.right} · " + ground_step(ground, 0).note)
    if travel_hud(f) and (rim := violet_platform(f)):
        output.append(
            f"紫色地面边缘 {rim.left}、{rim.right} · 空地 {rim.left_area}%、{rim.right_area}% · 宝箱色块 {rim.chest}"
        )
    shapes = portal_shapes(f)
    if shapes:
        output.append("门徽位置和尺寸 " + "、".join(f"{x}（{w}×{h}）" for x, w, h in shapes[:5]))
    for d in detect(f)[:6]:
        output.append(f"{d.kind}（{d.x}, {d.y} · {d.w} × {d.h} · {d.score:.0%}）")
    return output


def charge(f):
    hit = reading(f, r"^\d{1,3}/600$", GAUGE)
    if hit:
        value = int(hit.label.split("/")[0])
        if value <= 600:
            return value
    return None


class RealmSkills:
    """Keep the 600-point Realm skill separate from the Valkyrie's Astral Ring."""

    def __init__(self, keys):
        self.keys = dict(keys)
        self.f_key = False
        self.l_key = False
        self.ring = False
        self.last_press = None
        self.attempts = self.spent = 0
        self.mech = False
        self.mech_actions = 0
        self.normal_reads = 0
        self.saw_mech = False
        self.ultimate = False
        self.danger = DodgeWatch()
        self.dodges = 0
        self.enemy_until = -10.0

    def reset_floor(self):
        self.mech = self.saw_mech = self.ring = self.ultimate = False
        self.danger = DodgeWatch()
        self.enemy_until = -10.0
        self.normal_reads = 0

    def enter_mech(self, log):
        if not self.mech:
            self.mech = True
            self.normal_reads = 0
            log("千星开环 · 开始连续点按 " + self.keys["attack"])

    def observe_mech(self, f, hud, log, *, slow=False):
        if not slow:
            return
        self.ultimate = ult_lit(f) and bool(key_badge(f, "Q", (1199, 592, 17, 11)))
        if pc_mech(f, hud):
            if not self.saw_mech:
                log("已核对机甲专用 J 键位置")
            self.enter_mech(log)
            self.saw_mech = True
            self.normal_reads = 0
        elif self.mech:
            self.normal_reads = self.normal_reads + 1 if normal_buttons(f) else 0
            if self.normal_reads >= 2:
                log(
                    "常规 E/J 已恢复 · 结束机甲连按"
                    if self.saw_mech
                    else "常规按键仍在 · 未核实机甲，返回常规出招"
                )
                self.mech = self.saw_mech = False
                self.normal_reads = 0

    def note_press(self, energy):
        self.f_key = True
        self.attempts += 1
        self.last_press = energy

    def observe(self, f, now, *, fighting, log):
        # Called from the slow scan, when no movement or skill key is held.
        if fighting:
            self.enemy_until = now + 1.45
        if not self.f_key and key_badge(f, "F", F_KEY):
            self.f_key = True
        if not self.l_key and key_badge(f, "L", L_KEY):
            self.l_key = True
            if self.keys.get("ring") == "F":
                self.keys["ring"] = "L"
                log("本局已区分 F 助战与 L 星之环，不修改其他玩法的键位")
        energy = charge(f) if self.last_press is not None else None
        if energy is not None and self.last_press is not None and energy < self.last_press:
            self.spent += 1
            log(f"F 技能能量已下降 · {self.last_press} → {energy}/600")
            self.last_press = None
        self.ring = bool(self.l_key and reading(f, r"^150/150$", RING) and (fighting or normal_buttons(f)))

    def tick(self, rotation, hud, now, controls, log, *, frame=None):
        vita = rotation.team.style == "千星开环"
        ring = self.keys["ring"] != "F" and (self.ring or hud.ring)
        mech = self.mech if vita else hud.mech
        cue = ""
        if (
            frame is not None
            and hud.live
            and not hud.disabled
            and not mech
            and rotation.team.auto_dodge
            and now <= self.enemy_until
        ):
            cue = self.danger.sample(frame, now, red=hud.threat)
        else:
            self.danger.clear()
        state = replace(
            hud,
            threat=bool(cue) if frame is not None else hud.threat,
            ring=ring,
            mech=mech,
            ultimate=self.ultimate if vita else hud.ultimate,
        )
        beat = rotation.tick(state, now, controls, self.keys)
        if beat and beat.key == "dodge":
            self.dodges += 1
            self.danger.clear()
            log(f"闪避 · {cue or '战斗策略'} · 已按下 {self.keys['dodge']} · 第 {self.dodges} 次")
        elif beat and beat.key == "ring":
            self.ring = False
            log("星之环 · 已按下 " + self.keys["ring"])
            if vita:
                self.enter_mech(log)
        elif beat and vita and beat.key in ("first", "second", "weapon", "ultimate"):
            kind = {"first": "支援", "second": "支援", "weapon": "武器技", "ultimate": "必杀技"}[beat.key]
            log(kind + " · 已按下 " + self.keys[beat.key])
        elif beat and beat.key == "attack" and vita and self.mech:
            self.mech_actions += 1
            if self.mech_actions == 1 or self.mech_actions % 20 == 0:
                log(f"机甲阶段 · 已点按 {self.keys['attack']} {self.mech_actions} 次")
        return beat
