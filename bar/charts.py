"""Live hardware chart widgets — launched from the Loupedeck (or manually).

Usage:
    pythonw.exe charts.py <metric>

Metrics:
    cpu          CPU load %
    cpu-temp     CPU package temp °C
    gpu          GPU load %
    gpu-temp     GPU core temp °C
    cpu-gpu      CPU + GPU load overlay
    ram          RAM used GB
    vram         Dedicated GPU memory used %
    disk         Per-disk activity % (4 lines)
    disk-temps   Per-disk temperature (4 lines)
    net          Network down/up MiB/s (2 lines)
    temps        CPU + GPU + disk temps overlay

Each chart opens a frameless always-on-top 460x230 window with a 60-second
rolling view. Press Esc or right-click → Close to dismiss.
"""

from __future__ import annotations

import logging
import math
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import psutil
import pyqtgraph as pg
from PyQt6.QtCore import Qt, QTimer, QPoint
from PyQt6.QtGui import QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

# Allow direct-file invocation (e.g. `pythonw.exe C:\...\bar\charts.py cpu`)
# by Loupedeck bindings that have no working-directory field.
if __name__ == "__main__" and __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _common import (
    IS_MACOS, IS_WINDOWS, SingleInstance, colored, fmt, read_published_sample, setup_logging,
)
from bar.model import DISKS, DiskReading, Sample
from bar.window import FloatingWindow

WINDOW_W = 460
WINDOW_H = 230
WINDOW_N_SAMPLES = 60      # 60s @ 1Hz
REFRESH_MS = 1000
TEXT = "#e6e6e6"
CONFIG_DIR = Path(__file__).resolve().parent.parent / ".charts"

log = logging.getLogger("charts")


def _sample_from_json(data: dict | None) -> Sample:
    if not data:
        return Sample()
    data = dict(data)
    data["disks"] = [DiskReading(**d) for d in data.get("disks") or []]
    return Sample(**data)


# -------- metrics --------------------------------------------------------

Series = tuple[str, str, Callable[[Sample], float | None]]  # label, color, reader


@dataclass
class MetricSpec:
    y_label: str
    y_range: tuple[float, float] | None  # None = auto
    series: list[Series]
    # The line above the chart, as HTML. By default it lists each series' value.
    header_fn: Callable[[Sample], str] | None = None

    def header(self, s: Sample) -> str:
        if self.header_fn:
            return self.header_fn(s)
        values = [(label, fmt(read(s), self.y_label), color) for label, color, read in self.series]
        if len(values) == 1:
            label, value, color = values[0]
            return f"{label} {colored(value, color)}"
        gap = "&nbsp;" * (3 if len(values) < 5 else 1)
        return gap.join(colored(f"{label} {value}", color) for label, value, color in values)


def _disks(field: str, colors=("#4ea1ff", "#57d787", "#ff9f43", "#c780ff")) -> list[Series]:
    def reader(i: int):
        return lambda s: getattr(s.disks[i], field) if s.disks and i < len(s.disks) else None
    labels = [d.label for d in DISKS] if IS_WINDOWS else ["SSD"]
    return [(label, color, reader(i)) for i, (label, color) in enumerate(zip(labels, colors))]


def _memory(name: str, used: float | None, total: float | None) -> str:
    if used is None or not total:
        return name + " --"
    return f"{name} " + colored(f"{used:.1f}/{total:.0f}G ({100 * used / total:.0f}%)", "#c780ff")


def _vram_percent(s: Sample) -> float | None:
    if s.gpu_vram_used_gb is not None and s.gpu_vram_total_gb:
        return 100 * s.gpu_vram_used_gb / s.gpu_vram_total_gb
    return None


def _network(s: Sample) -> str:
    return (colored(f"↓ {fmt(s.net_down_mbps, 'M/s', 1)}", "#4ea1ff") + "&nbsp;&nbsp;&nbsp;"
            + colored(f"↑ {fmt(s.net_up_mbps, 'M/s', 1)}", "#ff9f43"))


CPU: Series = ("CPU", "#4ea1ff", lambda s: s.cpu_pct)
GPU: Series = ("GPU", "#57d787", lambda s: s.gpu_pct)
CPU_TEMP: Series = ("CPU", "#ff6b6b", lambda s: s.cpu_temp_c)
GPU_TEMP: Series = ("GPU", "#ff9f43", lambda s: s.gpu_temp_c)
RAM_GB = max(1, round(psutil.virtual_memory().total / 1024**3))

METRICS: dict[str, MetricSpec] = {
    "cpu": MetricSpec("%", (0, 100), [CPU]),
    "cpu-temp": MetricSpec("°C", (20, 100), [CPU_TEMP]),
    "gpu": MetricSpec("%", (0, 100), [GPU]),
    "gpu-temp": MetricSpec("°C", (20, 100), [GPU_TEMP]),
    "cpu-gpu": MetricSpec("%", (0, 100), [CPU, GPU]),
    "ram": MetricSpec("GB", (0, RAM_GB), [("RAM", "#c780ff", lambda s: s.ram_used_gb)],
                      lambda s: _memory("RAM", s.ram_used_gb, s.ram_total_gb)),
    "vram": MetricSpec("%", (0, 100), [("VRAM", "#c780ff", _vram_percent)],
                       lambda s: _memory("VRAM", s.gpu_vram_used_gb, s.gpu_vram_total_gb)),
    "disk": MetricSpec("%", (0, 100), _disks("activity_pct")),
    "disk-temps": MetricSpec("°C", (20, 80), _disks("temp_c")),
    "net": MetricSpec("MiB/s", None, [("down", "#4ea1ff", lambda s: s.net_down_mbps),
                                      ("up", "#ff9f43", lambda s: s.net_up_mbps)], _network),
    "temps": MetricSpec("°C", (20, 100), [
        CPU_TEMP, GPU_TEMP, *_disks("temp_c", ("#4ea1ff", "#57d787", "#a0a0a0", "#c780ff"))]),
}


# -------- windows --------------------------------------------------------

def chart_position(area, index: int, count: int) -> QPoint:
    """Center a compact grid in the primary work area, clear of the taskbar."""
    gap = 10
    fit = max(1, (area.width() + gap) // (WINDOW_W + gap))
    columns = min(fit, math.ceil(math.sqrt(count)))
    rows = math.ceil(count / columns)
    row, col = divmod(index, columns)
    width = columns * (WINDOW_W + gap) - gap
    step = min(WINDOW_H + gap, max(0, area.height() - WINDOW_H) // max(1, rows - 1))
    top = min(60, max(0, area.height() - WINDOW_H - (rows - 1) * step) // 2)
    return area.topLeft() + QPoint(max(0, area.width() - width) // 2 + col * (WINDOW_W + gap),
                                  top + row * step)


class PlotWindow(FloatingWindow):
    """Rolling line chart below a one-line header. Esc closes it."""

    def __init__(self, name: str, size: tuple[int, int], samples: int, step: float,
                 x_label: str, y_label: str) -> None:
        super().__init__(CONFIG_DIR / f"{name}.json")
        self.resize(*size)
        self.header = QLabel()
        self.header.setTextFormat(Qt.TextFormat.RichText)
        self.header.setFont(QFont(["Cascadia Mono", "Menlo", "Consolas"], 9))
        self.header.setStyleSheet(f"color: {TEXT}; padding: 4px 8px 0 10px; background: transparent;")
        self.header.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        pg.setConfigOptions(antialias=True, background=None, foreground=TEXT)
        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.plot.getAxis("left").setLabel(y_label)
        self.plot.getAxis("bottom").setLabel(x_label)
        self.plot.setXRange(-samples * step, 0, padding=0)
        self.plot.addLegend(offset=(-10, 10))
        self._x = [(i - samples + 1) * step for i in range(samples)]

        root = QWidget(self)
        root.setStyleSheet("background: rgba(20, 20, 22, 220); border-radius: 10px;")
        inner = QVBoxLayout(root)
        inner.setContentsMargins(2, 2, 2, 2)
        inner.setSpacing(0)
        inner.addWidget(self.header)
        inner.addWidget(self.plot)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)

        QShortcut(QKeySequence("Esc"), self, activated=self.close)
        self.load_position()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(REFRESH_MS)

    def add_line(self, name: str, color: str):
        return self.plot.plot(name=name, pen=pg.mkPen(color=color, width=2))

    def draw_line(self, line, history) -> None:
        points = [(x, y) for x, y in zip(self._x, history) if y is not None]
        line.setData([x for x, _ in points], [y for _, y in points])


class ChartWindow(PlotWindow):
    def __init__(self, metric: str) -> None:
        self._spec = spec = METRICS[metric]
        super().__init__(metric, (WINDOW_W, WINDOW_H), WINDOW_N_SAMPLES, 1, "seconds ago", spec.y_label)
        if spec.y_range is not None:
            self.plot.setYRange(*spec.y_range, padding=0)
        self._lines = [(self.add_line(label, color), read,
                        deque([None] * WINDOW_N_SAMPLES, maxlen=WINDOW_N_SAMPLES))
                       for label, color, read in spec.series]
        self._tick()

    def _tick(self) -> None:
        sample = _sample_from_json(read_published_sample())
        for line, read, history in self._lines:
            history.append(read(sample))
            self.draw_line(line, history)
        self.header.setText(self._spec.header(sample))

    def handle_message(self, message: str) -> None:
        parts = message.split()
        if len(parts) != 3 or parts[0] != "arrange":
            return
        try:
            index, count = map(int, parts[1:])
        except ValueError:
            return
        if 0 <= index < count <= len(METRICS):
            # Only a manual drag should overwrite the user's saved position.
            self.move(chart_position(QApplication.primaryScreen().availableGeometry(), index, count))


def run_window(name: str, create: Callable[[], PlotWindow], log: logging.Logger) -> int:
    """Show a chart, or close it if it is already open."""
    app = QApplication(sys.argv)
    if IS_MACOS:
        from bar.macwin import accessory_mode
        accessory_mode()  # no Dock icon; don't deactivate the window on focus loss
    single = SingleInstance(name, log)
    if single.signal_existing():
        return 0
    win = create()
    single.become_primary(win.close, on_message=getattr(win, "handle_message", None))
    win.show()
    return app.exec()


def main() -> int:
    _, log_path = setup_logging("charts", "hardware-bar-charts.log")
    log.info("launch argv=%s log=%s", sys.argv[1:], log_path)

    if len(sys.argv) != 2 or sys.argv[1] not in METRICS:
        print("Usage: charts.py <metric>")
        print("Available metrics: " + ", ".join(METRICS))
        return 2
    metric = sys.argv[1]
    return run_window(f"hardware-bar-chart-{metric}", lambda: ChartWindow(metric), log)


if __name__ == "__main__":
    sys.exit(main())
