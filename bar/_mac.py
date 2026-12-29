"""macOS hardware-sensor backend for the bar.

What's freely available (no privileges):
    - psutil -> CPU %, (RAM/network/clock handled by the shared Poller)

    - IOHID and AppleSMC -> SoC, GPU and SSD temperatures, fan RPM
    - ioreg -> GPU activity, memory the GPU is using, SSD model

An optional privileged powermetrics daemon supplies power and clock readings
through a local JSON file. The bar ignores stale samples.
"""

from __future__ import annotations

import json
import logging
import plistlib
import subprocess
import time
from pathlib import Path

import psutil

from .model import DiskReading, DiskSpec, Sample

log = logging.getLogger("bar")

# Fixed, well-known path (NOT tempfile.gettempdir(), which is per-user): the
# powermetrics daemon runs as root and must write somewhere the user-level bar
# can read. Kept in sync with macos/powermetrics_daemon.py.
PM_FILE = Path("/tmp/hardware-bar-powermetrics.json")
PM_STALE_S = 5.0  # daemon samples ~1 Hz; older than this = treat as absent


def _ioreg(cls: str) -> list[dict]:
    """Properties of every registry entry of an IOKit class, or [] on failure."""
    try:
        out = subprocess.run(["/usr/sbin/ioreg", "-a", "-r", "-d", "1", "-c", cls],
                             capture_output=True, timeout=2.0).stdout
        return plistlib.loads(out) if out else []
    except (OSError, subprocess.TimeoutExpired, plistlib.InvalidFileException, ValueError) as e:
        log.debug("ioreg %s failed: %s", cls, e)
        return []


def internal_disks() -> list[DiskSpec]:
    """The built-in SSD, named by its model."""
    model = next((d["Model Number"] for d in _ioreg("IONVMeController")
                  if d.get("Model Number")), "Internal storage")
    return [DiskSpec("SSD", str(model).strip(), nvme=True)]


class MacBackend:
    def __init__(self) -> None:
        # Prime psutil's internal "since last call" CPU counter so the first
        # populate() returns a real delta rather than 0/None.
        try:
            psutil.cpu_percent(interval=None)
        except Exception:
            pass
        # In-process sensors (no sudo): SoC/SSD temps via IOHID, fan RPM via SMC.
        self._thermals = _make_thermal_reader()
        self._fans = _make_fan_reader()
        self._gpu_temp = _make_gpu_temp_reader()
        self._last_busy: tuple[float, float] | None = None

    def read_cpu_pct(self) -> float | None:
        try:
            return psutil.cpu_percent(interval=None)
        except Exception:
            return None

    def populate(self, s: Sample) -> None:
        s.cpu_pct = self.read_cpu_pct()
        s.disks = [DiskReading(label="SSD", activity_pct=self._disk_activity())]
        self._apply_thermals(s)
        self._apply_gpu(s)
        self._apply_fans(s)
        self._apply_powermetrics(s)

    def _apply_thermals(self, s: Sample) -> None:
        if self._thermals is None:
            return
        t = self._thermals.read()
        s.cpu_temp_c = t.get("cpu_temp_c")  # SoC die temp (CPU+GPU share the die)
        s.disks[0].temp_c = t.get("ssd_temp_c")

    def _disk_activity(self) -> float | None:
        """Time the SSD spent on requests since the last poll. Requests overlap, so cap it."""
        try:
            io = psutil.disk_io_counters(perdisk=True)["disk0"]
            now, busy = time.monotonic() * 1000, io.read_time + io.write_time
        except (AttributeError, KeyError, OSError, RuntimeError, TypeError):
            self._last_busy = None
            return None
        last, self._last_busy = self._last_busy, (now, busy)
        if last is None or now <= last[0]:
            return None
        return max(0.0, min(100.0, 100.0 * (busy - last[1]) / (now - last[0])))

    def _apply_gpu(self, s: Sample) -> None:
        """GPU load and memory without root. The GPU shares the Mac's RAM, so the
        total is all of it. powermetrics replaces the load when it is running."""
        if self._gpu_temp is not None:
            s.gpu_temp_c = self._gpu_temp.read()
        stats = next((d["PerformanceStatistics"] for d in _ioreg("IOAccelerator")
                      if d.get("PerformanceStatistics")), {})
        s.gpu_pct = stats.get("Device Utilization %")
        used = stats.get("In use system memory")
        if used is not None:
            s.gpu_vram_used_gb = used / 1024**3
            s.gpu_vram_total_gb = psutil.virtual_memory().total / 1024**3

    def _apply_fans(self, s: Sample) -> None:
        if self._fans is None:
            return
        rpms = self._fans.read_rpms()
        if rpms:
            # Render shows case_fans as the plain "FAN <rpm...>" group.
            s.case_fans = [(i, rpm) for i, rpm in enumerate(rpms)]
            pcts = {i: self._fans.percent(i, rpm) for i, rpm in s.case_fans}
            s.case_fan_pcts = {i: pct for i, pct in pcts.items() if pct is not None}

    def _apply_powermetrics(self, s: Sample) -> None:
        """Overlay GPU%/power (and CPU power/clock) from the privileged daemon's
        file. Temps/fans come from the in-process readers above; powermetrics
        only *adds* what it has, never nulls out an already-read value."""
        data = self._read_pm()
        if data is None:
            return
        for key in ("gpu_pct", "gpu_power_w", "gpu_temp_c", "cpu_power_w", "cpu_clock_ghz",
                    "gpu_clock_ghz"):
            val = data.get(key)
            if val is not None:
                setattr(s, key, val)

    def _read_pm(self) -> dict | None:
        try:
            st = PM_FILE.stat()
        except OSError:
            return None
        if time.time() - st.st_mtime > PM_STALE_S:
            return None
        try:
            return json.loads(PM_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None


# -------- in-process sensor readers (lazy, degrade to None) --------------

def _make_thermal_reader():
    try:
        from .iohid import ThermalReader
        r = ThermalReader()
        return r if r._ok else None
    except Exception as e:
        log.debug("thermal reader init failed: %s", e)
        return None


def _make_fan_reader():
    try:
        from .smc import FanReader
        r = FanReader()
        return r if r._ok else None
    except Exception as e:
        log.debug("fan reader init failed: %s", e)
        return None


def _make_gpu_temp_reader():
    try:
        from .smc import GpuTempReader
        r = GpuTempReader()
        return r if r._ok else None
    except Exception as e:
        log.debug("GPU temperature reader init failed: %s", e)
        return None
