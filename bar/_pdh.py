"""Windows performance counters, the source of Task Manager's figures."""

import ctypes
from ctypes import wintypes

# Task Manager's CPU load. It is scaled by the turbo clock, so it can pass 100%.
CPU_LOAD = r"\Processor Information({})\% Processor Utility"


class Counters:
    """Reads a fixed list of PDH counters. Each value is None if unavailable.

    A path with a wildcard instance reads as {instance name: value}.
    """

    # Without NOCAP100 PDH caps '% Processor Performance' at 100.
    _FORMAT = 0x00000200 | 0x00008000

    class _Value(ctypes.Structure):
        _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

    class _Item(ctypes.Structure):
        pass

    _Item._fields_ = [("name", wintypes.LPWSTR), ("value", _Value)]

    def __init__(self, paths) -> None:
        self._handles: list[wintypes.HANDLE | None] = [None] * len(paths)
        self._arrays = ["(*)" in path for path in paths]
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
        if self._pdh.PdhGetFormattedCounterValue(
                handle, self._FORMAT, None, ctypes.byref(value)) != 0:
            return None
        return value.doubleValue

    def _array(self, handle) -> dict[str, float] | None:
        size, count = wintypes.DWORD(), wintypes.DWORD()
        read = self._pdh.PdhGetFormattedCounterArrayW
        read(handle, self._FORMAT, ctypes.byref(size), ctypes.byref(count), None)
        buffer = ctypes.create_string_buffer(size.value)
        if not size.value or read(handle, self._FORMAT, ctypes.byref(size),
                                  ctypes.byref(count), buffer) != 0:
            return None
        items = ctypes.cast(buffer, ctypes.POINTER(self._Item))
        # Status 0 and 1 are valid. A process that just started has no rate yet.
        return {items[i].name: items[i].value.doubleValue
                for i in range(count.value) if items[i].value.CStatus in (0, 1)}

    def read(self) -> list:
        if not any(self._handles) or self._pdh.PdhCollectQueryData(self._query) != 0:
            return [None] * len(self._handles)
        return [None if handle is None else self._array(handle) if array else self._value(handle)
                for handle, array in zip(self._handles, self._arrays)]
