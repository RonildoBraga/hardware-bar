"""Background CT integration. The USB bridge owns the actual layout and bindings."""
import ctypes
from ctypes import wintypes
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from _common import IS_MACOS, IS_WINDOWS

ROOT = Path(__file__).resolve().parents[1] / "deck"
CONFIG = ROOT / "config.local.json"
STATUS = Path(tempfile.gettempdir()) / "hardware-bar-ct-status.json"


def foreground_profile(apps):
    """Only send the executable name if it has an app-specific page."""
    if not apps:
        return ""
    if IS_MACOS:
        from AppKit import NSWorkspace
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        name = (app.localizedName() or "").lower() if app else ""
        return name if name in apps else ""
    pid = wintypes.DWORD()
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(pid))
    if not pid.value or pid.value == os.getpid():
        return ""
    import psutil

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


def background():
    """Popen options that hide the console and survive this process."""
    options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if IS_WINDOWS:
        return dict(options, creationflags=subprocess.CREATE_NO_WINDOW)
    return dict(options, start_new_session=True)


def node():
    """Find Node. An app started at login on macOS has none of the shell's PATH."""
    if IS_WINDOWS:
        return "node.exe"
    found = shutil.which("node")
    if found:
        return found
    home = Path.home()

    def version(path):
        return [int(n) if n.isdigit() else 0 for n in path.parts[-3].lstrip("v").split(".")]

    managed = sorted(home.glob(".nvm/versions/node/*/bin/node"), key=version, reverse=True)
    for path in (Path("/opt/homebrew/bin/node"), Path("/usr/local/bin/node"),
                 home / ".volta/bin/node", home / ".asdf/shims/node",
                 home / ".local/share/mise/shims/node",
                 home / ".local/share/fnm/aliases/default/bin/node",
                 home / "Library/Application Support/fnm/aliases/default/bin/node", *managed):
        if path.exists():
            return str(path)
    raise FileNotFoundError("Node.js was not found")


def set_running(start):
    args = [node(), str(ROOT / "main.js"), "--log" if start else "--stop"]
    if start and not IS_WINDOWS and not (ROOT / "node_modules").is_dir():
        raise FileNotFoundError("The bridge is not installed. Run: npm --prefix deck ci")
    subprocess.Popen(args, cwd=ROOT, **background())


def start_at_login():
    """Bring up USB and read brightness without changing any display settings."""
    log = logging.getLogger("bar")
    try:
        # The bridge's named pipe is authoritative. Its status file may have
        # survived a previous session or a change to the system clock.
        set_running(True)
    except OSError:
        log.exception("Could not start CT bridge")
    read_brightness()


def read_brightness():
    """Have the brightness client start its daemon, so the Display card has a reading."""
    try:
        subprocess.Popen(
            [sys.executable, "-m", "brightness.client", "--cmd", "status"],
            cwd=ROOT.parent, **background(),
        )
    except OSError:
        logging.getLogger("bar").exception("Could not start the brightness daemon")
