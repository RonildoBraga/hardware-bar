"""Dispatch fixed CT shortcuts and audio adjustments over the bridge's private stdin."""
import ctypes as ct
from ctypes import wintypes as win
import json
from pathlib import Path
import sys
import time

# Only actions shipped with the bridge can generate shortcuts. The local layout
# selects names, never virtual key codes, executables or scripts.
ACTIONS = json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf8"))["actions"]
SHORTCUTS = {name: row["keys"].split("+") for name, row in ACTIONS.items() if "keys" in row}
VK = {
    "CTRL": 0x11, "SHIFT": 0x10, "WIN": 0x5B, "TAB": 9, "ENTER": 13, "ESC": 27,
    "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28, "HOME": 0x24,
    "END": 0x23, "PGUP": 0x21, "PGDN": 0x22, "PLUS": 0xBB, "MINUS": 0xBD,
    "PLAY": 0xB3, "PREV": 0xB1, "NEXT": 0xB0, "BACKWARD": 0xA6, "FORWARD": 0xA7,
    **{key: ord(key) for key in "ACDEFISTVYZ0"},
}
EXTENDED = {"WIN", "UP", "DOWN", "LEFT", "RIGHT", "HOME", "END", "PGUP", "PGDN",
            "PREV", "NEXT", "PLAY", "BACKWARD", "FORWARD"}


class Keyboard(ct.Structure):
    _fields_ = [("vk", win.WORD), ("scan", win.WORD), ("flags", win.DWORD),
                ("time", win.DWORD), ("extra", ct.c_size_t)]


class Mouse(ct.Structure):
    _fields_ = [("x", win.LONG), ("y", win.LONG), ("data", win.DWORD),
                ("flags", win.DWORD), ("time", win.DWORD), ("extra", ct.c_size_t)]


class Payload(ct.Union):
    _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]


class Input(ct.Structure):
    _fields_ = [("type", win.DWORD), ("data", Payload)]


user = ct.WinDLL("user32", use_last_error=True)
user.SendInput.argtypes = [win.UINT, ct.POINTER(Input), ct.c_int]
user.SendInput.restype = win.UINT


def events(action):
    keys = SHORTCUTS[action]
    return [Input(1, Payload(keyboard=Keyboard(VK[key], 0, flags | int(key in EXTENDED))))
            for order, flags in ((keys, 0), (reversed(keys), 2)) for key in order]


def modifier_held():
    return any(user.GetAsyncKeyState(k) & 0x8000 for k in (0x10, 0x11, 0x12, 0x5B, 0x5C))


def scroll(steps):
    # Avoid accidental Ctrl+wheel zoom. Windows takes signed multiples of WHEEL_DELTA.
    if not steps or modifier_held():
        return False
    delta = max(-5, min(5, steps)) * 120
    event = Input(0, Payload(mouse=Mouse(0, 0, delta, 0x0800)))  # MOUSEEVENTF_WHEEL
    return user.SendInput(1, ct.byref(event), ct.sizeof(Input)) == 1


def shortcut(action):
    if modifier_held():
        return False
    batch = events(action)
    count = len(batch)
    sent = user.SendInput(count, (Input * count)(*batch), ct.sizeof(Input))
    if 0 < sent < count:
        # Release only those keys whose matching up event did not make it.
        remaining = min(sent, count - sent)
        user.SendInput(remaining, (Input * remaining)(*batch[-remaining:]), ct.sizeof(Input))
    return sent == count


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


def main():
    for line in sys.stdin:
        try:
            ok = dispatch(json.loads(line))
        except (OSError, ValueError, TypeError, KeyError, ImportError):
            ok = False
        print("ok" if ok else "skipped", flush=True)


if __name__ == "__main__":
    main()
