"""Background CT integration. The USB bridge owns the actual layout and bindings."""
import ctypes
from ctypes import wintypes
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import psutil

ROOT = Path(__file__).resolve().parents[1] / "deck"
CONFIG = ROOT / "config.local.json"
STATUS = Path(tempfile.gettempdir()) / "hardware-bar-ct-status.json"


def foreground_profile(apps):
    """Only send the executable name if it has an app-specific page."""
    if not apps:
        return ""
    pid = wintypes.DWORD()
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(pid))
    if not pid.value or pid.value == os.getpid():
        return ""
    try:
        name = psutil.Process(pid.value).name().lower()
        return name if name in apps else ""
    except psutil.Error:
        return ""


class Profiles:
    def __init__(self, path=CONFIG):
        self.path = path
        self.revision = None
        self.apps = set()

    def current(self):
        path = self.path if self.path.exists() else ROOT / "defaults.json"
        try:
            stat = path.stat()
            revision = (path, stat.st_mtime_ns, stat.st_size, stat.st_ino)
            if revision != self.revision:
                pages = json.loads(path.read_text(encoding="utf8"))["pages"]
                self.apps = {p["app"].lower() for p in pages if p["app"]}
                self.revision = revision
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # Match the bridge, which keeps the last good layout during an edit.
            self.revision = None
        return foreground_profile(self.apps)


def connection():
    try:
        info = json.loads(STATUS.read_text(encoding="utf8"))
        if 0 <= time.time() * 1000 - info["time"] < 5000:
            state = info["state"]
            if state == "Connected":
                return True, f"Connected · {info['page']}"
            return state != "Stopped", state
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return False, "Offline"


def set_running(start, *, handoff=False):
    args = ["node.exe", str(ROOT / "main.js"), "--log" if start else "--stop"]
    if start and handoff:
        args.append("--handoff")
    subprocess.Popen(
        args, cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def start_at_login(*, handoff=False):
    """Bring up USB and read brightness without changing any display settings."""
    log = logging.getLogger("bar")
    try:
        # The bridge's named pipe is authoritative. Its status file may have
        # survived a previous session or a change to the system clock.
        set_running(True, handoff=handoff)
    except OSError:
        log.exception("Could not start CT bridge")
    try:
        # The existing client starts the daemon on demand if it isn't running.
        subprocess.Popen(
            [sys.executable, "-m", "brightness.client", "--cmd", "status"],
            cwd=ROOT.parent, creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except OSError:
        log.exception("Could not query brightness at sign-in")
