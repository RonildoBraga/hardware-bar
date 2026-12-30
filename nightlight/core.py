"""nightlight — toggle the OS blue-light reduction feature.

Windows: Night Light (registry-blob backend, `_win.py`).
macOS:   Night Shift (`nightlight` CLI backend, `_mac.py`).

The bar uses `is_enabled`. The pure blob helpers live in `_blob.py`.

Usage:
    python -m nightlight --toggle
    python -m nightlight --on
    python -m nightlight --off
    python -m nightlight --status
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

if __name__ == "__main__" and __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    # Older desktop shortcuts run this file from outside the project.
    from nightlight.core import main
    sys.exit(main())

from _common import IS_WINDOWS, setup_logging

if IS_WINDOWS:
    from . import _win as _backend
else:
    from . import _mac as _backend

log = logging.getLogger("nightlight")

is_enabled = _backend.is_enabled  # True, False or None if unreadable
set_state = _backend.set_state    # True on success


def toggle() -> bool | None:
    """Flip state. Returns the NEW state, or None on failure."""
    cur = is_enabled()
    if cur is None:
        log.error("could not read current state%s",
                  "" if IS_WINDOWS else " (is `nightlight` installed?)")
        return None
    return (not cur) if set_state(not cur) else None


# -------- CLI -----------------------------------------------------------

def main() -> int:
    _, log_path = setup_logging("nightlight", "hardware-bar-nightlight.log")
    args = sys.argv[1:]
    log.info("launch argv=%s log=%s", args, log_path)

    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0

    cmd = args[0]
    if cmd == "--status":
        st = is_enabled()
        print("on" if st else ("off" if st is False else "unknown"))
        return 0 if st is not None else 1
    if cmd == "--toggle":
        new = toggle()
        if new is None:
            return 1
        print("on" if new else "off")
        return 0
    if cmd == "--on":
        return 0 if set_state(True) else 1
    if cmd == "--off":
        return 0 if set_state(False) else 1

    print("Usage: nightlight --toggle | --on | --off | --status")
    return 2


if __name__ == "__main__":
    sys.exit(main())
