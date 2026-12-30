"""audio — master volume, mute, default output device cycling.

Windows: pycaw (IAudioEndpointVolume) + IPolicyConfig COM (`_win.py`).
macOS:   osascript volume/mute + SwitchAudioSource switching (`_mac.py`).

The public API is re-exported by audio/__init__.py and polled by the bar. Device cycling honours an optional
filter file at the project root (`audio_filter.local.json`) — see `_filter.py`.

Usage:
    audio --status
    audio --list
    audio --vol +5   | audio --vol -5
    audio --mute
    audio --cycle
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

if __name__ == "__main__" and __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    # Older desktop shortcuts run this file from outside the project.
    from audio.core import main
    sys.exit(main())

from _common import IS_WINDOWS, setup_logging
from ._filter import OutputDevice, load_exclude_patterns

if IS_WINDOWS:
    from . import _win as _backend
else:
    from . import _mac as _backend

log = logging.getLogger("audio")

get_status = _backend.get_status
set_volume_delta = _backend.set_volume_delta


def toggle_mute() -> bool | None:
    cur = _backend.get_mute()
    return None if cur is None else _backend.set_mute(not cur)


def list_outputs(apply_filter: bool = False) -> list[OutputDevice]:
    patterns = load_exclude_patterns() if apply_filter else []
    return [d for d in _backend.list_outputs() if not any(p.search(d.name) for p in patterns)]


def cycle_output() -> OutputDevice | None:
    """Advance to the next non-filtered active output device (wraps)."""
    outputs = list_outputs(apply_filter=True)
    if not outputs:
        log.error("no outputs available%s", "" if IS_WINDOWS else " (is switchaudio-osx installed?)")
        return None
    cur = _backend.get_default_device()
    ids = [d.id for d in outputs]
    target = outputs[(ids.index(cur.id) + 1) % len(outputs) if cur and cur.id in ids else 0]
    if not _backend.set_default(target):
        return None
    log.info("switched default output: %s -> %s", cur.name if cur else "?", target.name)
    return target


# -------- CLI ----------------------------------------------------------

def main() -> int:
    _, log_path = setup_logging("audio", "hardware-bar-audio.log")
    args = sys.argv[1:]
    log.info("launch argv=%s log=%s", args, log_path)

    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0

    cmd = args[0]
    if cmd == "--status":
        s = get_status()
        mute_mark = " MUTE" if s["mute"] else ""
        print(f"vol={s['volume']}%{mute_mark} device={s['device']}")
        return 0

    if cmd == "--list":
        included = {d.id for d in list_outputs(apply_filter=True)}
        cur = _backend.get_default_device()
        for d in list_outputs():
            here    = "*" if cur and cur.id == d.id else " "
            skipped = "  (filtered)" if d.id not in included else ""
            print(f" {here} {d.name}{skipped}")
        return 0

    if cmd == "--vol":
        if len(args) != 2:
            print("usage: --vol <delta>  (e.g. +5 or -5)")
            return 2
        try:
            delta = int(args[1])
        except ValueError:
            print("delta must be an integer")
            return 2
        result = set_volume_delta(delta)
        print(f"{result}%" if result is not None else "err")
        return 0 if result is not None else 1

    if cmd == "--mute":
        result = toggle_mute()
        if result is None:
            print("err")
            return 1
        print("muted" if result else "unmuted")
        return 0

    if cmd == "--cycle":
        dev = cycle_output()
        if dev is None:
            print("err")
            return 1
        print(dev.name)
        return 0

    print(f"unknown command: {cmd}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
