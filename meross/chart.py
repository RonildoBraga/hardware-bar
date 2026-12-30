"""meross/chart.py — live chart of per-plug power draw.

Own Qt window (not part of bar.charts) because Meross calls are cloud-
routed and 100-500ms each — far too slow to mix into the 1 Hz bar
Poller. Instead, a background asyncio thread holds the MQTT connection
open and polls all plugs in parallel every POLL_INTERVAL_S, dropping
results into a shared buffer that the Qt timer reads at ~1 Hz.

One line per plug. A text header shows the live total and top-3 consumers.

Usage:
    python -m meross.chart

Same single-instance toggle as bar.charts — a second launch closes the
existing window. Position persists across launches under .charts/.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from meross_iot.controller.mixins.electricity import ElectricityMixin

# Allow direct-file invocation (e.g. `pythonw.exe C:\...\meross\chart.py` from
# a Loupedeck binding without a working-directory field) — put the project
# root on sys.path so the `meross` package is importable.
if __name__ == "__main__" and __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _common import colored, setup_logging
from bar.charts import CONFIG_DIR, PlotWindow, run_window
from meross.core import _connect, _instant_power, _quiet_meross_loggers

log = logging.getLogger("meross.chart")

CSV_FILE        = CONFIG_DIR / "meross-energy.csv"

POLL_INTERVAL_S   = 10.0
HISTORY_MINUTES   = 20
WINDOW_N_SAMPLES  = int(HISTORY_MINUTES * 60 / POLL_INTERVAL_S)  # 120 samples

# Stable palette cycled by device-name sort order. Distinct hues + mid-brightness
# so lines stay distinguishable against the dark background.
PALETTE = [
    "#4ea1ff", "#57d787", "#ff9f43", "#c780ff", "#ff6b6b",
    "#ffcc44", "#4ec0ff", "#87d757", "#ff80bf", "#a0a0a0",
    "#80ffff", "#e0c080",
]


# -------- shared state ------------------------------------------------

@dataclass
class Device:
    name:    str
    color:   str
    history: deque                  # rolling deque of float|None, len == WINDOW_N_SAMPLES


@dataclass
class SharedState:
    lock:         threading.Lock            = field(default_factory=threading.Lock)
    devices:      list[Device]              = field(default_factory=list)  # sorted by name
    status:       str                       = "connecting..."
    last_update:  Optional[float]           = None
    stop:         threading.Event           = field(default_factory=threading.Event)


# -------- async poller ------------------------------------------------

async def _poll_loop(shared: SharedState) -> None:
    log.info("connecting to Meross cloud...")
    try:
        http, manager = await _connect()
    except Exception as e:
        log.exception("connect failed")
        with shared.lock:
            shared.status = f"login failed: {e}"
        return

    try:
        # First discovery runs inside _connect(); enrollment for some devices
        # completes asynchronously via MQTT ability-queries AFTER that returns.
        # Give it settling time and re-discover to catch late enrollments —
        # otherwise we can end up with only the first-to-respond plug.
        with shared.lock:
            shared.status = "discovering devices..."
        for _ in range(3):
            await asyncio.sleep(2.0)
            try:
                await manager.async_device_discovery()
            except Exception as e:
                log.warning("re-discovery failed: %s", e)

        plugs = [p for p in manager.find_devices() if isinstance(p, ElectricityMixin)]
        plugs.sort(key=lambda p: p.name.casefold())
        log.info("discovered %d ElectricityMixin device(s): %s",
                 len(plugs), ", ".join(p.name for p in plugs))
        if not plugs:
            with shared.lock:
                shared.status = "no energy-monitoring plugs online"
            log.error("no ElectricityMixin devices online")
            return

        with shared.lock:
            shared.devices = [
                Device(p.name, PALETTE[i % len(PALETTE)],
                       deque([None] * WINDOW_N_SAMPLES, maxlen=WINDOW_N_SAMPLES))
                for i, p in enumerate(plugs)]
            shared.status = f"polling {len(plugs)} plug(s) every {POLL_INTERVAL_S:.0f}s"
        log.info("polling %d plugs", len(plugs))

        # Ensure CSV dir exists
        try:
            CONFIG_DIR.mkdir(exist_ok=True)
        except OSError:
            pass

        while not shared.stop.is_set():
            t0 = time.monotonic()
            results = await asyncio.gather(*map(_instant_power, plugs))
            ts = time.time()

            with shared.lock:
                for device, power in zip(shared.devices, results):
                    device.history.append(power)
                shared.last_update = ts

            # Append to CSV (one row per device per sample, ISO timestamp for
            # readable later analysis).
            try:
                iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))
                with CSV_FILE.open("a", encoding="utf-8") as f:
                    for device, power in zip(shared.devices, results):
                        watts = "" if power is None else f"{power:.2f}"
                        f.write(f"{iso},{device.name},{watts}\n")
            except OSError as e:
                log.warning("csv write failed: %s", e)

            # Interruptible wait — check stop flag every 250ms so we can
            # shut down within ~250ms of the window closing, not 10s.
            elapsed = time.monotonic() - t0
            remaining = max(0.0, POLL_INTERVAL_S - elapsed)
            end = time.monotonic() + remaining
            while not shared.stop.is_set() and time.monotonic() < end:
                await asyncio.sleep(0.25)

    finally:
        try:
            manager.close()
        except Exception:
            pass


def _run_poller(shared: SharedState) -> None:
    try:
        asyncio.run(_poll_loop(shared))
    except Exception:
        log.exception("poller thread crashed")


# -------- chart window ------------------------------------------------

class EnergyChart(PlotWindow):
    def __init__(self) -> None:
        super().__init__("meross-energy", (720, 360), WINDOW_N_SAMPLES, POLL_INTERVAL_S / 60,
                         "minutes ago", "W")
        self.shared = SharedState()
        self._lines: list = []  # added once the poller knows which plugs exist
        self._tick()
        threading.Thread(target=_run_poller, args=(self.shared,),
                         name="meross-chart-poller", daemon=True).start()

    def _tick(self) -> None:
        with self.shared.lock:
            devices = [(d.name, d.color, list(d.history)) for d in self.shared.devices]
            status = self.shared.status
            last_update = self.shared.last_update
        if not devices:
            self.header.setText(status)
            return
        if not self._lines:
            self._lines = [self.add_line(name, color) for name, color, _ in devices]
        for line, (_, _, history) in zip(self._lines, devices):
            self.draw_line(line, history)

        now = [(history[-1], name, color) for name, color, history in devices
               if history[-1] is not None]
        text = f"TOTAL <b>{sum(watts for watts, _, _ in now):.0f}W</b>"
        age = time.time() - last_update if last_update else 0
        if age > POLL_INTERVAL_S * 2:
            text += " " + colored(f"(stale {age:.0f}s)", "#ff5555")
        top = sorted(now, key=lambda x: -x[0])[:3]
        self.header.setText(text + "&nbsp;&nbsp;&nbsp;" + "&nbsp;&nbsp;".join(
            colored(f"{name} {watts:.0f}W", color) for watts, name, color in top))

    def closeEvent(self, event) -> None:
        log.info("window closing; stopping poller")
        self.shared.stop.set()
        super().closeEvent(event)


def main() -> int:
    _, log_path = setup_logging("meross.chart", "hardware-bar-meross-chart.log")
    _quiet_meross_loggers()
    log.info("launch argv=%s log=%s", sys.argv[1:], log_path)
    return run_window("hardware-bar-meross-energy", EnergyChart, log)


if __name__ == "__main__":
    sys.exit(main())
