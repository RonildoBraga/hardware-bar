"""Small Win32 boundary for tiling. No hooks, elevation or global hotkeys."""

import ctypes as c
from ctypes import wintypes as w
import time

from .input_worker import Input, Mouse, Payload
from .tiling import Rect

user = c.WinDLL("user32", use_last_error=True)
dwm = c.WinDLL("dwmapi")


class Placement(c.Structure):
    _fields_ = [("length", w.UINT), ("flags", w.UINT), ("show", w.UINT),
                ("minimum", w.POINT), ("maximum", w.POINT), ("normal", w.RECT)]


class MonitorInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("bounds", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


EnumProc = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def api(name, result, *args):
    fn = getattr(user, name)
    fn.restype, fn.argtypes = result, args
    return fn


foreground = api("GetForegroundWindow", w.HWND)
monitor = api("MonitorFromWindow", w.HMONITOR, w.HWND, w.DWORD)
info = api("GetMonitorInfoW", w.BOOL, w.HMONITOR, c.POINTER(MonitorInfo))
enum = api("EnumWindows", w.BOOL, EnumProc, w.LPARAM)
thread = api("GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
owner = api("GetWindow", w.HWND, w.HWND, w.UINT)
style = api("GetWindowLongW", w.LONG, w.HWND, c.c_int)
class_name = api("GetClassNameW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
title_size = api("GetWindowTextLengthW", c.c_int, w.HWND)
visible = api("IsWindowVisible", w.BOOL, w.HWND)
hung = api("IsHungAppWindow", w.BOOL, w.HWND)
minimized = api("IsIconic", w.BOOL, w.HWND)
maximized = api("IsZoomed", w.BOOL, w.HWND)
get_rect = api("GetWindowRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
get_placement = api("GetWindowPlacement", w.BOOL, w.HWND, c.POINTER(Placement))
set_placement = api("SetWindowPlacement", w.BOOL, w.HWND, c.POINTER(Placement))
position = api("SetWindowPos", w.BOOL, w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)
activate = api("SetForegroundWindow", w.BOOL, w.HWND)
dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, w.LPVOID, w.DWORD]


def identity(hwnd):
    pid = w.DWORD()
    tid = thread(hwnd, c.byref(pid))
    return hwnd, pid.value, tid


def rect(r):
    return Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)


def frame(hwnd):
    """Return visible bounds and invisible sizing margins in physical pixels."""
    raw, glass = w.RECT(), w.RECT()
    if not get_rect(hwnd, c.byref(raw)):
        return None, None
    if dwm.DwmGetWindowAttribute(hwnd, 9, c.byref(glass), c.sizeof(glass)) != 0:
        return rect(raw), (0, 0, 0, 0)
    return rect(glass), (glass.left - raw.left, glass.top - raw.top,
                         raw.right - glass.right, raw.bottom - glass.bottom)


def eligible(hwnd):
    if not visible(hwnd) or minimized(hwnd) or owner(hwnd, 4) or hung(hwnd):
        return False
    # Only resizable top-level windows. Exclude tool windows, topmost overlays
    # (including Hardware Bar and its charts) and no-activate surfaces.
    normal, extended = style(hwnd, -16), style(hwnd, -20)
    if not normal & 0x40000 or normal & 0x40000000 or extended & 0x08000088:
        return False
    cloaked = w.DWORD()
    dwm.DwmGetWindowAttribute(hwnd, 14, c.byref(cloaked), c.sizeof(cloaked))
    if cloaked.value or not title_size(hwnd):
        return False
    name = c.create_unicode_buffer(128)
    class_name(hwnd, name, len(name))
    return name.value not in {"#32770", "Progman", "WorkerW", "Shell_TrayWnd",
                              "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}


class Desktop:
    def __init__(self):
        # Windows otherwise virtualizes window rectangles at mixed display scales.
        user.SetThreadDpiAwarenessContext(c.c_void_p(-4))
        self.monitor = monitor(foreground(), 2)  # nearest monitor to active window

    def belongs(self, key):
        hwnd = key[0]
        return identity(hwnd) == key and monitor(hwnd, 0) == self.monitor

    def scan(self):
        screen = MonitorInfo(c.sizeof(MonitorInfo))
        if not info(self.monitor, c.byref(screen)):
            raise OSError("The tiling monitor was disconnected")
        windows = []

        @EnumProc
        def visit(hwnd, _):
            if monitor(hwnd, 0) == self.monitor and eligible(hwnd):
                # Leave true fullscreen apps alone, including games.
                if maximized(hwnd) or frame(hwnd)[0] != rect(screen.bounds):
                    windows.append(identity(hwnd))
            return True

        if not enum(visit, 0):
            raise c.WinError(c.get_last_error())
        return rect(screen.work), windows, identity(foreground())

    def capture(self, key):
        saved = Placement(c.sizeof(Placement))
        if self.belongs(key) and get_placement(key[0], c.byref(saved)):
            return saved
        return None

    def place(self, key, target):
        hwnd = key[0]
        if not self.belongs(key) or not eligible(hwnd):
            return None
        if maximized(hwnd):
            # Restore without activation before resizing. Keep the snapshot intact.
            normal = self.capture(key)
            if not normal:
                return None
            normal.show = 4  # SW_SHOWNOACTIVATE
            if not set_placement(hwnd, c.byref(normal)):
                return None
        current, margins = frame(hwnd)
        if current is None or current == target:
            return current
        l, t, r, b = margins
        # SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER
        if not position(hwnd, None, target.x-l, target.y-t, target.w+l+r, target.h+t+b, 0x214):
            return None
        return frame(hwnd)[0]

    def restore(self, key, original):
        hwnd = key[0]
        if not self.belongs(key) or hung(hwnd):
            return False
        placement = Placement.from_buffer_copy(original)
        if minimized(hwnd):
            placement.show = 7  # SW_SHOWMINNOACTIVE
            if original.show == 3:
                placement.flags |= 2  # WPF_RESTORETOMAXIMIZED
        elif not visible(hwnd):
            placement.show = 0
        elif original.show != 3:
            placement.show = 4
        return bool(set_placement(hwnd, c.byref(placement)))

    def activate(self, key):
        if not self.belongs(key) or not eligible(key[0]):
            return False
        if foreground() == key[0]:
            return True
        # The CT speaks serial, so a dial/button gesture isn't itself a
        # Windows input event. Represent it by zero relative motion. No
        # clicks, cursor repositioning, or keys in the foreground app.
        event = Input(0, Payload(mouse=Mouse(0, 0, 0, 1, 0, 0)))
        user.SendInput(1, c.byref(event), c.sizeof(event))
        if not activate(key[0]):
            return False
        for _ in range(10):
            if foreground() == key[0]:
                return True
            time.sleep(.005)
        return False
