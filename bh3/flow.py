# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Deterministic menu workflows. A decision describes one action, never a blind macro."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace

from .activity import daily_step, final_chest, task_bar
from .config import ACTIVITY_GOAL, LESSONS, MIRAGE_TYPES, TEAM_POINTS, TEAM_RECTS, Config
from .inspect import abyss_notice, blocked, bridge, bridge_buttons, login_view, monthly
from .vision import Frame, Hit, Point, normalize


@dataclass(frozen=True)
class Step:
    op: str
    note: str
    point: Point | None = None
    end: Point | None = None
    hold: int = 65
    settle: float = 0.7
    tag: str = ""
    proof: str = ""
    points: int | None = None

    def corroborates(self, other: Step):
        if (self.op, self.note, self.tag, self.end, self.proof, self.points) != (
            other.op,
            other.note,
            other.tag,
            other.end,
            other.proof,
            other.points,
        ):
            return False
        if self.point is None or other.point is None:
            return self.point == other.point
        return all(abs(a - b) <= 10 for a, b in zip(self.point, other.point))


def click(note, hit: Hit | Point, *, tag="", settle=0.72, hold=65, end=None):
    xy = hit.xy if isinstance(hit, Hit) else hit
    return Step("click", note, xy, end, hold, settle, tag or note)


def wait(note="等待可识别的画面"):
    return Step("wait", note)


def stop(note):
    return Step("stop", note)


def finish(note):
    return Step("return", note, tag="finish")


def _level(f, icon):
    return float(f.crop(icon.rect).max(axis=2).mean())


def is_signin(f):
    return f.text("签到奖励", (380, 0, 620, 100)) or (
        f.text("每日签到", (0, 0, 260, 220)) and f.text("月卡福利", (0, 90, 260, 250))
    )


def reward(f: Frame):
    title = f.text(
        r"^(领取奖励|获得奖励|领取成功|打工奖励|获得道具|远征作战奖励|奖励领取|减负成功|登录福利|签到成功|获得以下积分奖励|恭喜获得|获得以下奖励)$",
        (260, 15, 765, 340),
    )
    if not title and not f.match("activity_success", (795, 370, 185, 260), 0.85):
        return None
    ok = f.text("^(确定|确认|知道了|收下|领取|好的|点击继续)$", (342, 346, 638, 335))
    if ok:
        return click("确认奖励弹窗", ok, tag="loot")
    if f.text("点击(任意|空白|屏幕)", (65, 361, 1180, 343)):
        return click("关闭奖励提示", (108, 346), tag="loot")
    if f.yellow((441, 483, 410, 130), 1900):
        return click("确认已领取奖励", (641, 545), tag="loot")
    if cross := f.match("close", (785, 5, 494, 333), 0.86):
        return click("关闭奖励窗口", cross, tag="loot")
    return wait("检测到奖励，等待确认按钮")


def back(f: Frame):
    if go := f.icon("home|home_alt", (0, 0, 415, 160), 0.83):
        return click("返回舰桥", go, settle=1.25)
    if go := f.icon("back|frontier_back", (0, 0, 179, 111), 0.82) or f.text("^返回$", (0, 0, 170, 102)):
        return click("返回上级菜单", go, settle=1.1)
    if cross := f.match("close", (810, 0, 470, 272), 0.87):
        return click("关闭子窗口", cross)
    return wait("等待返回按钮")


def claim_button(f: Frame, roi, text=r"^(一键领取|全部领取|领取全部|领取|领取奖励)$"):
    label = f.text(text, roi)
    if label and f.yellow(roi, 800):
        return label
    return None


def danger(f, code):
    denied = blocked(f)
    if (
        denied == "体力不足"
        and code == "stamina"
        and f.text("取出体力", (608, 488, 347, 154))
        and f.text("可取出|可提取|储存|存储|储备|需要取出")
    ):
        return ""
    return denied


class Mission:
    """Only commit after the adapter confirms a successful action. Probing is side-effect free."""

    def __init__(self, code: str, conf: Config):
        self.code = code
        self.conf = conf
        self.team = conf.teams[conf.selection.get(code, 0)]
        if code == "realm" and conf.realm_vita:
            self.team = replace(self.team, style="千星开环", position=0, expected="")
        self.hits = Counter()
        self.refill_sources = {}
        self.outcome = ""
        self.last = ""
        self.points = None
        self.minimum_points = None
        self.allow_claims = True
        self.entry_only = False
        self.realm_route = False
        self.rounds = 0
        self.realm = None
        self.adventure = None
        if code == "adventure":
            from .adventure import Adventure

            self.adventure = Adventure(conf)
        if code in ("realm", "realm_open", "realm_reward"):
            from .realm import Realm

            self.realm = Realm(conf, collect=code == "realm_reward", open_only=code == "realm_open")

    def commit(self, step: Step):
        if self.adventure is not None:
            self.adventure.commit(step)
        if step.points is not None:
            self.points = step.points
        if self.realm is not None:
            self.realm.commit(step)
        if step.tag.startswith("max_"):
            self.refill_sources[step.tag] = step.proof
        if step.op == "return":
            self.outcome = step.note
        if step.tag:
            self.hits[step.tag] += 1
            self.last = step.tag

    def decide(self, f: Frame) -> Step:
        c = self.code
        auth = login_view(f)
        if (
            auth.state
            and c != "login"
            and (
                self.hits.keys() - {"session", "enter"}
                or (self.realm is not None and f.text("选择刻印|深层序列|请选择下一层|支援角色"))
            )
        ):
            return Step("stop", "任务中途返回了登录页，请完成登录并核对进度后重新开始", tag="relogin")
        if auth.state == "等待扫码":
            return Step("login", "需要本人在小米渠道扫码，已暂停操作，登录后自动继续", tag="qr")
        if auth.state == "等待登录":
            return Step("login", "请在游戏中完成登录或验证，完成后自动继续", tag="manual")
        if msg := danger(f, c):
            return stop(f"{msg}，请手动处理")
        if (auth.state or c == "login") and (
            f.text("正在登录|登录中|正在连接服务器|正在验证账号")
            or (not auth.button and f.text("^登录成功$"))
        ):
            return wait("等待游戏确认登录状态")
        if auth.button:
            if self.hits[auth.tag]:
                return Step("wait", "等待登录结果，未重复点击", tag="auth_pending")
            if auth.tag == "session" and self.hits["enter"]:
                return Step("login", "请在游戏内确认当前登录状态", tag="manual")
            note = "使用游戏保留的登录记录" if auth.tag == "session" else "已登录，进入舰桥"
            return click(note, auth.button, tag=auth.tag, settle=2)
        if auth.state:
            return Step("login", "尚未确认当前账号，请在游戏内完成登录", tag=auth.tag)
        if f.text("加载中|正在加载|着色器编译|正在连接服务器", (250, 300, 1030, 420)):
            return wait("游戏正在加载")
        if self.entry_only:
            if self.realm_route:
                from .realm import label as realm_label
                from .realm_entry import close_entrance_notice

                if notice := close_entrance_notice(f):
                    return notice
                if realm_label(f) or (f.text("^挑战$|^出击$", (300, 12, 778, 198)) and f.text("^往世乐土$")):
                    return Step("done", "已识别乐土入口或当前进度")
            if is_signin(f) or monthly(f) or reward(f):
                return stop("检测到待处理的领奖页，请手动处理或单独运行「登舰与签到」")
            if f.text("活动公告|游戏公告|公告详情|登录公告", (0, 0, 1150, 222)) and (
                x := f.match("close", (800, 0, 480, 280), 0.83)
            ):
                return click("关闭公告", x)
            if bridge(f):
                return Step("done", "已进入舰桥")
            return wait("等待舰桥，未执行签到或领奖")
        if self.realm is not None:
            return self.realm.decide(f)
        if c == "prepare":
            if f.text("购买|充值|是否|确定要|保存队伍|覆盖|确认编队更改|另存|队伍重命名|失败|放弃"):
                return stop("编队页出现额外提示，已停止")
            return self.formation(f)
        if f.text("挑战失败|战斗失败|无法复活|放弃挑战|战斗暂停|重新开始|继续战斗|放弃战斗|复活所需"):
            return stop("战斗失败或已暂停，不复活、不重试")
        if f.text("请选择英桀的刻印|选择刻印|是否退出关卡"):
            return stop("需要你选择刻印或决定是否退出")
        if self.adventure is not None:
            return self.adventure.decide(f, self.outcome)
        if f.text(
            "消耗.*通行证|消耗.*休假|使用休假|是否消耗|消耗体力|本次消耗", (185, 97, 910, 480)
        ) and c not in ("quiz", "frontier", "materials", "exp_send", "sim", "arena_lite", "sortie"):
            return stop("出现未授权的消耗确认")
        if f.text("快捷购买", (441, 60, 421, 141)):
            if c == "commission" and self.conf.refill:
                return self.commission_refill(f)
            return stop("快捷购买仅允许已授权的舰团金币补全")
        if c == "commission":
            if self.last.startswith("gold_") and f.text("购买成功", (325, 42, 673, 289)):
                if ok := f.text("^(确定|确认|知道了)$", (388, 401, 531, 278)):
                    return click("确认舰团金币补全结果", ok, tag="refill_result")
                return wait("等待补全结果")
            if f.text(
                "购买道具|保税仓库|申请援助|确认捐赠|请选择.{0,6}材料|购买材料|水晶补全|兑换材料",
                (167, 68, 975, 546),
            ):
                return stop("出现额外购买、仓库或选材料提示，已停止委托")
            if f.text("快捷补全|补充道具|补全道具|材料不足|道具不足|数量不足|一键补齐", (167, 68, 975, 546)):
                if not self.conf.refill:
                    return stop("材料不足，未启用快捷补全")
                return self.commission_refill(f)
        if c == "practice":
            if f.text(
                "挑战书|挑战次数不足|消耗.{0,6}挑战次数|使用.{0,6}体力|锁定.{0,5}(装备|女武神)|正式挑战|将被锁定|确认讨伐|确定出战|购买次数|消耗水晶|确认保存|是否进入"
            ):
                return stop("不能确认是免费训练，未进行正式挑战")
            if f.text("消耗.{0,6}体力|体力消耗|^开战$"):
                if self.hits["launched"]:
                    return wait("等待免费教学加载，未重复开战")
                return self.free_trial(f)
        if self.code == "assist":
            return Step("battle", "等待关内战斗 HUD")
        if c == "login" and abyss_notice(f):
            return click("收起上期超弦空间结算通知", (454, 232), tag="notice", settle=1.12)
        # A task card can be named 领取奖励. Do not let a second card masquerade as
        # the confirmation button of a floating reward dialog and bypass the BP check.
        is_task_list = c in {"daily", "activity", "quiz"} and task_bar(f)
        popup_expected = (
            self.last == "daily_claim" or self.last.startswith("chest") or self.last == "quiz_confirm"
        )
        allow_popup = not is_task_list or (
            popup_expected
            and (
                f.text("^(领取奖励|获得奖励|领取成功|减负成功)$", (484, 45, 312, 145), 0.8)
                or f.match("activity_success", (795, 370, 185, 260), 0.86)
            )
        )
        if allow_popup and (d := reward(f)):
            return d
        if monthly(f):
            if c != "login":
                return stop("请先完成登舰与月卡领奖")
            bar = (573, 593, 368, 116)
            if f.text("购买|开通|前往|续费|续购|充值|订购|元|立即", bar):
                return stop("月卡为订购界面，未购买")
            claim = f.text(r"^领取([xX×]?60)?$", bar, 0.8)
            valid = f.text("剩余[1-9][0-9]*天", (176, 344, 386, 142)) or f.text(
                r"[xX×]?60$", (707, 584, 243, 132)
            )
            if claim and valid and f.yellow(bar, 2300) and not self.hits["monthly"]:
                return click("领取已生效月卡的今日奖励", claim, tag="monthly", settle=1.45)
            if self.hits["monthly"] and f.text("已领取|明日再来|点击任意|点击空白"):
                return click("关闭月卡领取结果", (122, 327), tag="monthly_close")
            return wait("等待月卡领取状态，不购买或续费")
        if is_signin(f):
            if c != "login":
                return stop("签到页尚未关闭，请先运行登舰与签到")
            a = claim_button(f, (559, 593, 421, 127))
            if a and not self.hits["signin"]:
                return click("领取每日签到", a, tag="signin", settle=1.25)
            if (self.hits["signin"] or f.text("已签到|已领取|明日再来", (440, 580, 590, 140))) and not a:
                if x := f.match("close", (871, 0, 409, 269), 0.86):
                    return click("关闭签到页", x)
                if f.text("点击空白|点击任意"):
                    return click("离开签到页", (112, 425))
            return wait("等待签到结果")
        if f.text(r"点击空白(处|区域|位置)关闭|点击任意(位置|处)关闭"):
            return click("关闭明确提示的弹窗", (1231, 32), tag="dismiss")
        if f.text("家园等级提升", (321, 56, 655, 384)) and c in (
            "coins",
            "jobs",
            "exp_collect",
            "exp_send",
            "stamina",
        ):
            return click("确认家园升级", (643, 586))
        if (
            f.text(r"^是否|是否确认|立即前往|确定要|提示信息", (258, 82, 748, 365))
            and c
            not in (
                "jobs",
                "sim",
                "materials",
                "quiz",
                "frontier",
                "exp_send",
                "arena_lite",
            )
            and (
                c != "commission"
                or not (
                    self.last.startswith("submit_")
                    and f.text("^提交委托(物品)?$", (665, 480, 362, 166), 0.8)
                    and f.text("提交|委托", (290, 65, 714, 410))
                )
            )
        ):
            return stop("出现新的确认提示，未执行")
        if self.outcome:
            if c == "mirage" and f.text("最高连击数|战斗结算|战斗结束|通关奖励|虚空秘藏"):
                if a := f.text(
                    "^(确定|完成|确认|离开|返回|返回关卡|退出关卡|确认结算)$", (467, 399, 813, 321)
                ):
                    return click("确认虚境结算", a, tag="mirage_result")
                if f.text("最高连击数|战斗结束", (626, 188, 630, 339)):
                    return click("展开战斗结算", (890, 375), tag="mirage_result")
                return wait("等待虚境结算按钮")
            if bridge(f):
                return Step("done", self.outcome)
            return back(f)
        if c == "practice":
            return self.practice(f)
        if c in ("sortie", "mirage") and self.hits["launched"]:
            return Step("battle", "核验战斗界面")
        if c in ("sortie", "mirage") and (c == "sortie" or self.hits["mirage_start"]):
            return self.formation(f)
        if c == "login":
            if f.text("活动公告|游戏公告|公告详情|登录公告", (0, 0, 1150, 222)) and (
                x := f.match("close", (800, 0, 480, 280), 0.83)
            ):
                return click("关闭公告", x)
            if x := f.match("close", (878, 0, 402, 252), 0.89):
                return click("关闭登舰弹窗", x, tag="ad")
            if bridge(f):
                return Step("done", "已进入舰桥" + ("，已通过签到页" if self.hits["signin"] else ""))
            return wait("等待舰桥或每日签到")
        if c == "mail" and (
            f.text("邮件数|快捷删除|带附件邮|一键删除", (0, 545, 1280, 175))
            or (f.text("^邮件$", (0, 0, 426, 145)) and f.text("一键领取|全部领取", (930, 560, 350, 160)))
        ):
            roi = (993, 595, 287, 125)
            if a := claim_button(f, roi):
                return click("领取邮件附件", a, tag="mail_claim")
            if f.grey((1000, 628, 263, 78), 2800) and not f.yellow(roi, 800):
                return finish("已检查邮件，无更多可领附件")
            return wait("核对邮件领取按钮")
        if c in ("coins", "stamina", "jobs", "exp_collect", "exp_send") and (action := self.dorm(f)):
            return action
        if c in ("daily", "activity", "pass", "quiz") and (action := self.missions(f)):
            return action
        if c in ("materials", "frontier", "arena_lite", "abyss_reward", "mirage") and (
            action := self.attack(f)
        ):
            return action
        if c in ("commission", "armada_pool", "armada_week", "sim_reward", "sim") and (
            action := self.armada(f)
        ):
            return action
        if bridge(f):
            name = {
                "mail": "邮件",
                "coins": "家园",
                "stamina": "家园",
                "jobs": "家园",
                "exp_collect": "家园",
                "exp_send": "家园",
                "materials": "出击",
                "frontier": "出击",
                "arena_lite": "出击",
                "abyss_reward": "出击",
                "mirage": "出击",
                "daily": "任务",
                "pass": "任务",
                "activity": "任务",
                "quiz": "任务",
                "commission": "舰团",
                "armada_pool": "舰团",
                "armada_week": "舰团",
                "sim": "舰团",
                "sim_reward": "舰团",
            }.get(c)
            hit = bridge_buttons(f).get(name)
            if hit and _level(f, hit) > 84:
                return click(f"舰桥 → {name}", hit, tag="entry", settle=1.1)
            return wait(f"等待舰桥的{name}入口")
        return wait()

    def dorm(self, f):
        c = self.code
        home = f.text("家园小队", (0, 555, 260, 165)) or (
            f.text("^打工$", (853, 540, 348, 180)) and f.text("^远征$", (600, 549, 326, 171))
        )
        if c == "stamina" and f.text("体力补充|取出体力", (303, 80, 735, 562)):
            if f.match("stamina_zero", (313, 183, 230, 190), 0.81):
                return finish("暂无储备体力")
            if (
                (go := f.text("^取出体力$", (630, 469, 333, 168)))
                and f.yellow((632, 505, 318, 95))
                and not self.hits["withdraw"]
            ):
                return click("提取家园储备体力", go, tag="withdraw")
            return wait("等待取出体力按钮")
        if c == "jobs":
            if (
                f.match("job_warn", (117, 154, 1008, 399), 0.75)
                and f.text("无法派遣|S[+十]", (145, 153, 963, 367))
                and f.yellow((665, 453, 315, 103))
            ):
                return click("跳过无法派遣的打工", (799, 512), tag="job_warn")
            if f.text("打工确认", (421, 0, 426, 156)):
                submit = (641, 557, 380, 119)
                if f.yellow(submit, 3500) and not self.hits["dispatch"]:
                    return click("确认一键打工", (819, 617), tag="dispatch", settle=1.35)
                if f.grey(submit, 5300) and not f.yellow(submit):
                    return finish("没有可派遣的打工")
                return wait("核验打工确认结果")
            if f.match("jobs", (772, 558, 205, 162)) or f.text("一键打工", (840, 570, 312, 150)):
                claim = (1077, 600, 203, 120)
                if f.yellow(claim, 2300):
                    return click("领取打工奖励", (1186, 660), tag="job_claim")
                if self.hits["dispatch"]:
                    return finish("已回到打工列表，派遣流程结束")
                if a := f.text("一键打工", (842, 570, 300, 150)):
                    if f.yellow((894, 621, 208, 85), 1600):
                        return click("一键打工", a, tag="job_send")
                    if f.grey((898, 625, 206, 84), 2600):
                        return finish("打工未到刷新时间或没有可派遣任务")
                return wait("核对打工列表")
        if c in ("exp_collect", "exp_send"):
            if f.text("次数不足|无法派遣|远征失败", (193, 149, 977, 383)):
                return finish("远征次数不足，未再派遣")
            hub = f.icon("exp_mats|exp_pieces", (985, 22, 258, 292)) or f.text(
                "一键远征", (955, 577, 325, 143)
            )
            if a := f.text("完成远征", (709, 96, 448, 271)):
                return click("收取完成的远征", a, tag="exp_claim", settle=1.1)
            if f.text("远征中", (760, 91, 416, 318)):
                return finish("远征正在进行")
            if (
                c == "exp_send"
                and self.hits["quick_exp"]
                and (send := f.text("^远征派遣$", (532, 485, 567, 210)))
                and f.yellow((600, 550, 488, 124), 2100)
                and not self.hits["exp_send"]
            ):
                return click("按游戏内方案派遣", send, tag="exp_send", settle=1.1)
            if hub:
                start = f.text("开始远征|未派遣|远征完成", (698, 116, 504, 275))
                if c == "exp_collect" and (start or self.hits["exp_claim"]):
                    return finish("已检查远征奖励，保留派遣设置")
                if (
                    c == "exp_send"
                    and not self.hits["exp_send"]
                    and (a := f.text("一键远征", (977, 590, 302, 130)))
                ):
                    return click("使用已保存的远征配置", a, tag="quick_exp", settle=1.2)
                return wait("核验远征状态")
        if home:
            if c == "coins":
                if coin := f.icon("coin|coin_full", (189, 55, 284, 177), 0.76):
                    return click("收取家园金币", coin, tag="coin", hold=650)
                return finish("已检查家园金币" if not self.hits["coin"] else "已收取家园金币")
            if c == "stamina":
                if stock := f.icon("stamina|stamina_full", (67, 54, 368, 196), 0.76):
                    return click("查看家园储备体力", stock, tag="stock", hold=550)
                return finish("家园暂无可取体力" if not self.hits["withdraw"] else "已取出体力")
            if c == "jobs" and (a := f.text("打工|Quest", (848, 560, 304, 160))):
                return click("家园 → 打工", a, settle=1.12)
            if c.startswith("exp_") and (a := f.text("远征|StorySweep", (620, 555, 303, 165))):
                return click("家园 → 远征", a, settle=1.12)
            return wait("识别家园入口")
        return None

    def missions(self, f):
        c = self.code
        panel = f.text("作战任务|历练任务|作战奖励|作战商店", (0, 54, 260, 500))
        task_tab = task_bar(f)
        if f.match("activity_preview", (568, 147, 285, 258), 0.83):
            if x := f.match("close", (846, 40, 370, 216), 0.82):
                return click("关闭奖励预览", x)
            return wait("停在奖励预览")
        if c == "pass":
            if f.text("拥有数量", (344, 187, 484, 311)) and f.text("获取|获得途径", (679, 202, 430, 300)):
                return click("关闭凭证道具预览", (591, 94), tag="bp_preview")
            if f.text("先锋凭证", (140, 139, 315, 325)) or f.match("bp", (160, 177, 270, 248), 0.8):
                if a := claim_button(f, (820, 50, 454, 237), r"^一键领取$"):
                    return click("领取先锋凭证免费奖励", a, tag="pass_claim")
                if f.text("一键领取", (480, 33, 364, 180)) and f.yellow((651, 494, 410, 141)):
                    return click("确认领取已解锁奖励", (815, 577), tag="pass_confirm")
                current = f.text(r"^\d{1,3}级", (190, 59, 157, 94), 0.78)
                levels = [
                    (int(m[1]), h.xy[0])
                    for h in f.words
                    if h.inside((330, 135, 680, 86))
                    and h.score >= 0.75
                    and (m := re.fullmatch(r"(\d{1,3})级", h.label))
                ]
                if self.hits["bp_preview"]:
                    return finish("凭证仅显示道具详情，未见可领取奖励")
                if current and levels:
                    unlocked = int(re.match(r"\d+", current.label)[0])
                    if len(levels) >= 2 and min(n for n, _ in levels) > unlocked:
                        return finish("当前展示的先锋凭证奖励尚未解锁")
                    for n, x in levels:
                        if n > unlocked or f.match("bp_check", (x - 50, 212, 100, 125), 0.82):
                            continue
                        if (
                            f.color((x - 40, 278, 81, 55), (246, 246, 246), (255, 255, 255), 220)
                            and not self.hits["bp_open"]
                        ):
                            return click("查看已解锁的先锋凭证奖励", (x, 267), tag="bp_open")
                    if len(levels) >= 2 and not self.hits["bp_open"]:
                        return finish("已检查已解锁的先锋凭证奖励")
                if self.hits["pass_confirm"] or self.hits["pass_claim"]:
                    return finish("已检查先锋凭证")
                if f.color((345, 275, 593, 93), (139, 139, 139), (147, 147, 147), 400):
                    return finish("先锋凭证没有待领取奖励")
                return wait("等待可验证的免费凭证奖励")
            if a := f.text("^作战奖励$", (0, 76, 289, 438)):
                return click("进入作战奖励", a, settle=1.1)
            if (
                self.hits["bp_open"]
                and f.text("一键领取", (452, 19, 405, 231))
                and f.yellow((638, 493, 381, 142))
            ):
                return click("确认领取先锋凭证", (823, 576), tag="pass_confirm")
            return None
        if c == "quiz":
            if f.text("顺利完成所有答题|答题已完成"):
                return finish("本周答题已完成")
            if (
                self.hits["quiz_lite"]
                and not self.hits["quiz_confirm"]
                and f.text("每周答题|试炼关|消耗休假", (250, 87, 787, 461))
                and f.yellow((421, 466, 435, 186))
            ):
                return click("确认本周答题减负", (630, 546), tag="quiz_confirm")
            if (
                not self.hits["quiz_lite"]
                and f.text("本题奖励", (161, 485, 307, 210))
                and (a := f.text("一键减负", (976, 30, 304, 189)))
            ):
                return click("每周答题减负", a, tag="quiz_lite")
            if task_tab and self.hits["quiz_confirm"]:
                return finish("答题减负后已回到作战任务页")
            if task_tab:
                if a := f.match("quiz", (205, 113, 1065, 518), 0.8) or f.text(
                    "每周考题", (205, 113, 1065, 518)
                ):
                    return click("进入每周考题", (min(1180, a.xy[0] + 350), a.xy[1]), tag="quiz_open")
                if self.hits["quiz_scroll"] < 4:
                    return click("查找每周考题", (746, 499), end=(746, 259), tag="quiz_scroll", hold=450)
                return Step("return", "本页未找到每周考题，暂时跳过", tag="unconfirmed")
        if task_tab or (panel and f.text("一键领取", (948, 32, 332, 169))):
            if c == "daily":
                return daily_step(self, f)
            if c == "activity":
                for i, x in enumerate((509, 689, 867, 1042, 1219), 1):
                    box = (x - 53, 592, 105, 126)
                    if f.match("activity_claimed", box, 0.82):
                        continue
                    progress = (x - 136, 626, 97, 64)
                    unlocked = f.color(progress, (0, 84, 146), (144, 238, 255), 420)
                    chest = f.icon("activity_reward|activity_chest", box, 0.83)
                    if chest and unlocked and _level(f, chest) > 176 and not self.hits[f"chest{i}"]:
                        return click(f"收取第 {i} 档历练值奖励", chest, tag=f"chest{i}")
                if final_chest(f):
                    return replace(finish("已领取全部历练值奖励"), points=ACTIVITY_GOAL)
                return Step("return", "已检查五档历练值奖励，尚未核实全部领取", tag="partial")
        if panel and (a := f.text("^作战任务$", (0, 61, 258, 217))):
            return click("进入作战任务", a)
        return None

    def attack(self, f):
        c = self.code
        if c == "materials":
            if f.text("次数已耗|今日次数已用完|今日已完成", (82, 384, 1198, 237)) and (
                self.hits["mat_open"] or f.match("material_hub", (1000, 26, 280, 200))
            ):
                return finish("材料远征次数已耗尽")
            if self.hits["mat_confirm"] and claim_button(
                f, (370, 418, 538, 238), r"^(减负|一键减负|确定减负|开始减负)$"
            ):
                return stop("本轮已确认过减负，等待结果异常，不重复扣体力")
            if (
                self.hits["mat_lite"]
                and f.text("减负|材料远征", (319, 44, 679, 485))
                and (a := claim_button(f, (370, 418, 538, 238), r"^(减负|一键减负|确定减负|开始减负)$"))
            ):
                return click("只用当前体力减负", a, tag="mat_confirm", settle=1.35)
            hub = f.match("material_hub", (1010, 26, 270, 209), 0.78) or (
                self.hits["mat_open"] and f.text("曜日材料|漂流迷界|材料活动|材料远征|一键减负")
            )
            if hub:
                if f.text("今日已减负|已完成减负|次数已耗尽|今日已通关"):
                    return finish("已完成材料减负")
                a = f.match("material_lite", (956, 551, 324, 169), 0.78) or f.text(
                    "一键减负", (934, 536, 346, 184)
                )
                if a and not self.hits["mat_confirm"]:
                    if self.hits["mat_lite"]:
                        return wait("等待材料减负确认框")
                    if f.grey((1025, 617, 235, 83), 5100) and not f.yellow((1000, 574, 280, 146)):
                        return finish("材料减负按钮不可用")
                    return click("打开材料一键减负", a, tag="mat_lite", settle=1.2)
                return wait("等待材料远征结算")
        elif c == "frontier":
            if f.icon("frontier_done|frontier_done2", (870, 504, 410, 216), 0.82):
                return finish("已完成拓境战幕减负")
            if (
                self.hits["frontier_lite"]
                and not self.hits["frontier_confirm"]
                and f.text("消耗休假|挑战之星奖励|极境试炼", (292, 104, 722, 391))
                and f.yellow((395, 481, 490, 149))
            ):
                return click("确认使用休假券", (637, 557), tag="frontier_confirm", settle=1.25)
            if f.text("挑战之星", (832, 547, 448, 173)):
                if not self.hits["frontier_lite"] and (a := f.text("减负", (532, 517, 748, 203))):
                    return click("拓境战幕减负", a, tag="frontier_lite")
                return wait("核验拓境战幕状态")
        elif c == "arena_lite":
            if (
                f.text("当前积分|当前排名|挑战进度|挑战等级", (270, 103, 760, 332))
                and self.hits["arena_click"] > self.hits["arena_confirm"]
            ) and f.yellow((451, 461, 397, 143)):
                return click("确认战场减负", (634, 527), tag="arena_confirm", settle=1.35)
            if f.match("arena_hub", (0, 371, 287, 349), 0.78) or f.text("战场减负", (693, 578, 587, 142)):
                exhausted = f.text("次数.?0/|挑战次数不足|次数耗尽", (667, 523, 613, 197))
                if self.hits["arena_confirm"]:
                    selected = next((i for i in range(1, 4) if self.hits[f"reducing{i}"]), None)
                    if not selected:
                        return stop("未确认本次减负的首领")
                    if exhausted or f.grey((811, 600, 234, 119), 3500) or f.text("已减负|已完成减负"):
                        if not self.hits[f"boss{selected}"]:
                            return Step("mark", f"第 {selected} 个首领已减负", tag=f"boss{selected}")
                        return Step("return", "完成一位首领减负", tag="checkpoint")
                    return wait("等待本次战场减负结果，不切换首领")
                if exhausted:
                    return finish("战场挑战次数不足")
                if self.hits["arena_click"]:
                    return wait("等待单次战场减负确认，不切换首领")
                for i, y in enumerate((146, 257, 370), 1):
                    if self.hits[f"boss{i}"]:
                        continue
                    if not f.match("arena_selected", (4, y - 71, 343, 150), 0.81):
                        return click(f"查看第 {i} 个首领", (131, y), tag=f"arena_pick{i}")
                    button = (811, 600, 234, 119)
                    if f.text("减负", button) and f.color(button, (0, 169, 206), (77, 225, 255), 1650):
                        if not self.hits[f"reducing{i}"]:
                            return Step("mark", f"核对第 {i} 个首领", tag=f"reducing{i}")
                        return click(f"第 {i} 个首领减负", (917, 669), tag="arena_click", settle=1.15)
                    if f.grey(button, 3500):
                        return Step("mark", f"第 {i} 个首领不可再减负", tag=f"boss{i}")
                    return wait("等待战场减负按钮")
                return finish("三个首领均已检查")
            if self.hits["arena_open"] and f.text("未开启|尚未开放|解锁等级|记忆战场排行"):
                return finish("记忆战场当前未开放")
        elif c == "abyss_reward":
            if f.text("深渊任务", (0, 28, 291, 163)):
                if a := claim_button(f, (942, 100, 338, 537), r"^领取(奖励)?$"):
                    return click("收取深渊任务奖励", a, tag="abyss_claim")
                if f.text("进行中|已领取", (931, 88, 349, 526)) or f.match("abyss_done", (918, 74, 362, 313)):
                    return finish("深渊任务奖励已检查")
                return wait("核验深渊任务奖励")
            if a := f.text("^深渊任务$", (0, 304, 526, 331)):
                return click("打开深渊任务", a, tag="abyss_panel")
        elif c == "mirage":
            if f.text("虚境挑战书不足|无法进行挑战|通行证不足"):
                return stop("虚境挑战条件不足，未继续")
            if self.hits["mirage_stage"] and (
                f.match("mirage_floor", (511, 167, 481, 488), 0.76)
                or f.text("第[1-7]层", (634, 32, 614, 149))
            ):
                n = self.conf.floor
                if not f.text(f"第{n}层", (656, 26, 578, 155)):
                    if select := f.text(f"^(第)?{n}(层)?$", (88, 57, 559, 650), 0.78):
                        return click(f"选择第 {n} 层", select, tag="floor")
                    if self.hits["floor_drag"] < 3:
                        start, end = ((326, 497), (326, 235)) if n >= 4 else ((326, 229), (326, 527))
                        return click("查找目标层数", start, end=end, hold=485, tag="floor_drag")
                    return stop("未找到指定层数，未出击")
                toggle = (575, 577, 245, 143)
                if f.match("mirage_spend", toggle, 0.85):
                    if self.hits["toggle_off"]:
                        return stop("无法确认通行证已关闭")
                    return click("取消消耗时序通行证", (707, 665), tag="toggle_off")
                free = f.match("mirage_free", toggle, 0.82)
                first = f.text("首通免费", (889, 475, 391, 217))
                if not free and not first:
                    return wait("未确认关闭时序通行证，不会出击")
                if not first and not f.text(r"^([×xX])?1(次)?$", (795, 513, 194, 148), 0.79):
                    return wait("虚境单次挑战数量不明确，请设为 1 次")
                if a := f.text("^出击$|^战斗准备$", (870, 583, 410, 137)):
                    return click("进入虚境战斗准备", a, tag="mirage_start", settle=1.2)
                return wait("等待虚境出击")
            mode = self.conf.mirage_type
            region = (12, 103, 1257, 533)
            if (self.hits["mirage_open"] or f.text("幽寒之槛|煌然之地|轰鸣之殿|千刃之冢", region)) and (
                a := f.match(mode, region, 0.78) or f.text("^" + MIRAGE_TYPES[mode] + "$", region)
            ):
                return click("选择" + MIRAGE_TYPES[mode], a, tag="mirage_stage", settle=1.2)
        # A hub name is not permission to enter a fight. First verify a tab or prior navigation.
        tab = f.text("^出击$|^挑战$|^活动$", (367, 30, 675, 141))
        if tab or self.hits["entry"]:
            alias, expr, tag = {
                "materials": ("materials", "材料远征|材料活动", "mat_open"),
                "frontier": ("frontier", "拓境战幕", "frontier_open"),
                "arena_lite": ("arena", "记忆战场", "arena_open"),
                "abyss_reward": ("abyss", "超弦空间", "abyss_open"),
                "mirage": ("mirage", "万象虚境", "mirage_open"),
            }[c]
            if not self.hits[tag]:
                region = (9, 93, 1263, 589)
                if a := f.text(f"^({expr})$", region, 0.74) or f.match(alias, region, 0.79):
                    return click("进入" + expr.split("|")[0], a, tag=tag, settle=1.25)
                target = "出击" if c in ("materials", "frontier") else "挑战"
                if a := f.text("^" + target + "$", (399, 37, 529, 152)):
                    return click("选择" + target + "页签", a, tag="battle_tab", settle=1.1)
        return None

    def armada(self, f):
        c = self.code
        if f.text("申请加入|创建舰团|加入舰团|未加入舰团|舰团招募列表") and not f.text("舰团贡献|委托回收"):
            return Step("return", "未加入舰团，未申请或创建", tag="unconfirmed")
        if c == "commission":
            return self.commission(f)
        if c == "armada_week":
            if f.text("舰团贡献进度|每周刷新", (0, 61, 522, 233)):
                roi = (140, 121, 165, 188)
                if a := f.match("armada_reward", roi, 0.83):
                    return click("领取舰团贡献奖励", (max(45, a.xy[0] - 150), a.xy[1]), tag="contrib_claim")
                if f.icon("armada_none|armada_taken", roi, 0.8):
                    return finish(
                        "已领取舰团贡献奖励"
                        if self.hits["contrib_claim"] and self.hits["loot"]
                        else "舰团周贡献暂无可领取奖励"
                    )
                return wait("等待舰团贡献标志")
            if a := f.text("舰团贡献", (485, 535, 795, 185)):
                return click("打开舰团贡献", a)
        if c == "armada_pool":
            if f.text("舰团奖池", (0, 26, 357, 215)):
                if a := claim_button(f, (735, 592, 367, 115), r"^(领取|领取奖励|领取分配奖励)$"):
                    if self.hits["pool_claim"]:
                        return wait("等待上次分配结果")
                    return click("领取奖池分配", a, tag="pool_claim", settle=1.15)
                if f.text("查看上次分配|保存选择|无可领取|已领取|查看分配记录", (569, 503, 692, 217)):
                    return finish(
                        "已领取奖池分配，保留偏好"
                        if self.hits["pool_claim"] and self.hits["loot"]
                        else "奖池暂无可领分配，保留偏好"
                    )
                return wait("核对舰团奖池")
            if (
                f.match("commission", (0, 43, 192, 186), 0.81) or f.text("委托回收|申请新委托|委托任务")
            ) and (a := f.text("舰团奖池", (935, 28, 345, 335))):
                return click("查看舰团奖池", a, tag="pool", settle=1.15)
            if a := f.text("委托回收", (278, 517, 450, 203)):
                return click("进入委托回收", a, tag="commission", settle=1.18)
        if c in ("sim", "sim_reward"):
            if c == "sim" and self.hits["sim_lite"] and f.text("模拟作战室|减负确认", (413, 34, 543, 229)):
                if not self.hits["sim_ok"] and (
                    ok := claim_button(f, (457, 481, 403, 157), r"^(确认|确定|减负|确认减负)$")
                ):
                    return click("确认模拟作战室减负", ok, tag="sim_ok", settle=1.24)
                return wait("等待减负结果")
            if f.text("模拟作战室|战斗至今", (0, 37, 463, 315)):
                if a := claim_button(f, (952, 209, 328, 192), r"^领取(奖励)?$"):
                    return click("领取模拟作战奖励", a, tag="sim_claim", settle=1.2)
                roi = (989, 553, 291, 167)
                if c == "sim_reward":
                    if f.text(
                        "已领取|奖励已领|已完成|暂无奖励|一键减负|已减负|今日积分|累计积分|最高积分|积分奖励"
                    ):
                        return finish(
                            "已领取模拟作战奖励"
                            if self.hits["sim_claim"] and self.hits["loot"]
                            else "已检查模拟作战奖励，未减负"
                        )
                    return wait("等待模拟作战奖励状态")
                if a := f.text("^一键减负$", roi):
                    if f.grey(roi, 3800) and not f.yellow(roi):
                        return finish("当前不可再减负")
                    if not self.hits["sim_lite"] and f.yellow(roi):
                        return click("模拟作战一键减负", a, tag="sim_lite", settle=1.15)
                    return wait("等待模拟作战减负结果")
                if f.text("已减负|已完成|已结束"):
                    return finish("已检查模拟作战")
                return wait("等待模拟作战状态")
            if a := f.text("模拟作战室", (773, 43, 507, 275)):
                return click("打开模拟作战室", a, tag="sim_open", settle=1.2)
            if f.text("舰团贡献", (485, 535, 795, 185)) and f.text("委托回收", (278, 517, 450, 203)):
                return Step("return", "舰团首页未见模拟作战室，暂时跳过", tag="unconfirmed")
        return None

    def commission_refill(self, f):
        if f.text(
            "水晶|充值|体力|付费|是否消耗|兑换|商城|前往|获取途径|星石|不足请|金币不足|礼包|代币|购买次数",
            (122, 98, 1036, 540),
        ):
            return stop("不是可验证的舰团金币补全")
        if not (
            f.text("^快捷购买$", (441, 60, 421, 141), 0.9)
            and f.text("舰团奖池|回收委托", (1074, 54, 206, 259))
            and f.text("^提交$", (782, 600, 313, 120))
        ):
            return stop("缺少舰团委托背景或补全标题，未购买")
        number = next(
            (i for i in range(1, 9) if self.hits[f"refill_{i}"] and not self.hits[f"credited_{i}"]), None
        )
        if number is None:
            # On a fresh run, exit an existing dialog and re-establish the originating selection.
            if not self.hits["refill_review"] and (x := f.match("close", (984, 68, 131, 126), 0.88)):
                return click("先关闭已有补全页，重新核对首项缺口", x, tag="refill_review")
            return stop("未确认补全来源")
        if self.hits[f"gold_{number}"]:
            return wait("已点击一次金币补全，等待结果")
        coin = f.match("gold_coin", (735, 518, 195, 96), 0.91, scales=(0.95, 1.0, 1.05))
        if not coin or not f.yellow((739, 541, 311, 51), 7200):
            return stop("未核实金币图标，未补货")
        missing = f.text(r"^舰长还差.{1,20}[×xX*][1-9]\d{0,2}在此处快捷补全道具$", (503, 410, 615, 113), 0.84)
        item = f.text(r"^.{1,20}[×xX*]1$", (523, 155, 401, 93), 0.84)
        amount = f.text(r"^[1-9]\d{0,2}$", (431, 522, 98, 79), 0.92)
        gold = f.text(r"^[1-9]\d{0,7}购买$", (826, 527, 228, 87), 0.85)
        if not (missing and item and amount and gold):
            return wait("未同时识别材料、缺口、购买数量和金币金额")
        material, need = re.fullmatch(r"舰长还差(.+)[×xX*](\d+)在此处快捷补全道具", missing.label).groups()
        if material != item.label[:-2]:
            return stop("补全道具与缺口不一致，未购买")
        quantity = int(amount.label)
        price = int(gold.label[:-2])
        if price % quantity or coin.xy[0] >= gold.xy[0] or abs(coin.xy[1] - gold.xy[1]) > 11:
            return stop("金币金额与数量不符，未购买")
        if material == "崩坏碎片" and price != 7000 * quantity:
            return stop("崩坏碎片金币单价发生变化，未购买")
        proof = f"{material}|{need}|{price // quantity}"
        if self.conf.refill_max and not self.hits[f"max_{number}"]:
            target = f.text("^最大$", (588, 519, 127, 97), 0.9)
            if target and f.yellow((601, 543, 85, 44), 1150):
                return replace(
                    click("选择游戏内最大补全数量", target, tag=f"max_{number}", settle=1.12), proof=proof
                )
            return wait("正在核对金币补全的最大按钮")
        if self.conf.refill_max:
            if self.refill_sources.get(f"max_{number}") != proof:
                return stop("选择最大后道具、缺口或单价变化，未购买")
            if quantity != 99:
                return (
                    wait("等待最大数量 99 生效，未购买")
                    if amount.label == need
                    else stop("未能核对本版本的最大数量，未购买")
                )
        elif need != amount.label:
            return stop(f"缺口 {need}，界面为 {quantity} 件、{gold.label[:-2]} 金币，未扣款")
        if quantity < int(need):
            return stop("补全数量低于缺口，未购买")
        second = f.local_text(r"^\d{1,3}$", (452, 533, 54, 54), single=True, confidence=0.88)
        if not second or second.label != amount.label:
            return wait("数量复核未通过，未购买")
        mode = "按最大补货" if self.conf.refill_max else "按缺口补全"
        return click(f"{mode}{material} ×{quantity} · {price} 金币", gold, tag=f"gold_{number}", settle=3.15)

    def commission(self, f):
        # A count is a one-time authorization to submit the current game selection.
        # Only the already highlighted first item can open the optional gold dialog.
        pending = next(
            (n for n in range(1, 9) if self.hits[f"submit_{n}"] and not self.hits[f"credited_{n}"]), None
        )
        if pending:
            if ok := f.text("^提交委托(物品)?$", (665, 480, 362, 166), 0.8):
                if not self.hits[f"verify_{pending}"] and f.yellow((673, 505, 320, 109), 1600):
                    return click("确认提交游戏已选材料", ok, tag=f"verify_{pending}", settle=1.25)
                return wait("等待材料提交回执")
            if deposit := f.text("^放入舰团奖[励]?池$", (370, 426, 520, 218), 0.77):
                if not self.hits[f"pool_{pending}"]:
                    return click("将本次委托奖励放入舰团奖池", deposit, tag=f"pool_{pending}", settle=1.2)
                return wait("等待委托奖励入池")
        application = f.text("委托申请次数", (0, 76, 472, 123)) and f.text("回收委托", (140, 150, 561, 95))
        if (
            (application or (self.hits["request"] and not self.hits["apply"]))
            and not self.hits["apply"]
            and (apply := f.text("^一键申请$", (903, 55, 377, 186), 0.8))
        ):
            return click("按游戏当前设置一键申请", apply, tag="apply", settle=1.35)
        if application:
            if not self.conf.first_commission:
                return Step("return", "没有一键申请，未启用首项委托", tag="unconfirmed")
            if self.hits["accept"] or self.hits["apply"]:
                return wait("等待申请结果")
            if not f.text("0/1", (0, 76, 472, 123), 0.73):
                return wait("未核对申请次数 0/1")
            # Position stays on the left side of the first yellow button. The live PC
            # client can have a small animated overlay hiding the caption on its right.
            accept = f.text("^接受$", (1010, 212, 227, 106), 0.8)
            if (
                not accept
                and f.text("委托报酬", (735, 148, 337, 96))
                and f.text("^接受$", (995, 364, 253, 114))
            ):
                accept = (1063, 269)
            if accept and f.yellow((1037, 245, 78, 47), 1520):
                return click("无一键申请，接受首项回收委托", (1063, 269), tag="accept", settle=1.35)
            return wait("只核对第一项回收委托，不选择其他行")
        if f.match("commission", (5, 61, 146, 148), 0.8) or f.text(
            "申请新委托|提交次数|剩余提交|委托回收", (0, 40, 420, 680)
        ):
            counter = f.text(r"(?<!\d)[0-8]/8(?!\d)", (1062, 571, 218, 149), 0.72)
            if not counter and f.text("提交|申请新委托", (0, 550, 1111, 170)):
                counter = f.local_text(r"(?<!\d)[0-8]/8(?!\d)", (1080, 596, 195, 115), confidence=0.76)
            if not counter:
                return wait("未看清右下角委托剩余次数，未提交")
            n = int(re.search(r"([0-8])/8", counter.label)[1])
            if pending:
                if n == pending - 1:
                    return Step("mark", f"已核对委托剩余 {n}/8", tag=f"credited_{pending}")
                if n != pending:
                    return stop("委托剩余次数出现跳变，未再次提交")
                if (
                    n == pending
                    and self.hits[f"gold_{n}"]
                    and not self.hits[f"retry_{n}"]
                    and self.last == f"submit_{n}"
                    and f.text("回收委托", (18, 81, 269, 96))
                    and f.text("今日剩余次数", (1088, 578, 192, 92))
                    and f.text("委托贡献", (370, 620, 204, 95))
                    and f.yellow((839, 613, 208, 72), 5000)
                    and (a := f.text("^提交$", (815, 598, 260, 107), 0.9))
                ):
                    return click(
                        f"补货后复核提交键仍亮，重新打开第 {9 - n} 次提交", a, tag=f"retry_{n}", settle=1.2
                    )
                return wait("等待委托次数减少，不重复提交")
            if not n:
                return finish("今日舰团委托已完成，剩余 0/8")
            if any(self.hits[f"submit_{k}"] for k in range(1, n + 1)):
                return stop("委托次数异常，未重复提交")
            submit = f.text(
                "^((一键)?提交(委托|物品|道具|材料|委托物品)?|完成委托)$", (783, 557, 315, 160), 0.8
            )
            if submit and f.yellow((819, 607, 263, 88), 2800):
                return click(
                    f"提交当前委托材料 · 剩余 {n}/8", submit, tag=f"submit_{n}", settle=1.6, hold=105
                )
            if (
                submit
                and f.grey((841, 618, 205, 59), 3400)
                and f.text("^回收委托$", (28, 82, 290, 90))
                and f.text("今日剩余次数", (1088, 578, 192, 92))
            ):
                if self.conf.refill and self.conf.first_commission:
                    if not self.hits[f"refill_{n}"] and f.color(
                        (47, 153, 166, 183), (233, 233, 233), (255, 255, 255), 1900
                    ):
                        return click("查看首项缺货的快捷补全方式", (123, 226), tag=f"refill_{n}", settle=1.24)
                    if self.hits[f"refill_{n}"]:
                        return wait("等待快捷补全窗口，不重复点选")
                return Step("return", "当前委托材料不足，未补货", tag="unconfirmed")
            request = f.text("申请新委托", (0, 546, 403, 174), 0.77)
            if request and f.yellow((30, 603, 310, 95), 3000) and not self.hits["request"]:
                return click("查看新委托申请", request, tag="request", settle=1.2)
            if f.text("^一键申请$", (903, 55, 377, 186), 0.8) and not self.hits["apply"]:
                return click(
                    "按游戏当前设置一键申请",
                    f.text("^一键申请$", (903, 55, 377, 186), 0.8),
                    tag="apply",
                    settle=1.35,
                )
            return wait("等待可提交的已有选择或可核对的首项材料")
        if a := f.text("^委托回收$", (308, 567, 372, 153)):
            return click("进入委托回收", a, tag="commission", settle=1.25)
        return None

    def free_trial(self, f):
        # The PC edition explicitly prints “消耗体力 - 0”, even on free classroom fights.
        # Verify both the whole label and a second, isolated OCR of the rightmost zero.
        zero = r"^消耗体力[-−—:]?0$"
        cost = f.text(zero, (614, 623, 292, 95), 0.91)
        trial = f.text("^试用$", (31, 383, 195, 107), 0.84)
        role = f.text(LESSONS[self.conf.lesson].strip("^$"), (26, 516, 569, 123), 0.7)
        ready = f.text("^开战$", (947, 588, 332, 129), 0.86)
        if not (cost and trial and (role or self.hits["lesson_prepare"]) and ready):
            return stop("未同时确认零体力、指定教学角色及试用标记，未开战")
        if f.text(
            "确定|挑战次数|锁定装备|装备锁定|正式战斗|保存|购买|是否|是否退出|预设队伍|体力不足"
        ) or any(
            h != cost and h.score >= 0.62 and re.search("消耗|挑战书|通行证|体力", h.label) for h in f.words
        ):
            return stop("有其他费用、编队或确认提示，未开战")
        if not f.yellow((979, 626, 285, 77), 5000):
            return wait("未识别到启用的开战按钮")
        if not (
            f.local_text(zero, (669, 645, 170, 56), single=True, confidence=0.84)
            and f.local_text("^0$", (800, 652, 29, 41), single=True, confidence=0.87)
        ):
            return stop("体力数字二次核对失败，未开战")
        return click("试用角色及 0 体力已核实，进入教学", ready, tag="launched", settle=2.05)

    def practice(self, f):
        """Follow only explicitly named training controls. Never fall through to ranked start."""
        if self.hits["launched"]:
            return Step("battle", "核验训练画面")
        if f.match("pause", (0, 0, 178, 141), 0.82) and f.text(
            LESSONS[self.conf.lesson].strip("^$"), (0, 236, 364, 224), 0.75
        ):
            from .battle import guide_scores, has_health_bar, lesson_speech
            from .training import end_notice, interaction

            if lesson_speech(f) or (
                has_health_bar(f) and (guide_scores(f) or end_notice(f) or interaction(f))
            ):
                return Step("battle", "继续已识别的角色教学")
        if self.hits["lesson_prepare"]:
            if f.text(
                "消耗|体力不足|挑战书|挑战次数|装备锁定|女武神锁定|正式挑战|充值|购买|保存预设|确定保存|是否退出|放弃关卡"
            ):
                return stop("教学准备存在消耗或正式模式，已停止")
            if f.icon("pause|arena_hud", (0, 0, 203, 216), 0.78):
                return Step("battle", "核验关内教学 HUD")
            return wait("等待教学阵容载入或确认开战按钮")
        if (
            f.text("基础战斗教学1", (12, 64, 478, 144), 0.82)
            and f.text("教学关卡|主要内容", (8, 361, 545, 190))
            and f.text("可能掉落|当前记录|基础战斗教学1", (478, 49, 704, 199))
        ):
            if f.text("消耗|体力|挑战书|挑战次数|快速完成|正式挑战|[×x][1-9]", (27, 255, 1250, 465)):
                return stop("教学详情可能有消耗，未进入")
            if not self.hits["lesson_1"] and not f.text(
                LESSONS[self.conf.lesson].strip("^$"), (0, 372, 515, 159), 0.73
            ):
                return wait("请核对教学角色")
            if (a := f.text("^战斗准备$", (910, 596, 370, 124), 0.88)) and f.yellow(
                (958, 628, 300, 83), 5400
            ):
                return click("确认基础教学未标示消耗，进入战斗准备", a, tag="lesson_prepare", settle=1.45)
            return wait("核对教学准备按钮")
        if self.hits["lesson_1"]:
            if f.text("消耗|体力不足|挑战书|出战后|付费|购买|正式模式|是否退出|放弃关卡"):
                return stop("本页有消耗、退出或正式模式提示，未操作")
            if f.icon("pause|arena_hud", (0, 0, 203, 216), 0.75):
                return Step("battle", "检测到关内画面，核对基础战斗教学")
            if (
                f.text("基础战斗教学1|教学试用|试用角色|训练关卡")
                and f.text("试用角色|试用女武神|^试用$|本关卡不消耗|免费进入|消耗0体力")
                and (a := f.text("^(开战|战斗开始|开始训练|进入教学)$", (821, 525, 459, 195), 0.82))
            ):
                return wait("等待试用和零体力双重确认")
            if f.text("教学|练习|角色试用|开始训练") and (
                a := f.text("^点击(屏幕|空白处|任意处)继续$", (226, 367, 973, 343), 0.85)
            ):
                return click("继续教学说明", a, tag="lesson_next", settle=1.1)
            return wait("等待教学加载或试用角色确认")
        if self.hits["practice_prep"]:
            if f.text("正式战斗|正式模式|讨伐模式|保存阵容|保存预设"):
                return stop("出现正式模式或保存操作，已停止训练")
            return wait("只允许从标明 0 体力的试用教学开战")
        if f.text("上期排名结算|排名奖励", (388, 35, 508, 335)):
            if a := f.text("^(确认|确定|知道了)$", (388, 411, 508, 266)):
                return click("关闭上期战场通知", a, tag="rank_notice")
            return wait("等待战场通知关闭")
        arena = f.match("arena_hub", (0, 360, 315, 360), 0.78) or f.text(
            "战场减负|本周战绩|记忆战场排行|讨伐次数"
        )
        if arena or self.hits["arena_open"] or self.hits["training_tab"]:
            if (
                a := f.text("^(开始训练|进入训练|训练战斗|训练开始|前往训练)$", (580, 340, 700, 380), 0.8)
            ) and not f.text("训练消耗|体力消耗|消耗次数"):
                return click("进入免费训练准备", a, tag="practice_prep", settle=1.32)
            if (
                a := f.text("^(训练模式|战场训练|训练战场|模拟训练|训练)$", (0, 30, 1280, 690), 0.81)
            ) and not self.hits["training_tab"]:
                return click("选择战场训练入口", a, tag="training_tab", settle=1.35)
            if (
                not self.hits["training_tab"]
                and f.text("战场减负", (786, 574, 494, 146))
                and f.text("今日剩余挑战次数", (931, 545, 349, 175))
                and not self.hits["exit_arena"]
            ) and (arrow := f.match("back", (0, 0, 152, 98), 0.88)):
                return click("此页仅有正式挑战，返回出击菜单", arrow, tag="exit_arena", settle=1.55)
            return wait("等待明确的训练入口，不点战斗开始或减负")
        if bridge(f):
            a = bridge_buttons(f)["出击"]
            if a and _level(f, a) > 84:
                return click("舰桥 → 出击", a, tag="entry", settle=1.45)
            return wait("等待出击入口")
        if f.text("星之环教学|机制教学|角色教学", (413, 47, 867, 113)) and f.text(
            "^全部$|^次生银翼$|^时序之律者$", (121, 143, 1142, 534)
        ):
            if self.hits["lesson_role"]:
                return wait("等候教学角色详情")
            if a := f.text(LESSONS[self.conf.lesson], (132, 180, 1123, 490), 0.77):
                return click("查看角色教学 · " + self.conf.lesson, a, tag="lesson_role", settle=1.5)
            return wait("未看到指定教学角色，未切换其他角色")
        if (
            f.text("^角色教学$", (333, 56, 532, 164))
            and f.text(LESSONS[self.conf.lesson], (365, 141, 427, 112), 0.78)
            and f.text("点击播放视频|角色攻略")
            and f.text("基础战斗教学2", (820, 247, 431, 155))
        ):
            if f.text("消耗|体力不足|挑战书|次数不足|限时购买"):
                return stop("未确认免费教学，已停止")
            if first := f.text("基础战斗教学1", (515, 246, 265, 146), 0.88):
                if f.color((720, 280, 63, 69), (31, 202, 113), (143, 255, 244), 150):
                    return click("进入已通关的基础战斗教学 1", first, tag="lesson_1", settle=2.1)
                return wait("基础战斗教学 1 未显示通关勾，保留首次进度")
        lesson_info = self.hits["lesson_role"] or (
            f.text(LESSONS[self.conf.lesson], (0, 0, 1280, 720), 0.78)
            and f.text("技能教学|战斗教学|输出循环|教学关卡|自由训练|队伍教学|自由练习|试用角色")
        )
        if lesson_info:
            if f.text("体力消耗|消耗体力|挑战书|消耗次数|正式模式|快速完成|购买次数"):
                return stop("教学页含消耗提示，未开战")
            if f.match("pause", (0, 0, 192, 162), 0.8) and self.hits["lesson_free"]:
                return Step("battle", "核验课堂训练 HUD")
            if self.hits["lesson_free"]:
                if a := f.text(
                    "^(开始训练|进入训练|训练开始|开始练习|进入练习)$", (672, 391, 608, 329), 0.82
                ):
                    return wait("自由训练未显示试用和零体力，不开战")
                return wait("核对角色自由训练入口")
            if a := f.text("^(自由训练|自由练习|实战训练|自由演练|实战练习)$", (5, 107, 1273, 611), 0.81):
                return click("查看" + a.label, a, tag="lesson_free", settle=2)
            return wait("核对教学内容和免费练习方式")
        if not self.hits["lesson_hub"] and (
            a := f.text("^(战术课堂|战术教学|教学关卡|操作教学|实战训练场|训练场)$", (3, 48, 1276, 646), 0.8)
        ):
            return click("打开" + a.label, a, tag="lesson_hub", settle=1.4)
        if (
            (
                a := f.text(
                    "^(角色教学|基础教学|角色训练|实战训练|自由训练|战斗教学)$", (6, 79, 1267, 617), 0.8
                )
            )
            and self.hits["lesson_hub"]
            and not self.hits["lesson_tab"]
        ):
            return click("查看" + a.label, a, tag="lesson_tab", settle=1.42)
        if self.hits["lesson_hub"]:
            return wait("核对教学关与可用角色，未开战")
        menu = f.text("^挑战$|^出击$|^活动$", (300, 0, 780, 211))
        if (
            menu
            and f.text("材料远征|记忆战场|万象虚境|超弦空间|主线|开放世界")
            and (a := f.text("^活动$", (340, 20, 720, 176)))
            and not self.hits["activity_tab"]
        ):
            return click("查看活动中的教学入口", a, tag="activity_tab", settle=1.5)
        return wait("查找战术课堂与免费教学入口")

    def formation(self, f):
        team = self.team
        pos = team.position
        if f.text(
            "不可出战|未解锁|无法出战|无法使用|阵容不符合|角色冲突|条件不符|出战后|锁定装备|装备锁定|尚未选择女武神|未选择女武神"
        ):
            return stop("编队有冲突、锁定或不满足条件，未开战")
        if f.text(
            "保存(编队|队伍|预设)|覆盖(队伍|编队|预设)|是否(替换|保存)|确定要|改名|清空队伍",
            (241, 90, 866, 511),
        ):
            return stop("存在改写或覆盖预设提示，已停止")
        picker = f.text("预设队伍|预设编队", (1041, 0, 239, 91))
        if picker:
            if not pos:
                return stop("已在预设页，请指定编队或先返回准备页")
            x, y, w, h = TEAM_RECTS[pos]
            if team.expected.strip():
                label = normalize(team.expected)
                name_roi = (max(0, x - 220), max(0, y - 15), w + 209, h + 100)
                a = f.text("^" + re.escape(label) + "$", name_roi, 0.77)
                if not a:
                    return wait("队名与预设不符或看不清，未选队")
            selected = f.icon("preset_selected|preset_alt", (x, y, w, h), 0.85)
            if selected:
                if self.hits["team_ok"]:
                    return wait("等待预设页关闭")
                ok = f.text(
                    "^(确定|确认|选择|应用|使用|使用队伍|选择队伍|确定选择|选择编队|编队)$",
                    (884, 570, 396, 150),
                )
                if not ok:
                    return wait("已核对选中标记，等待队伍确认按钮")
                return click("确认目标预设队伍", ok, tag="team_ok", settle=1.2)
            if self.hits["team_choose"] >= 2:
                return stop("未看到目标编队的选中标记，不会出击")
            return click("选择指定预设队伍", TEAM_POINTS[pos], tag="team_choose", settle=1.05)
        entry = f.text("预设队伍|预设编队", (245, 25, 542, 175)) or f.text("^预设队伍$", (805, 32, 464, 169))
        ready = f.text("^(开战|开始战斗|战斗开始|出击)$", (880, 561, 400, 159))
        if pos and not self.hits["team_ok"]:
            if self.hits["team_choose"] and ready:
                return stop("编队页意外关闭，未确认选中目标队伍")
            if entry:
                return click("打开预设队伍", entry, tag="team_open", settle=1.1)
        elif ready and (
            entry
            or f.text("队伍增益|队长技能|队伍配置|选择女武神|特殊规则|队伍编辑|战斗力|队伍加成|助战角色")
            or self.hits["team_ok"]
        ):
            if self.code == "prepare":
                return Step("done", f"已核对「{team.name}」，停在开战前")
            if self.hits["launched"]:
                return wait("等待加载战斗")
            return click("确认开战", ready, tag="launched", settle=1.6)
        if a := f.text("^战斗准备$", (842, 525, 438, 195)):
            return click("进入战斗准备", a, tag="prepare", settle=1.23)
        return wait("请停在战斗准备或编队界面")
