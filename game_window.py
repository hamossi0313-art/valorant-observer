"""윈도우 창·프로세스 도우미 (ctypes만 사용).

- 발로란트 창 찾기 / 앞으로 가져오기
- 맨 앞 창이 어느 프로그램인지 (창 제목이 아니라 실행 파일 이름으로 판단)
- 주 모니터 크기, 창이 화면을 꽉 채우는지
- 우리 패널을 화면 캡처에서 빼기 (인식·방송 화면에 안 찍히게)
"""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GAME_EXE = "valorant-win64-shipping.exe"

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SW_RESTORE = 9
GWL_STYLE = -16
WS_CAPTION = 0x00C00000
MONITOR_DEFAULTTONEAREST = 2
WDA_EXCLUDEFROMCAPTURE = 0x11

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = (WNDENUMPROC, wintypes.LPARAM)
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowLongW.restype = ctypes.c_long
user32.MonitorFromWindow.restype = wintypes.HANDLE
kernel32.OpenProcess.restype = wintypes.HANDLE


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def make_dpi_aware() -> None:
    """화면 크기를 실제 픽셀로 받기 위해 프로그램 시작 시 한 번 호출."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


# ---------------- 프로세스 ----------------
def process_name(pid: int) -> str:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def window_pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def foreground_is_game() -> bool:
    hwnd = user32.GetForegroundWindow()
    return bool(hwnd) and process_name(window_pid(hwnd)) == GAME_EXE


def foreground_is_ours() -> bool:
    hwnd = user32.GetForegroundWindow()
    return bool(hwnd) and window_pid(hwnd) == os.getpid()


# ---------------- 발로란트 창 ----------------
def find_game_window():
    """보이는 발로란트 창 핸들 (없으면 None)."""
    found = []

    @WNDENUMPROC
    def _cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and process_name(window_pid(hwnd)) == GAME_EXE:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(_cb, 0)
    return found[0] if found else None


def focus_window(hwnd) -> bool:
    """창을 맨 앞으로. 윈도우의 포커스 제한을 피하려고 입력 스레드를 잠시 붙인다."""
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    fg = user32.GetForegroundWindow()
    cur_tid = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = bool(fg_tid) and fg_tid != cur_tid and user32.AttachThreadInput(cur_tid, fg_tid, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, fg_tid, False)
    time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd


def focus_game() -> bool:
    return focus_window(find_game_window())


# ---------------- 화면 ----------------
@dataclass
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def w(self) -> int:
        return self.right - self.left

    @property
    def h(self) -> int:
        return self.bottom - self.top


def _rect(r: wintypes.RECT) -> Rect:
    return Rect(r.left, r.top, r.right, r.bottom)


def primary_monitor() -> Rect:
    return Rect(0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))


def primary_work_area() -> Rect:
    r = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA
    return _rect(r)


@dataclass
class GameWindowInfo:
    rect: Rect
    monitor: Rect
    on_primary: bool
    fills_monitor: bool
    has_caption: bool


def game_window_info(hwnd) -> GameWindowInfo | None:
    if not hwnd:
        return None
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    rect, mrect = _rect(r), _rect(mi.rcMonitor)
    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
    fills = rect.left <= mrect.left and rect.top <= mrect.top and rect.right >= mrect.right and rect.bottom >= mrect.bottom
    return GameWindowInfo(rect, mrect, bool(mi.dwFlags & 1), fills, bool(style & WS_CAPTION))


def exclude_from_capture(hwnd) -> bool:
    """이 창을 화면 캡처(우리 인식, OBS 디스플레이 캡처)에서 안 보이게. Windows 10 2004 이상."""
    try:
        return bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
    except (AttributeError, OSError):
        return False


def find_own_window(title: str):
    """이 프로그램(같은 프로세스)이 띄운, 제목이 title인 창. 같은 제목의 다른 프로그램 창은 건너뛴다."""
    me, found = os.getpid(), []

    @WNDENUMPROC
    def _cb(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == me:
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value == title:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(_cb, 0)
    return found[0] if found else None
