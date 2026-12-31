"""Audio control — volume, mute, default output device cycling (Windows + macOS)."""

from .core import cycle_output, get_status, set_volume_delta, toggle_mute

__all__ = ["cycle_output", "get_status", "set_volume_delta", "toggle_mute"]
