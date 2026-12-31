# SPDX-License-Identifier: LicenseRef-MITNC-1.0
import numpy as np
import pytest

from bh3.vision import Frame, Hit, template


def canvas(*words, icons=(), yellow=(), grey=()):
    image = np.full((720, 1280, 3), (51, 36, 23), np.uint8)
    for boxes, color in ((yellow, (75, 225, 255)), (grey, (116, 110, 106))):
        for x, y, w, h in boxes:
            image[y : y + h, x : x + w] = color
    for name, x, y in icons:
        img, _ = template(name)
        h, w = img.shape[:2]
        image[y : y + h, x : x + w] = img
    return Frame(image, [Hit(txt, (x - 15, y - 10, 30, 20), 0.99) for txt, x, y in words])


@pytest.fixture
def frame():
    return canvas


@pytest.fixture
def bridge_frame():
    return canvas(
        ("出击", 1170, 324),
        ("家园", 1120, 645),
        ("舰团", 802, 653),
        ("邮件", 94, 315),
        ("任务", 56, 95),
        icons=[
            ("bridge", 930, 345),
            ("attack", 1110, 295),
            ("missions", 49, 65),
            ("dorm", 1030, 630),
            ("mail", 66, 296),
            ("armada", 746, 642),
        ],
    )
