from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Optional

from PySide6.QtGui import QGuiApplication, QScreen

if sys.platform == "win32":
    user32 = ctypes.windll.user32
    shcore = ctypes.windll.shcore
    dwmapi = ctypes.windll.dwmapi
else:
    user32 = None
    shcore = None
    dwmapi = None

WDA_EXCLUDEFROMCAPTURE = 0x00000011
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


def set_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def set_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ChessHelper.App.1")
        except Exception:
            pass


def set_overlay_styles(hwnd: int) -> None:
    """Click-through, no-activate, tool window, and hidden from screen capture."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        ex = user32.GetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE)
        ex |= WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        user32.SetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE, ex)
        user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass


def set_floating_panel_styles(hwnd: int) -> None:
    """Like the overlay, but clickable: no-activate tool window hidden from
    screen capture (so it never covers the board in a scan)."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        ex = user32.GetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE)
        ex |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        user32.SetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE, ex)
        user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass


def raise_no_activate(hwnd: int) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    try:
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            wintypes.HWND(HWND_TOPMOST),
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
    except Exception:
        pass


def physical_screen_rect(screen: QScreen) -> tuple[int, int, int, int]:
    """Return the monitor rect in physical pixels for a QScreen, if possible."""
    if sys.platform == "win32":
        wanted = screen.name()
        found: list[tuple[int, int, int, int]] = []

        MonitorEnumProc = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HMONITOR,
            wintypes.HDC,
            ctypes.POINTER(RECT),
            wintypes.LPARAM,
        )

        def callback(hmonitor, hdc, lprect, lparam):
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
                if info.szDevice == wanted:
                    r = info.rcMonitor
                    found.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
                    return False
            return True

        try:
            user32.EnumDisplayMonitors(0, 0, MonitorEnumProc(callback), 0)
        except Exception:
            pass
        if found:
            return found[0]

    geo = screen.geometry()
    dpr = screen.devicePixelRatio()
    return (
        int(round(geo.x() * dpr)),
        int(round(geo.y() * dpr)),
        int(round(geo.width() * dpr)),
        int(round(geo.height() * dpr)),
    )


def message_beep() -> None:
    if sys.platform == "win32":
        try:
            user32.MessageBeep(0x00000040)
        except Exception:
            pass
