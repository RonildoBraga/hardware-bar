"""macOS audio backend — master volume, mute, default output cycling.

Volume and mute go through `osascript` (AppleScript `get/set volume`), which is
always present, so the bar's VOL field works out of the box. Output-device
switching uses `SwitchAudioSource` (brew install switchaudio-osx); if it's not
installed, device listing/cycling degrade to empty and the bar hides the OUT
field — same graceful path as Windows when COM enumeration fails.

Unlike Windows endpoints, macOS output devices have no stable GUID exposed to
the shell, so we key on the friendly name (id == name). Cycling by name is
fine for the Loupedeck use case.
"""

from __future__ import annotations

import logging
import re

from _common import run_tool
from ._filter import OutputDevice

log = logging.getLogger("audio")

_VOL_RE  = re.compile(r"output volume:(\d+)")
_MUTE_RE = re.compile(r"output muted:(true|false)")


def _osascript(script: str) -> str | None:
    return run_tool("osascript", "-e", script)


# -------- volume / mute ------------------------------------------------

def _settings() -> tuple[int | None, bool | None]:
    """Return (volume_pct, muted) from a single `get volume settings` call."""
    out = _osascript("get volume settings")
    if out is None:
        return None, None
    vol = mute = None
    m = _VOL_RE.search(out)
    if m:
        vol = int(m.group(1))
    m = _MUTE_RE.search(out)
    if m:
        mute = m.group(1) == "true"
    return vol, mute


def get_mute() -> bool | None:
    return _settings()[1]


def set_volume_delta(delta_pct: int) -> int | None:
    cur = _settings()[0]
    if cur is None:
        return None
    new = max(0, min(100, cur + delta_pct))
    if _osascript(f"set volume output volume {new}") is None:
        log.error("set volume failed")
        return None
    return new


def set_mute(muted: bool) -> bool | None:
    flag = "true" if muted else "false"
    if _osascript(f"set volume output muted {flag}") is None:
        log.error("set mute failed")
        return None
    return muted


# -------- device enumeration + switching -------------------------------

def get_default_device() -> OutputDevice | None:
    name = run_tool("SwitchAudioSource", "-c", "-t", "output")
    return OutputDevice(id=name, name=name) if name else None


def list_outputs() -> list[OutputDevice]:
    out = run_tool("SwitchAudioSource", "-a", "-t", "output") or ""
    names = filter(None, map(str.strip, out.splitlines()))
    return [OutputDevice(id=name, name=name) for name in names]


def set_default(device: OutputDevice) -> bool:
    if run_tool("SwitchAudioSource", "-s", device.name, "-t", "output") is None:
        log.error("SwitchAudioSource set failed for %s", device.name)
        return False
    return True


# -------- snapshot for bar ---------------------------------------------

def get_status() -> dict:
    vol, mute = _settings()
    dev = get_default_device()
    return {"volume": vol, "mute": mute, "device": dev.name if dev else None}
