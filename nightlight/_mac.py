"""macOS Night Shift backend — the Darwin analogue of Windows Night Light.

macOS exposes Night Shift only through the private CoreBrightness framework
(`CBBlueLightClient`), with no supported CLI. Rather than poke a private
framework, this backend shells out to the `nightlight` Homebrew tool
(https://github.com/smudge/nightlight), mirroring how the Windows side defers
to OS plumbing and how the bar already shells out to LHM/schtasks.

    brew install smudge/smudge/nightlight

If the tool isn't installed, every call returns the "unknown" sentinel
(`None` / `False`) and the bar silently hides the NL field — same graceful
degradation as a missing registry key on Windows.
"""

from __future__ import annotations

import logging

from _common import run_tool

log = logging.getLogger("nightlight")


def is_enabled() -> bool | None:
    """Current Night Shift state, or None if the `nightlight` tool is absent."""
    out = run_tool("nightlight", "status")
    if out is None:
        return None
    low = out.lower()
    # `nightlight status` prints e.g. "Night Shift: on" / "on" / "off".
    if "on" in low and "off" not in low:
        return True
    if "off" in low:
        return False
    return None


def set_state(enabled: bool) -> bool:
    """Turn Night Shift on/off. Returns True on success."""
    if run_tool("nightlight", "on" if enabled else "off") is None:
        log.error("nightlight tool unavailable or failed")
        return False
    log.info("Night Shift -> %s", "on" if enabled else "off")
    return True
