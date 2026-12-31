# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Win32 frontend. Foreground-only, no hooks, game memory, driver or background input."""

from __future__ import annotations

import ctypes as c
import sys
import time
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .vision import Point, canonical

if sys.platform != "win32":
    raise OSError("仅支持 Windows 10/11 原生 PC 客户端")

u = c.WinDLL("user32", use_last_error=True)
g = c.WinDLL("gdi32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
PTR = c.c_void_p
UINT = w.UINT
DWORD = w.DWORD
LONG = w.LONG
INT = c.c_int
BOOL = w.BOOL
POINT = w.POINT
P = c.POINTER


def api(dll, name, ret, *args):
    fn = getattr(dll, name)
    fn.restype = ret
    fn.argtypes = list(args)
    return fn


def dpi_aware():
    # The packaged manifest may already have requested this context.
    api(u, "SetProcessDpiAwarenessContext", BOOL, PTR)(-4)


class Mouse(c.Structure):
    _fields_ = [
        ("dx", LONG),
        ("dy", LONG),
        ("data", DWORD),
        ("flags", DWORD),
        ("time", DWORD),
        ("extra", c.c_size_t),
    ]


class Key(c.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", DWORD), ("time", DWORD), ("extra", c.c_size_t)]


class Event(c.Union):
    _fields_ = [("mouse", Mouse), ("key", Key)]


class Input(c.Structure):
    _fields_ = [("type", DWORD), ("event", Event)]


class Header(c.Structure):
    _fields_ = [
        ("size", DWORD),
        ("width", LONG),
        ("height", LONG),
        ("planes", w.WORD),
        ("depth", w.WORD),
        ("compression", DWORD),
        ("size_image", DWORD),
        ("x", LONG),
        ("y", LONG),
        ("used", DWORD),
        ("important", DWORD),
    ]


enum_proc = c.WINFUNCTYPE(BOOL, PTR, w.LPARAM)
enum_windows = api(u, "EnumWindows", BOOL, enum_proc, w.LPARAM)
is_window = api(u, "IsWindow", BOOL, PTR)
visible = api(u, "IsWindowVisible", BOOL, PTR)
minimized = api(u, "IsIconic", BOOL, PTR)
foreground = api(u, "GetForegroundWindow", PTR)
set_window_pos = api(u, "SetWindowPos", BOOL, PTR, PTR, INT, INT, INT, INT, UINT)
set_foreground = api(u, "SetForegroundWindow", BOOL, PTR)
show_async = api(u, "ShowWindowAsync", BOOL, PTR, INT)
get_class = api(u, "GetClassNameW", INT, PTR, w.LPWSTR, INT)
get_title = api(u, "GetWindowTextW", INT, PTR, w.LPWSTR, INT)
get_pid = api(u, "GetWindowThreadProcessId", DWORD, PTR, P(DWORD))
open_query = api(kernel, "OpenProcess", PTR, DWORD, BOOL, DWORD)
query_name = api(kernel, "QueryFullProcessImageNameW", BOOL, PTR, DWORD, w.LPWSTR, P(DWORD))
close_handle = api(kernel, "CloseHandle", BOOL, PTR)
client_rect = api(u, "GetClientRect", BOOL, PTR, P(w.RECT))
to_screen = api(u, "ClientToScreen", BOOL, PTR, P(POINT))
window_point = api(u, "WindowFromPoint", PTR, POINT)
get_root = api(u, "GetAncestor", PTR, PTR, UINT)
get_dc = api(u, "GetDC", PTR, PTR)
release_dc = api(u, "ReleaseDC", INT, PTR, PTR)
create_dc = api(g, "CreateCompatibleDC", PTR, PTR)
delete_dc = api(g, "DeleteDC", BOOL, PTR)
create_dib = api(g, "CreateDIBSection", PTR, PTR, P(Header), UINT, P(PTR), PTR, DWORD)
select_obj = api(g, "SelectObject", PTR, PTR, PTR)
delete_obj = api(g, "DeleteObject", BOOL, PTR)
blit = api(g, "BitBlt", BOOL, PTR, INT, INT, INT, INT, PTR, INT, INT, DWORD)
flush = api(g, "GdiFlush", BOOL)
print_window = api(u, "PrintWindow", BOOL, PTR, PTR, UINT)
pressed = api(u, "GetAsyncKeyState", c.c_short, INT)
map_key = api(u, "MapVirtualKeyW", UINT, UINT, UINT)
send_input = api(u, "SendInput", UINT, UINT, P(Input), INT)
set_cursor = api(u, "SetCursorPos", BOOL, INT, INT)
get_cursor = api(u, "GetCursorPos", BOOL, P(POINT))


def position_overlay(hwnd, bounds):
    """Place our click-through tool window in physical client coordinates, without activation."""
    # HWND_TOPMOST, SWP_NOACTIVATE. Never move or activate the game here.
    return bool(set_window_pos(hwnd, -1, *bounds, 0x0010))


class Interrupted(RuntimeError):
    """The runner must release its input and stop before acquiring another frame."""


class NotReady(Interrupted):
    pass


class MissingWindow(NotReady):
    """No verified Unity window. Only this state permits checking for a cold start."""


class ProcessEntry(c.Structure):
    _fields_ = [
        ("size", DWORD),
        ("usage", DWORD),
        ("pid", DWORD),
        ("heap", c.c_size_t),
        ("module", DWORD),
        ("threads", DWORD),
        ("parent", DWORD),
        ("priority", LONG),
        ("flags", DWORD),
        ("exe", w.WCHAR * 260),
    ]


def game_running():
    """Check executable names even while Unity is loading or its window is hidden."""
    snapshot = api(kernel, "CreateToolhelp32Snapshot", PTR, DWORD, DWORD)
    first = api(kernel, "Process32FirstW", BOOL, PTR, P(ProcessEntry))
    next_entry = api(kernel, "Process32NextW", BOOL, PTR, P(ProcessEntry))
    handle = snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if handle in (None, PTR(-1).value):
        raise NotReady("无法核实游戏是否运行，为避免重复启动，请手动打开游戏")
    try:
        entry = ProcessEntry()
        entry.size = c.sizeof(entry)
        ok = first(handle, c.byref(entry))
        while ok:
            if entry.exe.casefold() == "bh3.exe":
                return True
            ok = next_entry(handle, c.byref(entry))
        if c.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise NotReady("无法核实游戏是否运行，为避免重复启动，请手动打开游戏")
        return False
    finally:
        close_handle(handle)


def key_down(vk: int) -> bool:
    return bool(pressed(vk) & 0x8000)


def pid_of(hwnd: int) -> int:
    pid = DWORD()
    get_pid(hwnd, c.byref(pid))
    return pid.value


def is_bh3(pid: int) -> bool:
    # PROCESS_QUERY_LIMITED_INFORMATION permits reading the executable file name only here.
    h = open_query(0x1000, False, pid)
    if not h:
        return False
    try:
        buf = c.create_unicode_buffer(32768)
        n = DWORD(len(buf))
        return bool(query_name(h, 0, buf, c.byref(n)) and Path(buf.value).name.casefold() == "bh3.exe")
    finally:
        close_handle(h)


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int

    @classmethod
    def find(cls) -> Window:
        results = []

        @enum_proc
        def check(hwnd, _):
            if visible(hwnd):
                buf = c.create_unicode_buffer(256)
                get_title(hwnd, buf, len(buf))
                if buf.value in ("崩坏3", "崩坏3 Steam版", "Honkai Impact 3", "Honkai Impact 3rd"):
                    get_class(hwnd, buf, len(buf))
                    if buf.value == "UnityWndClass":
                        pid = pid_of(hwnd)
                        if is_bh3(pid):
                            results.append(cls(hwnd, pid))
            return True

        if not enum_windows(check, 0):
            raise NotReady("无法枚举游戏窗口，请检查窗口与权限")
        if not results:
            raise MissingWindow("未发现崩坏3游戏窗口")
        if len(results) > 1:
            raise Interrupted("检测到多个崩坏3游戏窗口，请仅保留一个再开始")
        return results[0]

    def activate(self):
        """Ask Windows for focus once at task start. Never bypass a denied foreground request."""
        if is_window(self.hwnd) and pid_of(self.hwnd) == self.pid and is_bh3(self.pid):
            if minimized(self.hwnd):
                show_async(self.hwnd, 9)  # SW_RESTORE
            if foreground() != self.hwnd:
                set_foreground(self.hwnd)

    def geometry(self):
        if not is_window(self.hwnd) or pid_of(self.hwnd) != self.pid:
            raise Interrupted("游戏已退出或窗口已更换")
        if minimized(self.hwnd) or not visible(self.hwnd):
            raise NotReady("请将崩坏3从最小化恢复")
        rect, p = w.RECT(), POINT(0, 0)
        if not client_rect(self.hwnd, c.byref(rect)) or not to_screen(self.hwnd, c.byref(p)):
            raise NotReady("无法确定游戏客户区")
        width, height = rect.right, rect.bottom
        if (
            width < 960
            or height < 540
            or width > 8192
            or height > 4608
            or abs(width / height - 16 / 9) > 0.022
        ):
            raise NotReady(f"当前为 {width}×{height}，请在游戏内选择 16∶9 分辨率")
        return p.x, p.y, width, height

    def at_point(self, x: int, y: int) -> bool:
        return get_root(window_point(POINT(x, y)), 2) == self.hwnd

    def check(self, geometry=None, grid=False):
        if foreground() != self.hwnd:
            raise NotReady("崩坏3不在前台，已停止输入")
        current = self.geometry()
        if geometry is not None and current != geometry:
            raise Interrupted("游戏窗口大小或位置已变，请重新识别")
        if grid:
            x, y, width, height = current
            for fx in (0.06, 0.27, 0.5, 0.73, 0.94):
                for fy in (0.08, 0.32, 0.5, 0.72, 0.92):
                    if not self.at_point(x + int(width * fx), y + int(height * fy)):
                        raise NotReady("游戏窗口被遮挡，请移开遮挡窗口")
        return current


class Camera:
    """Owns a reusable client-sized top-down DIB. Close on the same thread."""

    def __init__(self, window: Window, *, method="screen"):
        if method not in {"screen", "print"}:
            raise ValueError("截图方式错误")
        self.win, self.method = window, method
        self.bounds = window.geometry()
        _, _, self.w, self.h = self.bounds
        self.dc = self.mem = self.bitmap = self.old = None
        try:
            self.dc = get_dc(window.hwnd)
            if not self.dc:
                raise Interrupted("无法获取游戏窗口设备上下文")
            self.mem = create_dc(self.dc)
            header = Header(c.sizeof(Header), self.w, -self.h, 1, 32)
            data = PTR()
            self.bitmap = create_dib(self.dc, c.byref(header), 0, c.byref(data), None, 0)
            if not self.bitmap or not self.mem or not data.value:
                raise Interrupted("分配截图缓冲区失败")
            self.old = select_obj(self.mem, self.bitmap)
            if not self.old:
                raise Interrupted("初始化截图失败")
            buf = (c.c_ubyte * (self.w * self.h * 4)).from_address(data.value)
            self.array = np.ctypeslib.as_array(buf).reshape(self.h, self.w, 4)
        except BaseException:
            self.close()
            raise

    def read(self, *, preview=False):
        # Diagnostic PrintWindow can inspect a window without exposing any other desktop pixels.
        only_client = preview and self.method == "print"
        if not only_client:
            self.win.check(self.bounds, grid=True)
        elif self.win.geometry() != self.bounds:
            raise Interrupted("窗口位置已变化")
        if self.method == "print":
            ok = print_window(self.win.hwnd, self.mem, 3)
        else:
            ok = blit(self.mem, 0, 0, self.w, self.h, self.dc, 0, 0, 0x00CC0020)
        flush()
        if not ok:
            raise Interrupted("无法截图，请检查游戏窗口或切换截图方式")
        if not only_client:
            self.win.check(self.bounds, grid=preview)
        arr = self.array
        if self.w != 1280:
            arr = canonical(arr)
        img = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
        if img[::10, ::10].max() < 5:
            raise NotReady("游戏画面全黑，请等待加载或更换截图方式")
        return img

    def close(self):
        if self.old:
            select_obj(self.mem, self.old)
            self.old = None
        if self.bitmap:
            delete_obj(self.bitmap)
            self.bitmap = None
        if self.mem:
            delete_dc(self.mem)
            self.mem = None
        if self.dc:
            release_dc(self.win.hwnd, self.dc)
            self.dc = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def vk_for(key: str):
    if key in {"SHIFT", "SPACE", "ENTER", "LALT"}:
        return {"SHIFT": 0xA0, "SPACE": 32, "ENTER": 13, "LALT": 0xA4}[key]
    if len(key) == 1 and key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
        return ord(key)
    raise ValueError("按键只支持 A-Z、0-9、Shift 与 Space")


def emit(event):
    if send_input(1, c.byref(event), c.sizeof(Input)) != 1:
        raise Interrupted("Windows 拒绝了输入，已停止。请核对游戏与助手的权限级别")


class Controls:
    """Sends only compiled, validated actions, releasing anything held on all exit paths."""

    def __init__(self, window, bounds, checkpoint):
        self.win, self.bounds, self.checkpoint = window, bounds, checkpoint
        self.held = set()
        self.mouse = False

    def guard(self):
        self.checkpoint()
        self.win.check(self.bounds)
        if (
            any(key_down(vk) for vk in (0x11, 0xA5, 0x5B, 0x5C, 0xA1))
            or (0xA0 not in self.held and key_down(0xA0))
            or (0xA4 not in self.held and key_down(0x12))
        ):
            raise Interrupted("检测到系统组合键，已停止输入")
        if not self.mouse and (key_down(1) or key_down(2)):
            raise Interrupted("检测到鼠标操作，已停止输入")

    def wait(self, ms):
        end = time.monotonic() + ms / 1000
        while True:
            self.guard()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(0.018, left))

    def key(self, key, down):
        vk = vk_for(key)
        if down:
            if vk in self.held:
                return
            self.guard()
            if key_down(vk):
                raise Interrupted("检测到手动按键，已停止输入")
        elif vk not in self.held:
            return
        code = map_key(vk, 0)
        if not code:
            raise Interrupted("键盘映射不可用")
        emit(Input(1, Event(key=Key(0, code, 8 if down else 10, 0, 0))))
        if down:
            self.held.add(vk)
        else:
            self.held.discard(vk)

    def turn_view(self, dx, *, unlock=False):
        """Pan inside the empty centre of a verified Realm field, away from HUD buttons."""
        if type(dx) is not int or not 22 <= abs(dx) <= 225:
            raise Interrupted("乐土镜头拖动距离越界")
        self.win.check(self.bounds, grid=True)
        try:
            if unlock:
                self.key("LALT", True)
                self.wait(90)
            self.click((640, 378), hold=205 if abs(dx) > 140 else 135, end=(640 + dx, 378))
        finally:
            # release() lifts the mouse before Alt even on a focus change or F9.
            self.release()

    def realm_reward(self, point):
        # In the PC realm lobby Alt temporarily unlocks the cursor. No other key is sent.
        if not (838 <= point[0] < 1280 and 0 <= point[1] < 246):
            raise Interrupted("乐土领奖位置异常")
        self.win.check(self.bounds, grid=True)
        try:
            self.key("LALT", True)
            self.wait(125)
            self.click(point)
        finally:
            self.release()

    def next_lesson_line(self):
        # Reserved for a double-confirmed classroom help bubble. Not configurable as a combat action.
        self.win.check(self.bounds, grid=True)
        try:
            self.key("ENTER", True)
            self.wait(86)
        finally:
            self.release()

    def move(self, point: Point):
        self.guard()
        x, y, wid, hei = self.bounds
        a, b = point
        if not (0 <= a < 1280 and 0 <= b < 720):
            raise Interrupted("点击目标越界")
        x, y = x + int((a + 0.5) * wid / 1280), y + int((b + 0.5) * hei / 720)
        if not self.win.at_point(x, y) or not set_cursor(x, y):
            raise Interrupted("目标位置被遮挡或无法移动鼠标")
        return x, y

    def click(self, point: Point, hold=65, end: Point | None = None, rest=0):
        x, y = self.move(point)
        self.wait(45)
        cursor = POINT()
        if (
            not get_cursor(c.byref(cursor))
            or abs(cursor.x - x) > 3
            or abs(cursor.y - y) > 3
            or not self.win.at_point(x, y)
        ):
            raise Interrupted("鼠标位置改变，取消点击")
        self.guard()
        emit(Input(0, Event(mouse=Mouse(flags=2))))
        self.mouse = True
        try:
            if end:
                self.wait(100)
                for i in range(1, 21):
                    self.move(tuple(round(a + (b - a) * i / 20) for a, b in zip(point, end)))
                    self.wait(hold / 20)
                if rest:
                    self.wait(rest)  # Let a scrollable list stop before releasing the mouse.
            else:
                self.wait(hold)
        finally:
            self.release()

    def release(self):
        failures = []
        if self.mouse:
            try:
                emit(Input(0, Event(mouse=Mouse(flags=4))))
                self.mouse = False
            except Interrupted as exc:
                failures.append(exc)
        for vk in tuple(self.held):
            try:
                emit(Input(1, Event(key=Key(0, map_key(vk, 0), 10, 0, 0))))
                self.held.discard(vk)
            except Interrupted as exc:
                failures.append(exc)
        if failures:
            raise Interrupted("Windows 无法发送松开事件，请手动松开按键或鼠标") from failures[0]
