# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Import the reviewed subset of Maa_bbb's recognition templates, never executable code."""

import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVISION = "2e0a6a1091a099252072d738d1ab7394245256b8"
source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".work" / "Maa_bbb"
target = ROOT / "resources/templates"
target.mkdir(parents=True, exist_ok=True)
paths = {
    "login_scan": "进入游戏/扫码登录/已进入准备扫码登录界面",
    "bridge": "主页UI/休伯利安主界面",
    "bridge_mask": "主页UI/休伯利安主界面绿幕",
    "dorm": "主页UI/家园",
    "missions": "主页UI/任务",
    "armada": "主页UI/舰团",
    "mail": "主页UI/邮件",
    "mail_alt": "主页UI/邮件图标2",
    "attack": "通用/主页的出击",
    "back": "通用/左上角返回",
    "home": "通用/点击返回主菜单",
    "home_alt": "通用/点击返回主菜单2",
    "close": "通用/叉叉",
    "reward_close": "通用/红叉叉",
    "coin": "日常/家园/资源领取/家园-金币",
    "coin_full": "日常/家园/资源领取/金币-满溢",
    "stamina": "日常/家园/资源领取/家园-体力",
    "stamina_full": "日常/家园/资源领取/体力-满溢",
    "stamina_zero": "日常/家园/资源领取/可领取体力为0",
    "jobs": "日常/家园/打工/处于打工界面-设置",
    "job_warn": "日常/家园/打工/存在不可执行的S+打工",
    "exp_mats": "日常/家园/远征/已选中材料",
    "exp_pieces": "日常/家园/远征/已选中碎片",
    "materials": "日常/材料远征/材料远征",
    "material_hub": "日常/材料远征/材料远征-已进入",
    "material_lite": "日常/材料远征/一键减负",
    "weekday": "日常/材料远征/曜日材料",
    "bp": "日常/任务奖励领取/先锋凭证",
    "bp_box": "日常/任务奖励领取/作战历练箱",
    "bp_check": "日常/任务奖励领取/凭证领取-勾勾",
    "activity": "日常/奖励领取/日常活跃奖励领取/已进入活跃度奖励界面",
    "activity_reward": "日常/奖励领取/日常活跃奖励领取/可领取",
    "activity_claimed": "日常/奖励领取/日常活跃奖励领取/已领取",
    "activity_end": "日常/奖励领取/日常活跃奖励领取/请明日",
    "activity_success": "日常/奖励领取/日常活跃奖励领取/领取成功弹窗",
    "activity_preview": "日常/奖励领取/日常活跃奖励领取/奖励预览",
    "activity_all": "日常/任务奖励领取/活跃度领完了",
    "activity_chest": "日常/任务奖励领取/活跃度奖励",
    "armada_reward": "日常/舰团/每周总活跃/舰团周活跃-可领取标志",
    "armada_none": "日常/舰团/每周总活跃/舰团周活跃-不可领取标志",
    "armada_taken": "日常/舰团/每周总活跃/舰团周活跃奖励已领取",
    "interact_gear": "周常/往世乐土/寻路/交互按钮-猫猫商店用",
    "gold_coin": "商店/每日/后勤终端/货币金币",
    "commission": "日常/舰团/每日舰团委托/已进入每日舰团委托界面",
    "quiz": "日常/答题/每周考题",
    "frontier": "日常/拓境战幕/拓境战幕",
    "frontier_done": "日常/拓境战幕/拓境战幕-减负完成",
    "frontier_done2": "日常/拓境战幕/拓境战幕-减负完成2",
    "frontier_back": "日常/拓境战幕/拓境战幕-返回",
    "arena": "周常/记忆战场/记忆战场入口",
    "arena_hub": "周常/记忆战场/已进入记忆战场",
    "arena_selected": "周常/记忆战场/记忆战场-选中框",
    "arena_limit": "周常/记忆战场/入口处次数耗尽",
    "abyss": "周期性任务/超弦空间/超弦空间入口",
    "abyss_done": "周期性任务/超弦空间/超限奖励已领取",
    "mirage": "周常/万象虚境/万象虚境入口",
    "ice": "周常/万象虚境/幽寒之槛",
    "fire": "周常/万象虚境/煌然之地",
    "lightning": "周常/万象虚境/轰鸣之殿",
    "physical": "周常/万象虚境/千刃之冢",
    "mirage_floor": "周常/万象虚境/燃素-已进入层数选择界面",
    "mirage_free": "周常/万象虚境/不消耗时序通行证",
    "mirage_spend": "周常/万象虚境/消耗时序通行证",
    "preset_selected": "周期性任务/超弦空间/已选中所选编队",
    "preset_alt": "周常/记忆战场/出击模式/记忆战场-已选中所需编队_位置",
    "pause": "战斗相关/战中检查/战斗中",
    "arena_hud": "周常/记忆战场/出击模式/记忆战场-战中",
    "abyss_hud": "周期性任务/超弦空间/超弦空间-战斗中",
    "attack_off": "战斗相关/战中检查/战后禁用普攻-PC",
    "dodge_hud": "周常/万象虚境/战斗/正在战斗",
    "ring": "战斗相关/星之环/无存之仪-可开启",
    "elf": "战斗相关/人偶-亮",
    "vita_gauge": "战斗相关/乐土/薇塔/能量条满",
    "vita_build": "战斗相关/乐土/薇塔/普通开机甲",
    "vita_mech": "战斗相关/乐土/薇塔/机甲形态",
    "hua_ult": "战斗相关/乐土/崩落华/崩落华-可开大",
    "hua_ring": "战斗相关/乐土/崩落华/崩落华-可开大_星之环",
    "elysia_ult": "战斗相关/乐土/主播爱莉/可释放-爱愿妖精大招",
    "elysia_ring": "战斗相关/乐土/主播爱莉/天衍之杯-可开启-PC",
    "truth": "自动战斗索引/真理之律者",
    "hua": "自动战斗索引/崩落符",
    "elysia": "自动战斗索引/爱愿妖精",
    "vita": "自动战斗索引/孑遗千星",
    "spark": "自动战斗索引/炽愿吉星",
    "er_entry": "周常/往世乐土/导航/往世乐土入口",
    "er_deep": "周常/往世乐土/导航/已进入乐土深层序列",
    "er_party": "周常/往世乐土/导航/已进入三位选择界面",
    "er_normal": "周常/往世乐土/导航/普通战斗",
    "er_sign": "周常/往世乐土/刻印选择/已进入界面",
    "er_exclusive": "周常/往世乐土/刻印选择/已进入界面_真我",
    "er_week": "周常/往世乐土/领奖/周常领奖入口",
    "er_prizes": "周常/往世乐土/领奖/已进入界面",
    "er_collect": "周常/往世乐土/领奖/点击领奖",
    "er_taken": "周常/往世乐土/领奖/已领取奖励",
    "er_preview": "周常/往世乐土/领奖/奖励预览",
    "er_failed": "周常/往世乐土/战斗失败",
    "er_end": "周常/往世乐土/领奖/挑战结束",
    "er_clear": "周常/往世乐土/领奖/成绩结算",
    "er_shop": "周常/往世乐土/寻路/已进入猫猫商店",
    "er_dialog": "周常/往世乐土/对话ing",
    "er_no_buff": "周常/往世乐土/未选择增益",
    "er_buff_check": "周常/往世乐土/增益选择/已选中",
    "er_buff_limit": "周常/往世乐土/增益选择/负荷上限",
    "er_buff_5": "周常/往世乐土/增益选择/buff条目/第二条和第三条",
    "er_buff_10": "周常/往世乐土/增益选择/buff条目/第四第五条",
    "er_buff_15": "周常/往世乐土/增益选择/buff条目/第六第七条",
    "er_lite": "周常/往世乐土/导航/减负战斗",
}
paths.update(
    {
        "ow_menu_sakura": "周常/冒险委托/樱色轮回/已进入樱色轮回世界菜单",
        "ow_menu_sakura2": "周常/冒险委托/樱色轮回/已进入樱色轮回世界菜单2",
        "ow_menu_hq": "周常/冒险委托/天命总部/已进入天命总部世界菜单",
        "ow_menu_apho": "周常/冒险委托/后崩坏书1/已进入后崩一世界菜单",
        "ow_menu_apho2": "周常/冒险委托/后崩坏书2/后崩2已进入委托室",
        "ow_board_sakura": "周常/冒险委托/樱色轮回/樱色轮回-已进入接受委托界面",
        "ow_board_hq": "周常/冒险委托/天命总部/天命-已进入接受委托界面",
        "ow_board_apho": "周常/冒险委托/后崩坏书1/已进入接受委托界面",
        "ow_board_apho2": "周常/冒险委托/后崩坏书2/后崩2-已进入接受委托界面",
        "ow_activate_sakura": "周常/冒险委托/樱色轮回/樱色轮回点击开启",
        "ow_activate_hq": "周常/冒险委托/天命总部/天命总部点击开启",
        "ow_activate_apho": "周常/冒险委托/后崩坏书1/后崩一点击开启",
        "ow_activate_apho2": "周常/冒险委托/后崩坏书2/后崩2点击开启",
        "ow_full_sakura": "周常/冒险委托/樱色轮回/樱色轮回-无委托检查",
        "ow_full_hq": "周常/冒险委托/天命总部/天命总部-无委托检查",
        "ow_full_apho": "周常/冒险委托/后崩坏书1/后崩坏书一-无委托检查",
        "ow_full_apho2": "周常/冒险委托/后崩坏书2/后崩2-无委托检查",
        "ow_map_apho": "周常/冒险委托/地图切换/后崩1地图选择",
        "ow_map_apho2": "周常/冒险委托/地图切换/冒险委托地图选择-后崩2",
        "ow_map_select": "周常/冒险委托/地图切换/已进入地图切换界面",
        "ow_apho_close": "周常/冒险委托/后崩坏书1/后崩1攻略叉叉",
    }
)
for region, world in {
    "hq": "天命总部",
    "sakura": "樱色轮回",
    "apho": "后崩坏书一",
    "apho2": "后崩坏书二",
}.items():
    for item, name in {
        "crystal": "氵",
        "ae": "逆熵",
        "core": "虚数核心",
        "skill": "高级技能材料",
        "lens": "空间透镜",
        "phase": "相转移镜面",
        "shard": "崩坏结晶",
    }.items():
        if region == "sakura" and item == "crystal":
            continue
        paths[f"ow_{region}_{item}"] = f"周常/冒险委托/报酬/{world}/{name}"
manifest = {}
for alias, rel in paths.items():
    for layer in ["resource_win32", "base"]:
        f = source / "assets/resource" / layer / "image" / (rel + ".png")
        if f.is_file():
            break
    if not f.is_file():
        matches = list((source / "assets/resource/base/image").rglob(f.name))
        if len(matches) != 1:
            raise ValueError((rel, matches))
        f = matches[0]
    dst = target / (alias + ".png")
    shutil.copyfile(f, dst)
    manifest[alias] = {
        "origin": f.relative_to(source).as_posix(),
        "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
    }
(target.parent / "templates.json").write_text(
    json.dumps({"revision": REVISION, "files": manifest}, indent=2, ensure_ascii=False) + "\n",
    encoding="utf8",
)
shutil.copyfile(source / "LICENSE", ROOT / "licenses/Maa_bbb.txt")
print(f"Imported {len(manifest)} icons.")
