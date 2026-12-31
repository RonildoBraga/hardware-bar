"""Windows performance counters."""

import ctypes
from ctypes import wintypes

# Real load, including WSL, Docker and other virtual machines. '% Processor Time'
# misses part of their work, and '% Processor Utility' is scaled by the turbo clock.
HYPERVISOR_LOAD = r"\Hyper-V Hypervisor Logical Processor({})\% Total Run Time"


class Counters:
    """Reads a fixed list of PDH counters. Each value is None if unavailable."""

    # Without NOCAP100 PDH caps '% Processor Performance' at 100.
    _FORMAT = 0x00000200 | 0x00008000

    class _Value(ctypes.Structure):
        _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

    def __init__(self, paths) -> None:
        self._handles: list[wintypes.HANDLE | None] = [None] * len(paths)
        self._query = wintypes.HANDLE()
        try:
            self._pdh = ctypes.WinDLL("pdh.dll")
            if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) != 0:
                return
            for i, path in enumerate(paths):
                handle = wintypes.HANDLE()
                if self._pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(handle)) == 0:
                    self._handles[i] = handle
            # First collect establishes the baseline for the first read().
            self._pdh.PdhCollectQueryData(self._query)
        except OSError:
            pass

    def _value(self, handle) -> float | None:
        value = self._Value()
        if handle is None or self._pdh.PdhGetFormattedCounterValue(
                handle, self._FORMAT, None, ctypes.byref(value)) != 0:
            return None
        return value.doubleValue

    def read(self) -> list[float | None]:
        if not any(self._handles) or self._pdh.PdhCollectQueryData(self._query) != 0:
            return [None] * len(self._handles)
        return [self._value(handle) for handle in self._handles]
