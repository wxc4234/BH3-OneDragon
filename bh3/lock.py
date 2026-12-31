# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""No input is allowed if another queue owns this Windows session."""

import ctypes
from contextlib import contextmanager
from ctypes import wintypes as w


@contextmanager
def single_instance():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [w.LPVOID, w.BOOL, w.LPCWSTR]
    create.restype = w.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [w.HANDLE]
    close.restype = w.BOOL
    ctypes.set_last_error(0)
    handle = create(None, False, r"Local\BH3OneDragon.Runner.1")
    exists = ctypes.get_last_error() == 183
    try:
        if not handle or exists:
            raise RuntimeError("另一个任务队列正在执行，无法重复启动")
        yield
    finally:
        if handle:
            close(handle)
