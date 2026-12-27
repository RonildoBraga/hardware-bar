"""Read NVMe sensors directly from Windows, including drives absent from LHM."""

import ctypes
import struct
import time
from ctypes import wintypes as w


_kernel = ctypes.WinDLL("kernel32")
_kernel.QueryDosDeviceW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD]
_kernel.QueryDosDeviceW.restype = w.DWORD
_kernel.CreateFileW.argtypes = [
    w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE,
]
_kernel.CreateFileW.restype = w.HANDLE
_kernel.DeviceIoControl.argtypes = [
    w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.DWORD,
    ctypes.POINTER(w.DWORD), w.LPVOID,
]
_kernel.CloseHandle.argtypes = [w.HANDLE]
_kernel.GetLogicalDrives.restype = w.DWORD
_kernel.GetDriveTypeW.argtypes = [w.LPCWSTR]

_QUERY_PROPERTY = 0x002D1400  # IOCTL_STORAGE_QUERY_PROPERTY
_PERFORMANCE = 0x00070020     # IOCTL_DISK_PERFORMANCE
_DEVICE_NUMBER = 0x002D1080   # IOCTL_STORAGE_GET_DEVICE_NUMBER
# STORAGE_PROPERTY_QUERY, PropertyStandardQuery (winioctl.h)
_DEVICE = struct.pack("<III", 0, 0, 0)
_TEMPERATURE = struct.pack("<III", 52, 0, 0)


def _drives() -> list[str]:
    names = ctypes.create_unicode_buffer(65536)
    n = _kernel.QueryDosDeviceW(None, names, len(names))
    return [name for name in names[:n].split("\0") if name.startswith("PhysicalDrive")]


def _query(handle, code: int, request: bytes = b"") -> bytes:
    output = ctypes.create_string_buffer(4096)
    size = w.DWORD()
    if not _kernel.DeviceIoControl(handle, code, request, len(request), output,
                                   len(output), ctypes.byref(size), None):
        return b""
    return output[:size.value]


def _product_id(data: bytes) -> str:
    # STORAGE_DEVICE_DESCRIPTOR.ProductIdOffset
    if len(data) < 36:
        return ""
    offset = struct.unpack_from("<I", data, 16)[0]
    if not 36 <= offset < len(data):
        return ""
    return data[offset:].split(b"\0", 1)[0].decode("ascii", "replace").strip().upper()


def drive_letters() -> dict[int, str]:
    """Map physical disk numbers to the first mounted fixed volume on each."""
    mounted = _kernel.GetLogicalDrives()
    letters = {}
    for bit in range(26):
        if not mounted & (1 << bit):
            continue
        drive = chr(65 + bit) + ":"
        if _kernel.GetDriveTypeW(drive + "\\") != 3:  # DRIVE_FIXED
            continue
        handle = _kernel.CreateFileW("\\\\.\\" + drive, 0, 3, None, 3, 0, None)
        if handle == w.HANDLE(-1).value:
            continue
        try:
            data = _query(handle, _DEVICE_NUMBER)
            if len(data) >= 12:
                kind, number, _ = struct.unpack_from("<III", data)
                if kind == 7 and number != 0xffffffff:  # FILE_DEVICE_DISK
                    letters.setdefault(number, drive)
        finally:
            _kernel.CloseHandle(handle)
    return letters


def _temperature(data: bytes) -> int | None:
    # STORAGE_TEMPERATURE_DATA_DESCRIPTOR followed by 16-byte sensor records.
    if len(data) < 24:
        return None
    count = struct.unpack_from("<H", data, 12)[0]
    complete = min(count, (len(data) - 24) // 16)
    for index, celsius in struct.iter_unpack("<Hh12x", data[24:24 + complete * 16]):
        if index == 0 and -40 <= celsius <= 150:  # composite, excludes -32768 (unknown)
            return celsius
    return None


class NvmeSensors:
    def __init__(self, models: dict[str, str]):
        self._models = models
        self._paths = []
        self._rescan_at = 0.0
        self._temperatures = {}
        self._counters = {}
        self.numbers: dict[str, int] = {}

    def sample(self) -> dict[str, tuple[int | None, float | None]]:
        now = time.monotonic()
        rescan = now >= self._rescan_at
        paths = self._paths
        if rescan:
            paths = _drives() or self._paths
            self._rescan_at = now + 60
        result = {}
        self.numbers.clear()
        matched = []
        for path in paths:
            # Zero desired access, shared read/write, OPEN_EXISTING. Verify the
            # model on the same handle so disk renumbering cannot swap labels.
            handle = _kernel.CreateFileW("\\\\.\\" + path, 0, 3, None, 3, 0, None)
            if handle == w.HANDLE(-1).value:
                continue
            try:
                label = self._models.get(_product_id(_query(handle, _QUERY_PROPERTY, _DEVICE)))
                if not label:
                    continue
                matched.append(path)
                suffix = path.removeprefix("PhysicalDrive")
                if suffix.isdecimal():
                    self.numbers[label] = int(suffix)
                expires, temp = self._temperatures.get(label, (0, None))
                if now >= expires:
                    temp = _temperature(_query(handle, _QUERY_PROPERTY, _TEMPERATURE))
                    self._temperatures[label] = (now + 5, temp)
                result[label] = temp, self._activity(label, _query(handle, _PERFORMANCE))
            finally:
                _kernel.CloseHandle(handle)
            if len(result) == len(self._models):
                break
        if rescan:
            self._paths = matched
        return result

    def _activity(self, label: str, data: bytes) -> float | None:
        # DISK_PERFORMANCE.IdleTime and QueryTime use the same 100 ns units.
        previous = self._counters.pop(label, None)
        if len(data) < 64:
            return None
        idle, timestamp = struct.unpack_from("<32xq16xq", data)
        self._counters[label] = idle, timestamp
        if previous is None or timestamp <= previous[1] or idle < previous[0]:
            return None
        return max(0.0, 100 * (1 - (idle - previous[0]) / (timestamp - previous[1])))
