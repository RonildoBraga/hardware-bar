"""Windows hardware-sensor backend for the bar.

Data sources:
    - PDH        -> CPU %, live clock, GPU %, VRAM used (as in Task Manager)
    - pynvml     -> GPU temp, VRAM size, GPU power/clock (NVIDIA)
    - LHM HTTP   -> CPU package temp/power, NVMe/SATA temps + activity, fan tachos
                    (requires LibreHardwareMonitor with its Remote Web Server on
                    port 8085; auto-launched once via an on-demand scheduled task)

Exposes WindowsBackend.populate(sample), which fills every platform-specific
field; the cross-platform fields (clock/ram/net + brightness/nightlight/audio)
stay in bar.main's Poller.
"""

from __future__ import annotations

import logging
import subprocess
import time
from collections import Counter

import psutil
import pynvml
import requests

from ._pdh import CPU_LOAD, Counters
from .nvme import NvmeSensors, drive_letters
from .model import (
    AIO_FAN_NUMBER,
    CASE_FAN_NUMBERS,
    DISKS,
    DiskReading,
    Sample,
    _LhmReadings,
    _attach_disk_readings,
    _parse_lhm,
)

log = logging.getLogger("bar")

LHM_URL = "http://127.0.0.1:8085/data.json"
LHM_TIMEOUT_S = 0.5
LHM_CACHE_TTL_S = 30.0
LHM_FAILURE_LOG_INTERVAL_S = 30.0
LHM_TASK_NAME = "LibreHardwareMonitor"


class SystemCounters:
    """Reads the CPU and GPU figures the way Task Manager shows them.

    The clock is the base frequency times '% Processor Performance', averaged
    over all cores. psutil.cpu_freq() only reports the base on Windows.
    GPU load is the busiest engine, with each engine's processes added up.
    Windows hides WSL and Docker work from those counters, though Task Manager
    shows it, so a clearly higher NVML load is kept.
    """

    HIDDEN_GPU_LOAD = 10  # points; NVML reads a few points higher even when idle

    def __init__(self) -> None:
        self._counters = Counters([
            CPU_LOAD.format("_Total"),
            r"\Processor Information(_Total)\Processor Frequency",
            r"\Processor Information(_Total)\% Processor Performance",
            r"\GPU Engine(*)\Utilization Percentage",
            r"\GPU Adapter Memory(*)\Dedicated Usage",
        ])

    def apply(self, s: Sample) -> None:
        """Fill the fields Windows can supply and leave the others alone."""
        load, base_mhz, performance, processes, memory = self._counters.read()
        if load is not None:
            s.cpu_pct = min(100.0, load)
        if base_mhz and performance:
            s.cpu_clock_ghz = base_mhz * performance / 100_000
        if processes:
            engines = Counter()
            for name, value in processes.items():
                engines[name.partition("_luid_")[2]] += value  # pid_1_luid_..._eng_0_engtype_3D
            busiest = min(100.0, max(engines.values()))
            if s.gpu_pct is None or s.gpu_pct < busiest + self.HIDDEN_GPU_LOAD:
                s.gpu_pct = busiest
        if memory:
            s.gpu_vram_used_gb = max(memory.values()) / 1024**3


class WindowsBackend:
    def __init__(self) -> None:
        self._nvml_ok = False
        try:
            pynvml.nvmlInit()
            self._gpu_handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            self._nvml_ok = True
        except pynvml.NVMLError:
            self._gpu_handle = None

        self._system = SystemCounters()
        self._nvme = NvmeSensors({d.lhm_model: d.label for d in DISKS if d.nvme})
        self._letters: dict[int, str] = {}
        self._letters_due = 0.0

        # LHM auto-spawn: set once per backend lifetime on first unreachable
        # LHM, so we don't spam schtasks every second.
        self._lhm_spawn_tried = False
        self._last_lhm: _LhmReadings | None = None
        self._last_lhm_at: float | None = None
        self._last_lhm_failure_log = 0.0

    def populate(self, s: Sample) -> None:
        # initialise disk readings (temp + activity are filled from LHM below)
        s.disks = [DiskReading(label=spec.label) for spec in DISKS]

        # gpu via nvml
        if self._nvml_ok:
            try:
                util = pynvml.nvmlDeviceGetUtilizationRates(self._gpu_handle)
                s.gpu_pct = float(util.gpu)
                s.gpu_temp_c = float(
                    pynvml.nvmlDeviceGetTemperature(self._gpu_handle, pynvml.NVML_TEMPERATURE_GPU)
                )
                meminfo = pynvml.nvmlDeviceGetMemoryInfo(self._gpu_handle)
                s.gpu_vram_used_gb = meminfo.used / 1024**3
                s.gpu_vram_total_gb = meminfo.total / 1024**3
                try:
                    s.gpu_power_w = pynvml.nvmlDeviceGetPowerUsage(self._gpu_handle) / 1000.0
                except pynvml.NVMLError:
                    pass
                try:
                    s.gpu_clock_ghz = pynvml.nvmlDeviceGetClockInfo(
                        self._gpu_handle, pynvml.NVML_CLOCK_GRAPHICS
                    ) / 1000.0
                except pynvml.NVMLError:
                    pass
            except pynvml.NVMLError:
                pass

        # Task Manager's figures replace NVML's load and memory where Windows has them.
        self._system.apply(s)
        if s.cpu_pct is None:
            try:
                s.cpu_pct = psutil.cpu_percent(interval=None)
            except Exception:
                pass

        # lhm (cpu package temp+power, gpu/case fans, per-disk temp+activity).
        try:
            r = requests.get(LHM_URL, timeout=LHM_TIMEOUT_S)
            r.raise_for_status()
            parsed = _parse_lhm(r.json())
            self._last_lhm = parsed
            self._last_lhm_at = time.monotonic()
            self._apply_lhm_readings(s, parsed)
        except (requests.RequestException, ValueError) as e:
            if self._apply_cached_lhm_readings(s):
                s.lhm_cached = True
                self._log_lhm_failure("using cached LHM readings", e)
            else:
                self._log_lhm_failure("no cached LHM readings available", e)
            self._maybe_start_lhm()

        # Some storage controllers expose the NVMe drives only through Windows.
        # Keep LHM's value for any field the driver cannot supply.
        native = self._nvme.sample()
        now = time.monotonic()
        if now >= self._letters_due:
            self._letters = drive_letters()
            self._letters_due = now + 60
        for spec, disk in zip(DISKS, s.disks):
            number = self._nvme.numbers.get(disk.label)
            if number is None and self._last_lhm is not None:
                number = self._last_lhm.disk_numbers.get((spec.lhm_model, spec.lhm_index))
            disk.drive_letter = self._letters.get(number) if number is not None else None
            temp, activity = native.get(disk.label, (None, None))
            if temp is not None:
                disk.temp_c = temp
            if activity is not None:
                disk.activity_pct = activity

    def _apply_lhm_readings(self, sample: Sample, parsed: _LhmReadings) -> None:
        sample.cpu_temp_c = parsed.cpu_temp_c
        sample.cpu_power_w = parsed.cpu_power_w
        sample.gpu_fan_rpm = parsed.gpu_fan_rpm
        sample.gpu_fan_rpms = parsed.gpu_fan_rpms
        sample.gpu_fan_pcts = parsed.gpu_fan_pcts
        sample.case_fans = [(n, parsed.motherboard_fans.get(n)) for n in CASE_FAN_NUMBERS]
        sample.case_fan_pcts = {n: parsed.motherboard_fan_pcts[n] for n in CASE_FAN_NUMBERS
                                if n in parsed.motherboard_fan_pcts}
        if AIO_FAN_NUMBER is not None:
            sample.aio_rpm = parsed.motherboard_fans.get(AIO_FAN_NUMBER)
            sample.aio_pct = parsed.motherboard_fan_pcts.get(AIO_FAN_NUMBER)
        if sample.disks:
            _attach_disk_readings(sample.disks, parsed)

    def _apply_cached_lhm_readings(self, sample: Sample) -> bool:
        if self._last_lhm is None or self._last_lhm_at is None:
            return False
        if time.monotonic() - self._last_lhm_at > LHM_CACHE_TTL_S:
            return False
        self._apply_lhm_readings(sample, self._last_lhm)
        return True

    def _log_lhm_failure(self, detail: str, exc: Exception) -> None:
        now = time.monotonic()
        if now - self._last_lhm_failure_log < LHM_FAILURE_LOG_INTERVAL_S:
            return
        self._last_lhm_failure_log = now
        log.info("LHM poll failed (%s): %s: %s", detail, type(exc).__name__, exc)

    def _maybe_start_lhm(self) -> None:
        """Fire the on-demand LHM scheduled task once per backend lifetime.

        The task is registered (via scripts/install/register-lhm-task.bat)
        with /RL HIGHEST so `schtasks /Run` launches LHM elevated without a
        UAC prompt. If the task isn't registered we log once and stop
        retrying — bar/charts still function, those LHM-fed fields just
        stay `--` until the user runs the installer.
        """
        if self._lhm_spawn_tried:
            return
        self._lhm_spawn_tried = True
        try:
            result = subprocess.run(
                ["schtasks.exe", "/Run", "/TN", LHM_TASK_NAME],
                capture_output=True, text=True, timeout=2.0,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode == 0:
                log.info("LHM unreachable; triggered scheduled task %s", LHM_TASK_NAME)
            else:
                log.info("LHM unreachable; schtasks /Run %s failed rc=%d stderr=%s",
                         LHM_TASK_NAME, result.returncode,
                         (result.stderr or "").strip())
        except (OSError, subprocess.TimeoutExpired) as e:
            log.info("LHM unreachable; schtasks /Run raised: %s", e)
