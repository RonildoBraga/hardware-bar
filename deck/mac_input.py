"""Dispatch fixed CT shortcuts, scrolling and audio on macOS over private stdin."""

import json
from pathlib import Path
import platform
import queue
import subprocess
import sys
import threading
import time

import objc
from AppKit import NSEvent
from Foundation import NSBundle
from Quartz import (
    CGEventCreateKeyboardEvent, CGEventCreateScrollWheelEvent, CGEventGetFlags, CGEventPost,
    CGEventSetFlags, CGEventSourceCreate, CGEventSourceFlagsState, kCGEventFlagMaskAlternate,
    kCGEventFlagMaskCommand, kCGEventFlagMaskControl, kCGEventFlagMaskShift,
    kCGEventSourceStateHIDSystemState, kCGEventSourceStatePrivate, kCGHIDEventTap,
    kCGScrollEventUnitLine,
)

from . import mac_windows as windows

# As on Windows, the local layout selects names. It never supplies key codes,
# executables or scripts. A leading @ marks an action that isn't a keystroke.
SHORTCUTS = json.loads(Path(__file__).with_name("mac.json").read_text(encoding="utf8"))
MODIFIERS = {"CMD": kCGEventFlagMaskCommand, "CTRL": kCGEventFlagMaskControl,
             "SHIFT": kCGEventFlagMaskShift, "ALT": kCGEventFlagMaskAlternate}
KEYS = {"ENTER": 36, "TAB": 48, "SPACE": 49, "ESC": 53, "PGUP": 116, "PGDN": 121,
        "LEFT": 123, "RIGHT": 124, "DOWN": 125, "UP": 126}
# US positions, used only if the active keyboard layout lacks the character.
US = {"A": 0, "S": 1, "F": 3, "Z": 6, "C": 8, "V": 9, "T": 17, "4": 21, "=": 24,
      "-": 27, "0": 29, "]": 30, "[": 33}
MEDIA = {"@play": 16, "@next": 17, "@previous": 18}
OPEN = {
    "@finder": [str(Path.home())],
    "@activity-monitor": ["-b", "com.apple.ActivityMonitor"],
    "@settings": ["-b", "com.apple.systempreferences"],
}
DOCK = {"@mission-control": "com.apple.expose.awake", "@show-desktop": "com.apple.showdesktop.awake"}
SNAP = {"@snap-left", "@snap-right", "@maximize", "@restore"}

_dock = {}
objc.loadBundleFunctions(
    NSBundle.bundleWithPath_(
        "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework"),
    _dock, [("CoreDockSendNotification", b"i@^v")])
_source = CGEventSourceCreate(kCGEventSourceStatePrivate)
_snapper = windows.Snapper()
_layout = {}


class Denied(Exception):
    """macOS has not granted the Accessibility permission."""


def permission():
    if not windows.trusted():
        windows.trusted(prompt=True)
        raise Denied


def key_code(name):
    if name in KEYS:
        return KEYS[name]
    if not _layout:
        for code in range(51):
            event = NSEvent.eventWithCGEvent_(CGEventCreateKeyboardEvent(_source, code, True))
            text = event.charactersIgnoringModifiers() if event else ""
            if text:
                _layout.setdefault(text.upper(), code)
    return _layout.get(name, US[name])


def chord(keys):
    """Return the key code and modifier flags for a combination."""
    *modifiers, name = keys.split("+")
    flags = 0
    for modifier in modifiers:
        flags |= MODIFIERS[modifier]
    return key_code(name), flags


def modifier_held():
    # Read the physical keyboard, not the events posted here.
    return bool(CGEventSourceFlagsState(kCGEventSourceStateHIDSystemState)
                & sum(MODIFIERS.values()))


def press(keys):
    code, flags = chord(keys)
    for down in (True, False):
        event = CGEventCreateKeyboardEvent(_source, code, down)
        CGEventSetFlags(event, CGEventGetFlags(event) | flags)
        CGEventPost(kCGHIDEventTap, event)


def media(key):
    for state in (0xA, 0xB):  # down, up
        event = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            14, (0, 0), state << 8, 0, 0, None, 8, key << 16 | state << 8, -1)
        CGEventPost(kCGHIDEventTap, event.CGEvent())


def clipboard():
    # Spotlight gained a clipboard history in macOS 26.
    if int(platform.mac_ver()[0].split(".")[0]) < 26:
        return False
    press("CMD+SPACE")
    time.sleep(.3)
    press("CMD+4")
    return True


def shortcut(action):
    keys = SHORTCUTS[action]
    if keys in OPEN:
        return subprocess.run(["/usr/bin/open", *OPEN[keys]], timeout=5).returncode == 0
    if keys in DOCK:
        return _dock["CoreDockSendNotification"](DOCK[keys], None) == 0
    permission()
    if modifier_held():
        return False
    if keys in SNAP:
        return _snapper.run(keys[1:])
    if keys in MEDIA:
        media(MEDIA[keys])
    elif keys == "@clipboard":
        return clipboard()
    else:
        press(keys)
    return True


def scroll(steps):
    if not steps:
        return False
    permission()
    if modifier_held():
        return False
    # Three lines a tick, like a Windows wheel notch.
    lines = max(-5, min(5, steps)) * 3
    CGEventPost(kCGHIDEventTap, CGEventCreateScrollWheelEvent(_source, kCGScrollEventUnitLine, 1, lines))
    return True


def dispatch(message):
    if not 0 <= time.time() * 1000 - message["at"] < 750:
        return False
    args = message["args"]
    if len(args) == 2 and args[0] == "shortcut" and args[1] in SHORTCUTS:
        return shortcut(args[1])
    if len(args) == 2 and args[0] == "scroll":
        return scroll(int(args[1]))
    if args[:2] == ["audio", "--vol"] and len(args) == 3:
        from audio import set_volume_delta
        return set_volume_delta(max(-10, min(10, int(args[2])))) is not None
    if args == ["audio", "--mute"]:
        from audio import toggle_mute
        return toggle_mute() is not None
    return False


def merge(message, pending):
    """Add up queued volume turns. Each change on macOS takes a script call,
    so a fast spin would otherwise fall behind and lose steps."""
    held = None
    while message["args"][:2] == ["audio", "--vol"]:
        try:
            following = pending.get_nowait()
        except queue.Empty:
            break
        if following is None or following["args"][:2] != ["audio", "--vol"]:
            held = (following,)
            break
        total = int(message["args"][2]) + int(following["args"][2])
        message = {"at": following["at"], "args": ["audio", "--vol", str(total)]}
    return message, held


def main():
    pending = queue.Queue()

    def read():
        for line in sys.stdin:
            try:
                message = json.loads(line)
                if isinstance(message["args"], list):
                    pending.put(message)
            except (ValueError, TypeError, KeyError):
                pass
        pending.put(None)

    threading.Thread(target=read, daemon=True).start()
    held = None
    while True:
        message = held[0] if held else pending.get()
        if message is None:
            return
        try:
            message, held = merge(message, pending)
            result = "ok" if dispatch(message) else "skipped"
        except Denied:
            result = "denied"
        except (OSError, ValueError, TypeError, KeyError, ImportError, subprocess.SubprocessError):
            result = "skipped"
        print(result, flush=True)


if __name__ == "__main__":
    main()
