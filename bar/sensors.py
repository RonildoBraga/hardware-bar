"""Selects the hardware-sensor backend for the current platform.

A backend exposes `populate(sample)`, which fills the OS-specific fields of a
Sample (CPU, GPU, temperatures, power, fans, disks). bar.main's Poller handles
memory, network, brightness, night light and audio.
"""

from _common import IS_WINDOWS
from .model import DISKS, DiskSpec


def local_disks() -> list[DiskSpec]:
    """Drives to list on the dashboard's Storage page."""
    if IS_WINDOWS:
        return DISKS
    from ._mac import internal_disks
    return internal_disks()


def make_backend():
    if IS_WINDOWS:
        from ._win import WindowsBackend
        return WindowsBackend()
    from ._mac import MacBackend
    return MacBackend()
