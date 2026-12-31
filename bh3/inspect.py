# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Read-only diagnostics. No input calls, game images or raw OCR text in the report."""

import re
import time
from dataclasses import asdict, dataclass

from .vision import Frame, Hit, engine

BRIDGE = (855, 235, 350, 365)
ATTACK = (1010, 200, 270, 310)
DORM = (920, 575, 320, 142)
MISSIONS = (0, 38, 190, 155)
ARMADA = (690, 590, 248, 130)
MAIL = (0, 215, 250, 188)
LOGIN_TEXT = r"扫码登[录陆]|二维码|扫描登[录入]|请.*扫码|手机扫码|打开.{0,8}扫描|重新扫码"
MANUAL_LOGIN = (
    r"请在手机上确认|登录(?:状态)?(?:已)?(?:过期|失效)|请重新登录|登录确认|确认登录其他账号|未登录|验证码|"
    r"输入密码|密码登录|请选择登录方式|请先登录|账号已过期|选择(?:一个|其他|登录)?[账帐][号户]|"
    r"账号选择|账号列表|人机验证|安全验证|需要登录|登录失败|账号异常|身份验证|更换登录方式"
)
TITLE_AREA = (250, 300, 815, 390)
TITLE_TEXT = (
    r"^(?:请)?(?:点击|轻触|点按|触摸)(?:(?:(?:屏幕)?任意(?:位置|处|区域|地方|空白处)|屏幕|空白处)"
    r"(?:进入(?:游戏|舰桥)?|继续游戏)|进入游戏|进入舰桥|继续游戏)[!。…]*$"
)
SESSION_AREA = (280, 235, 760, 445)
SESSION_TEXT = r"^(?:使用当前账号登录|使用上次账号登录|继续登录|一键登录|快速登录|直接登录|立即进入游戏)$"
ACCOUNT_HINT = r"更换账号|切换账号|账号管理|上次登录|上次账号|当前账号|欢迎回来|已登录|登录记录|渠道[0-9一二三四五六七八九]+服"
GUARD_TEXT = (
    r"确认购买|是否购买|立即购买|购买数量|购买体力|充值中心|确认支付|"
    r"支付金额|去支付|是否消耗.*水晶|消耗.{0,8}水晶|水晶.{0,6}(兑换|购买)|"
    r"使用.{0,6}水晶|使用体力药|确认消耗|分解确认|确认分解|出售确认|"
    r"永久删除|确认删除|注销账号|退出登录|装备将被锁定|锁定在|是否复活|复活所需|"
    r"输入密码|同意并继续|是否确认下载|下载资源|真的要退出游戏|是否退出游戏|"
    r"账号异常|安全验证|实名认证|人机验证|验证码|用户协议|隐私政策更新"
)


@dataclass(frozen=True)
class Diagnosis:
    page: str
    details: tuple[str, ...]
    text_count: int
    elapsed_ms: int = 0


def bridge_buttons(f: Frame):
    return {
        "出击": f.match("attack", ATTACK, 0.76) or f.text(r"^出击$", ATTACK),
        "家园": f.match("dorm", DORM, 0.77) or f.text(r"^家园$", DORM),
        "任务": f.match("missions", MISSIONS, 0.78) or f.text(r"^任务$", MISSIONS),
        "邮件": f.icon("mail|mail_alt", MAIL, 0.77) or f.text(r"^邮件$", MAIL),
        "舰团": f.match("armada", ARMADA, 0.78) or f.text(r"^舰团$", ARMADA),
    }


def bridge(f: Frame):
    logo = f.icon("bridge|bridge_mask", BRIDGE, 0.75)
    buttons = bridge_buttons(f)
    count = sum(x is not None for x in buttons.values())
    if logo and f.crop(logo.rect).max(axis=2).mean() < 109:
        return False
    return bool((logo and count >= 1) or (count >= 3 and buttons["出击"]))


@dataclass(frozen=True)
class LoginView:
    state: str = ""
    button: Hit | None = None
    tag: str = ""


def login_view(f: Frame) -> LoginView:
    view = _login_view(f)
    if view.state:
        f.sensitive = True
    return view


def _login_view(f: Frame) -> LoginView:
    """A visible authorization challenge always wins over the title text behind it."""
    if f.text(LOGIN_TEXT, confidence=0.60) or f.match("login_scan", (437, 411, 410, 190), 0.91):
        return LoginView("等待扫码", tag="qr")
    if f.text(MANUAL_LOGIN, confidence=0.60):
        return LoginView("等待登录", tag="manual")
    account = f.text(ACCOUNT_HINT)
    if sum(bool(re.fullmatch(SESSION_TEXT, word.label) or word.label == "键登录") for word in f.words) > 1:
        return LoginView("等待登录", tag="manual")
    if btn := f.text(TITLE_TEXT, TITLE_AREA, 0.74):
        return LoginView("登录后入口", btn, "enter")
    if account:
        if btn := f.text(SESSION_TEXT, SESSION_AREA, 0.82):
            return LoginView("已有登录记录", btn, "session")
        # The DB detector can omit the first horizontal stroke in 一键登录. Re-read the
        # entire line with left padding and require the complete label before acting.
        if fragment := f.text("^键登录$", SESSION_AREA, 0.85):
            x, y, w, h = fragment.rect
            roi = (x - h, y - 5, w + h + 7, h + 10)
            if (
                12 <= h <= 64
                and x >= h
                and y >= 5
                and x + w + 7 <= 1280
                and y + h + 5 <= 720
                and (btn := f.local_text("^一键登录$", roi, single=True, confidence=0.90))
            ):
                return LoginView("已有登录记录", btn, "session")
        if btn := f.text(r"^(?:进入游戏|开始游戏|点击任意处继续|点击屏幕继续)$", TITLE_AREA, 0.84):
            return LoginView("登录后入口", btn, "enter")
        if not f.text(r"登录其他账号|其他登录方式|账号登录|登录方式") and (
            btn := f.local_text(TITLE_TEXT, (404, 410, 485, 228), confidence=0.82)
        ):
            return LoginView("登录后入口", btn, "enter")
        return LoginView("渠道服入口", tag="channel")
    if f.text(r"登录方式|登录其他账号|^账号登录$|^登录游戏$|^一?键登录$|^快速登录$|^立即登录$|^登录$"):
        return LoginView("等待登录", tag="manual")
    return LoginView()


def login_state(f: Frame):
    return login_view(f).state


def abyss_notice(f: Frame):
    return bool(
        f.text("超弦空间结算", (281, 37, 740, 282))
        and f.text("关卡积分|组内排名|段位不变|段位提升|段位下降|结算奖励|保级|晋级", (64, 227, 1128, 422))
    )


def monthly(f: Frame):
    return bool(
        f.text("月卡福利", (0, 100, 281, 185))
        and f.text("连续登|每累计领取|累计领取|月卡后|剩余.{0,4}天", (134, 149, 983, 411))
    )


def blocked(f: Frame):
    if f.text(GUARD_TEXT, confidence=0.59):
        return "需要人工确认"
    if f.text("体力补充|体力不足|暂无可以用来补充体力|体力不够", (160, 62, 1040, 435)):
        return "体力不足"
    if f.text("网络错误|网络连接失败|停服维护|发现新版本|数据已更新|重新连接服务器"):
        return "网络或更新提示"
    return ""


def identify(f: Frame) -> str:
    if page := login_state(f) or blocked(f):
        return page
    if abyss_notice(f):
        return "超弦空间结算通知"
    if monthly(f):
        return "月卡福利"
    if f.text("签到奖励", (380, 0, 620, 110)) or (
        f.text("每日签到", (0, 0, 260, 220)) and f.text("月卡福利", (0, 90, 260, 250))
    ):
        return "每日签到"
    from .battle import lesson_speech

    if lesson_speech(f):
        return "教学说明"
    if f.text("战斗失败|挑战失败|无法复活|是否放弃"):
        return "战斗失败"
    if f.text("战场减负", (786, 574, 494, 146)) and f.text("战斗开始|今日剩余挑战次数", (931, 545, 349, 175)):
        return "记忆战场"
    if f.text("战斗胜利|^挑战成功$|任务完成!|最高连击数|战斗得分|通关成功|战斗结算"):
        return "战斗结算"
    if f.text("继续战斗|放弃战斗|继续游戏|终止挑战"):
        return "暂停菜单"
    from .realm import label as realm_label

    if er := realm_label(f):
        return er
    if f.text("请选择英桀的刻印|选择刻印"):
        return "往世乐土 · 刻印"
    if f.text("基础战斗教学1", (12, 64, 478, 144)) and f.text("^战斗准备$", (910, 596, 370, 124)):
        return "战术课堂 · 关卡详情"
    if f.text("角色教学", (318, 49, 555, 198)) and f.text("基础战斗教学|点击播放视频|角色攻略"):
        return "战术课堂 · 关卡"
    if f.text("战术课堂|战术教学|角色教学|教学关卡|角色训练|操作教学"):
        return "教学入口"
    if f.text("开始训练|进入训练|战场训练|训练模式|训练战场"):
        return "战场训练入口"
    from .realm_party import portrait_picker

    if portrait_picker(f):
        return "出战选角 · 头像列表"
    if f.text("预设队伍|预设编队", (1070, 0, 210, 85)):
        return "预设队伍"
    if f.text("预设队伍|预设编队|战斗准备|开始战斗|^开战$"):
        return "战斗准备"
    if f.text("获得奖励|领取签到奖励|领取成功|打工奖励|登录福利|远征作战奖励", (245, 0, 790, 336)):
        return "奖励弹窗"
    if f.text(r"邮件数|快捷删除|带附件邮", (0, 540, 1280, 180)):
        return "邮件"
    if f.text("打工确认|一键打工") or f.match("jobs", (775, 580, 230, 140)):
        return "家园 · 打工"
    if f.text("远征派遣|一键远征|完成远征|开始远征|远征中") or f.icon(
        "exp_mats|exp_pieces", (1010, 38, 213, 280)
    ):
        return "家园 · 远征"
    if f.text("家园小队|家园商店"):
        return "家园"
    if f.text("先锋凭证", (115, 125, 375, 330)) or f.match("bp", (165, 158, 260, 265)):
        return "作战凭证"
    if f.text("每日历练值|作战任务|历练任务|作战奖励|作战商店") or f.match("activity", (262, 575, 176, 145)):
        return "作战任务"
    from .adventure import label as adventure_label

    if ow := adventure_label(f):
        return ow
    if f.text("快捷购买", (480, 52, 360, 156)):
        return "快捷购买"
    if f.text("委托申请次数|回收委托|委托报酬|申请新委托|快捷补全道具|提交委托"):
        return "舰团 · 委托回收"
    if f.text("舰团贡献|委托回收|舰团商店|舰团奖池|模拟作战室"):
        return "舰团"
    if f.match("material_hub", (1010, 35, 263, 180)) or f.text("次数已耗|漂流迷界|曜日材料"):
        return "材料远征"
    if f.match("arena_hub", (0, 400, 265, 310)) or f.text("战场减负|记忆战场排行"):
        return "记忆战场"
    if f.text("深渊任务|无限榜单|天气效果"):
        return "超弦空间"
    if f.text("时序通行证|幽寒之槛|煌然之地|轰鸣之殿|千刃之冢|虚空秘藏"):
        return "万象虚境"
    if f.text("挑战之星"):
        return "拓境战幕"
    if f.text("本题奖励|每周答题"):
        return "每周答题"
    if bridge(f):
        return "舰桥"
    if f.text(r"^挑战$|^出击$|^活动$", (375, 35, 660, 148)):
        return "出击菜单"
    if f.match("pause", (0, 0, 190, 140), 0.78):
        return "战斗 HUD 候选"
    if f.text("正在加载|加载中|着色器"):
        return "加载中"
    return "未识别"


def diagnose(f: Frame, *, expected="孑遗千星") -> Diagnosis:
    """Only known labels appear in the report. Never export free-form OCR output."""
    from .battle import HudReader, teaching_hint
    from .training import end_notice, interaction

    start = time.perf_counter()
    page = identify(f)
    details = []
    if page == "等待扫码":
        details.append("请在手机上完成小米渠道授权")
    elif page in ("登录后入口", "已有登录记录"):
        details.append("已检测到入口，运行时将核对后使用当前登录状态进入游戏")
    elif page in ("等待登录", "渠道服入口"):
        details.append("请在游戏内完成登录，助手不会选择或切换账号")
    elif page not in ("需要人工确认", "体力不足", "网络或更新提示"):
        if page == "暂停菜单":
            from .realm_hud import pause_button

            if pause_button(f):
                details.append("已核实乐土战况报告和右侧继续战斗按钮")
        if page == "舰桥":
            buttons = [k for k, v in bridge_buttons(f).items() if v]
            if buttons:
                details.append("已找到" + "、".join(buttons))
        if f.text(r"当前模式|键盘模式|切换PC操作模式|移动指针", (0, 684, 840, 36)):
            details.append("菜单提示已开启")
        if page in {"教学说明", "战斗 HUD 候选", "未识别"}:
            hud = HudReader().scan(f, time.monotonic(), permit_ocr=True)
            if hud.live and page != "教学说明":
                page = "战斗中"
                details.append("已检测到战斗界面")
                if hud.role:
                    details.append("当前角色为" + hud.role)
                if interaction(f) or end_notice(f):
                    details.append("教学结束指引已出现")
                elif hint := teaching_hint(f):
                    details.append("教学提示为" + hint)
        if page == "往世乐土 · 关内" or (
            page in ("战斗中", "战斗 HUD 候选", "未识别") and f.text("减负|抵达|层数|得分", (0, 0, 337, 136))
        ):
            from .realm_hud import field_info

            details.extend(field_info(f))
        if page == "往世乐土 · 关内商店":
            from .realm_shop import info

            details.extend(info(f))
        if page == "往世乐土 · 刻印":
            from .realm import cards, floor_number, signet_button

            options = cards(f)
            n = floor_number(f)
            layout = (
                "核心"
                if options and options[0].core
                else "专属"
                if options and options[0].blessing
                else "常规"
            )
            details.append(
                (f"第 {n} 层" if n else "本页未显示层数")
                + f" · {layout}刻印 {len(options)} 张 · 读到 {sum(bool(c.title) for c in options)} 个标题"
            )
            for card in options:
                if card.highlighted:
                    details.append(f"第 {card.index} 项金框已亮")
            details.append("确认可用" if signet_button(f) else "等待点亮确认")
        if page == "出战选角 · 头像列表":
            from .realm_party import picker_info

            details.extend(picker_info(f, expected))
        if page == "往世乐土 · 深层序列":
            from .realm_buffs import buff_rows
            from .realm_entry import battle_entry

            rows = buff_rows(f)
            pair = [r for r in rows if r.cost == 15]
            if len(pair) == 2 and all(r.selected is not None for r in rows):
                chosen = sum(r.cost for r in rows if r.selected)
                count = sum(r.selected for r in pair)
                details.append(f"15 负荷增益已选 {count}/2 · 可见负荷 {chosen}/30")
            else:
                details.append("两项 15 负荷增益或勾选状态尚未读清")
            action = battle_entry(f)
            if action.tag == "er_lite":
                details.append("减负战斗可用")
            elif action.tag == "er_normal":
                details.append("仅识别到可用的普通战斗")
        if page == "作战任务":
            from .activity import read_activity, task_bar
            from .config import ACTIVITY_GOAL

            if task_bar(f):
                value = read_activity(f)
                if value is None:
                    details.append("未读清每日历练值，暂缓作战")
                elif value >= ACTIVITY_GOAL:
                    details.append(f"每日历练值已达 {ACTIVITY_GOAL}，保留剩余作战任务")
                else:
                    details.append(f"每日历练值 {value}/{ACTIVITY_GOAL}，还差 {ACTIVITY_GOAL - value}")
        if page.startswith("冒险委托 · "):
            details.append("每次只减负一单，返回作战任务复核历练值")
        if page == "快捷购买":
            details.append("请核对道具与金币，单独出现的购买页不会触发扣款")
        if page == "战斗准备":
            if f.text("^试用$", (31, 383, 195, 107), 0.84):
                details.append("试用角色")
            if f.text("^消耗体力[-−—:]?0$", (614, 623, 292, 95), 0.91):
                details.append("检测到零体力提示")
        if page == "未识别":
            details.append("建议返回舰桥，检查屏幕比例和悬浮窗")
    return Diagnosis(page, tuple(details), len(f.words), round((time.perf_counter() - start) * 1000))


def concise(report):
    w, h = report["尺寸"]
    lines = [f"崩坏3  ·  {w} × {h}  ·  {report['page']}", *report["details"]]
    if "预判" in report:
        lines.append("下一项预判 · " + report["预判"])
    return "\n".join(lines)


def probe(method="screen", *, conf=None, records=None):
    from .config import ACTIVITY_TASKS, Config, load_records
    from .flow import Mission
    from .windows import Camera, Window, dpi_aware

    dpi_aware()
    win = Window.find()
    win.check(grid=True)
    engine()
    with Camera(win, method=method) as camera:
        frame = Frame(camera.read(preview=True))
        config = conf or Config.load()
        active = config.plan(load_records() if records is None else records)
        report = asdict(diagnose(frame, expected=config.realm_expected))
        if report["page"] in {
            "出战选角 · 头像列表",
            "往世乐土 · 出战准备",
            "往世乐土 · 刻印",
            "往世乐土 · 关内",
            "往世乐土 · 传送门",
            "往世乐土 · 关内商店",
        }:
            mission = Mission("realm", config)
            plan = mission.decide(frame)
            if plan.tag.startswith("er_floor_"):
                # The floor marker is internal only. Show the next actionable step as well.
                mission.commit(plan)
                report["预判"] = plan.note + " · " + mission.decide(frame).note
            else:
                report["预判"] = plan.note
        elif report["page"] == "暂停菜单":
            from .realm_hud import pause_button

            if pause_button(frame):
                report["预判"] = "仅启动命令行关内接管时可继续战斗"
        elif active and report["page"] not in (
            "等待扫码",
            "等待登录",
            "渠道服入口",
            "登录后入口",
            "已有登录记录",
            "快捷购买",
        ):
            first = "daily" if active[0] in ACTIVITY_TASKS else active[0]
            report["预判"] = Mission(first, config).decide(frame).note
        return {"尺寸": [camera.w, camera.h], "截图方式": method, **report}


if __name__ == "__main__":
    import json
    import sys

    try:
        print(json.dumps(probe("print" if "--print" in sys.argv else "screen"), ensure_ascii=False))
    except (RuntimeError, OSError, ValueError) as error:
        print(error)
        sys.exit(2)
