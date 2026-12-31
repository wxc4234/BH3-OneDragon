# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""PC portrait selector. Never use the order of portraits as a character identifier."""

from __future__ import annotations

import re

from .vision import Hit, normalize

CAPTION = (735, 563, 343, 65)
DETAILS = (835, 625, 221, 91)
CONFIRM = (1065, 631, 209, 80)
GRID = (10, 77, 509, 553)
BACK = (0, 0, 153, 87)


def role_pattern(name, *, numbered=False):
    name = normalize(name)
    part = r"[孑子了]遗千星" if name == "孑遗千星" else re.escape(name)
    return ("^1" if numbered else "^") + part + "$"


def portrait_picker(f):
    return bool(
        f.text("^角色详[情细]$", DETAILS, 0.80)
        and f.text("^确定队伍$", CONFIRM, 0.83)
        and (f.text("^快速编队$", (309, 5, 248, 74), 0.80) or f.text("^队伍增益$", (1046, 4, 234, 79), 0.80))
        and (f.text("排序$", (119, 630, 302, 90), 0.74) or f.text(r"^\d{1,2}级$", GRID, 0.77))
    )


def ready_confirm(f):
    button = f.text("^确定队伍$", CONFIRM, 0.86)
    if button and f.color(CONFIRM, (228, 139, 28), (255, 252, 152), 2600):
        return button
    return None


def slot_one(f, expected):
    """The PC footer may merge the slot index with the name or separate the two."""
    if not expected or f.text(r"^[23](?:\D|$)", CAPTION, 0.65):
        return None
    if hit := f.text(role_pattern(expected, numbered=True), CAPTION, 0.83):
        return hit
    name = f.text(role_pattern(expected), CAPTION, 0.83)
    if name:
        x, y, _, h = name.rect
        if f.text("^1$", (max(0, x - 53), y - 5, 55, h + 10), 0.76):
            return name
        if 839 <= x <= 875 and f.local_text("^1$", (828, 576, 30, 42), single=True, confidence=0.80):
            return name
    return None


def back_arrow(f):
    # PC has a white chevron above the Esc hint. The normal yellow back template is absent.
    esc = f.text("^Esc$", BACK, 0.77)
    if not esc or not (52 <= esc.xy[0] <= 86 and esc.xy[1] >= 65):
        return None
    white = (219, 219, 219)
    hi = (255, 255, 255)
    if (
        f.color((113, 35, 8, 9), white, hi, 18)
        and f.color((122, 28, 9, 8), white, hi, 12)
        and f.color((122, 43, 9, 8), white, hi, 12)
        and not f.color((124, 37, 8, 5), white, hi, 8)
    ):
        return Hit("back", (111, 27, 23, 24), esc.score)
    return None


def picker_info(f, expected):
    """Only report fixed UI labels, coordinates and confidence, never the OCR payload."""
    found = []
    for title, hit in (
        ("1 号位角色匹配", slot_one(f, expected)),
        ("目标姓名", f.text(role_pattern(expected), CAPTION, 0.68)),
        ("队长序号", f.text("^1$", CAPTION, 0.66)),
        ("局部序号", f.local_text("^1$", (828, 576, 30, 42), single=True, confidence=0.65)),
        ("左上箭头", back_arrow(f)),
        ("头像序号", f.text("^1$", GRID, 0.66)),
        ("返回键", f.text("^Esc$", BACK, 0.7)),
        ("确定队伍已点亮", ready_confirm(f)),
    ):
        if hit:
            x, y = hit.xy
            found.append(f"{title}（{x}, {y} · OCR {hit.score:.0%}）")
    return found


def slot_signature(f):
    """Small, in-memory averages only. Compare the *same* left portrait before and after the picker."""
    import cv2

    return cv2.resize(f.crop((65, 226, 122, 166)), (7, 10), interpolation=cv2.INTER_AREA).astype("int16")


def same_slot(signature, f):
    import numpy as np

    if signature is None:
        return False
    error = np.abs(signature - slot_signature(f))
    return float(error.mean()) < 15 and np.count_nonzero(error.max(axis=2) > 47) < 9


def verified_input(entry, d, f, *, allow_start):
    """Independent executor check for the PC-selector path. No keyboard, drag or fallback targets."""
    from .realm_entry import lite_party

    if d.op != "click" or not d.point or d.end or d.hold != 65:
        return False
    x, y = d.point
    if d.tag == "er_picker_back":
        arrow = back_arrow(f)
        return bool(
            not entry.pc_slot
            and not entry.hits[d.tag]
            and portrait_picker(f)
            and arrow
            and arrow.xy == d.point
            and slot_one(f, normalize(entry.c.realm_expected))
            and ready_confirm(f)
        )
    if d.proof != entry.slot_proof:
        return False
    if d.tag == "er_slot":
        return bool(not entry.hits[d.tag] and 70 <= x < 185 and 349 <= y < 446 and lite_party(f))
    if d.tag == "er_role_ok":
        ok = ready_confirm(f)
        return bool(
            entry.pc_slot == d.proof
            and not entry.role_confirmed
            and portrait_picker(f)
            and ok
            and ok.xy == d.point
            and slot_one(f, normalize(entry.c.realm_expected))
        )
    if d.tag == "er_start" and allow_start:
        start = f.text("^开始战斗$", (993, 617, 287, 103), 0.87)
        return bool(
            entry.pc_confirmed == d.proof == entry.pc_slot
            and not entry.hits[d.tag]
            and lite_party(f)
            and start
            and start.xy == d.point
        )
    return False
