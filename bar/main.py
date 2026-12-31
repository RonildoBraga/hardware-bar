"""Hardware monitor with a tray dashboard and a compact floating bar (--classic).

The shared poller reads memory, network, brightness and audio. Sensor backends
provide Windows PDH, NVML, NVMe and LibreHardwareMonitor data or Apple Silicon
temperatures, fans and optional powermetrics readings.
"""

from __future__ import annotations

import logging
import socket
import sys
import time
from pathlib import Path

# Older bindings launch this file directly without a working directory.
if __name__ == "__main__":
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from bar.__main__ import launch
    sys.exit(launch())

import psutil

import audio
import nightlight
from PyQt6.QtCore import Qt, QTimer, QObject, QThread, pyqtSignal, pyqtSlot, QMetaObject
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication, QLabel, QHBoxLayout

from _common import IS_MACOS, IS_WINDOWS, SingleInstance, colored, fmt as _fmt, publish_sample
from bar import deck
from bar.model import Sample
from bar.sensors import local_disks, make_backend
from bar.window import MONO, FloatingWindow
from brightness.protocol import HOST as BRIGHTNESS_HOST, PORT as BRIGHTNESS_PORT, parse_status

REFRESH_MS = 1000
CONFIG_FILE = Path(__file__).resolve().parent.parent / "config.local.json"

# Handlers are attached by the launcher so imports don't create log files.
log = logging.getLogger("bar")

BRIGHTNESS_TIMEOUT_S = 0.15  # fail fast if daemon is down/slow
# Order to display brightness values in the bar. Each entry is a daemon
# index (same as `brightness.client --list`). Indices beyond the connected
# display count are skipped, so a shorter macOS display set degrades cleanly.
BRIGHTNESS_DISPLAY_ORDER: list[int] = [1, 0, 2]

# Color thresholds: value >= threshold paints that colour. Order matters.
THRESHOLDS = {
    "cpu_pct":     [(95, "#ff5555"), (85, "#ffcc44")],
    "cpu_temp_c":  [(90, "#ff5555"), (80, "#ffcc44")],
    "gpu_pct":     [(98, "#ff5555"), (90, "#ffcc44")],
    "gpu_temp_c":  [(83, "#ff5555"), (75, "#ffcc44")],
    "disk_temp_c":  [(70, "#ff5555"), (60, "#ffcc44")],
    "disk_activity":[(95, "#ff5555"), (70, "#ffcc44")],
    "ram_pct":     [(90, "#ff5555"), (80, "#ffcc44")],
}
COLOR_DEFAULT = "#e6e6e6"


# -------- polling --------------------------------------------------------


def _net_totals() -> tuple[int, int]:
    """Bytes received and sent, without traffic that stays inside this computer.

    vEthernet adapters carry Hyper-V, WSL and Docker traffic. Task Manager hides them.
    """
    nics = [n for name, n in psutil.net_io_counters(pernic=True).items()
            if not name.lower().startswith(("loopback", "vethernet") if IS_WINDOWS else "lo")]
    return sum(n.bytes_recv for n in nics), sum(n.bytes_sent for n in nics)


class Poller:
    def __init__(self) -> None:
        # Created on the worker thread (see PollWorker.start) so backend init
        # — PDH/NVML on Windows — happens off the GUI thread.
        self._backend = make_backend()
        self._last_net = _net_totals()
        self._last_net_t = time.monotonic()

    def sample(self) -> Sample:
        s = Sample()

        # Platform hardware: cpu%, gpu, cpu temp/power, fans, disks.
        self._backend.populate(s)

        # ram
        try:
            mem = psutil.virtual_memory()
            s.ram_used_gb = mem.used / 1024**3
            s.ram_total_gb = mem.total / 1024**3
        except Exception:
            pass

        # network rates
        try:
            now = time.monotonic()
            cur = _net_totals()
            dt = max(now - self._last_net_t, 1e-6)
            s.net_down_mbps = (cur[0] - self._last_net[0]) * 8 / dt / 1e6
            s.net_up_mbps = (cur[1] - self._last_net[1]) * 8 / dt / 1e6
            self._last_net, self._last_net_t = cur, now
        except Exception:
            pass

        # brightness daemon status — optional, silent if daemon not running
        s.brightness_pcts = _poll_brightness()

        # blue-light reduction (Windows Night Light / macOS Night Shift)
        s.nightlight_on = nightlight.is_enabled()

        # audio — fast; defensive against device transitions
        try:
            status = audio.get_status()
            s.volume_pct = status["volume"]
            s.volume_muted = status["mute"]
            s.audio_device = status["device"]
        except Exception:
            pass

        return s


# -------- brightness daemon ---------------------------------------------


def _poll_brightness() -> list[int | None]:
    """Query the brightness daemon for per-display percent values.

    Wire format: 'status' -> '0:40 1:38 2:50' (or '0:- 1:38 ...' for unknown).
    Returns [] if the daemon is unreachable — the bar silently hides the field.
    """
    try:
        with socket.create_connection((BRIGHTNESS_HOST, BRIGHTNESS_PORT),
                                      timeout=BRIGHTNESS_TIMEOUT_S) as s:
            s.sendall(b"status\n")
            reply = s.recv(512).decode("utf-8", errors="replace")
    except (OSError, socket.timeout):
        return []

    return parse_status(reply)


# -------- ui -------------------------------------------------------------


def _abbreviate_device(name: str, max_len: int = 16) -> str:
    """Strip the " (driver name)" suffix Windows appends, then cap length."""
    paren = name.find(" (")
    if paren > 0:
        name = name[:paren]
    return name if len(name) <= max_len else name[:max_len - 1] + "…"


def _colored(text: str, key: str, val: float | None) -> str:
    """Color a value that has reached one of its thresholds."""
    for threshold, color in THRESHOLDS[key]:
        if val is not None and val >= threshold:
            return colored(text, color)
    return text


def render(s: Sample) -> str:
    """Render the bar as HTML so values can be individually coloured by threshold."""
    def level(key: str, val: float | None, unit: str) -> str:
        return _colored(_fmt(val, unit), key, val)

    cpu = ["CPU", level("cpu_pct", s.cpu_pct, "%")]
    if s.cpu_clock_ghz is not None:
        cpu.append(f"{s.cpu_clock_ghz:.1f}G")
    cpu += [level("cpu_temp_c", s.cpu_temp_c, "°C"), _fmt(s.cpu_power_w, "W")]
    sections = [cpu]

    # An Apple GPU shares the CPU's die and memory, so show only its load and
    # power there, and only the ones that are known.
    if IS_MACOS:
        gpu = []
        if s.gpu_pct is not None:
            gpu.append(level("gpu_pct", s.gpu_pct, "%"))
        if s.gpu_power_w is not None:
            gpu.append(_fmt(s.gpu_power_w, "W"))
    else:
        gpu = [level("gpu_pct", s.gpu_pct, "%")]
        if s.gpu_clock_ghz is not None:
            gpu.append(f"{s.gpu_clock_ghz:.1f}G")
        gpu.append(level("gpu_temp_c", s.gpu_temp_c, "°C"))
        if s.gpu_vram_used_gb is not None and s.gpu_vram_total_gb is not None:
            gpu.append(f"{s.gpu_vram_used_gb:.1f}/{s.gpu_vram_total_gb:.0f}G")
        gpu.append(_fmt(s.gpu_power_w, "W"))
    if gpu:
        sections.append(["GPU", *gpu])

    ram = "--"
    if s.ram_used_gb is not None and s.ram_total_gb:
        ram = _colored(f"{s.ram_used_gb:.1f}/{s.ram_total_gb:.0f}G", "ram_pct",
                       100 * s.ram_used_gb / s.ram_total_gb)
    sections.append(["RAM", ram])
    sections.append([f"NET ↓{_fmt(s.net_down_mbps, 'M', 1)} ↑{_fmt(s.net_up_mbps, 'M', 1)}"])

    if s.brightness_pcts:
        # Displays the order list doesn't mention follow in daemon order.
        count = range(len(s.brightness_pcts))
        order = [i for i in BRIGHTNESS_DISPLAY_ORDER if i in count]
        order += [i for i in count if i not in order]
        sections.append(["BRI", *("--" if s.brightness_pcts[i] is None else f"{s.brightness_pcts[i]}%"
                                  for i in order)])
    if s.nightlight_on is not None:  # a warm color when on, like the tint itself
        sections.append(["NL", colored("on", "#ffcc44") if s.nightlight_on else "off"])
    if s.volume_pct is not None:
        sections.append(["VOL", colored("MUTE", "#ff5555") if s.volume_muted else f"{s.volume_pct}%"])
    if s.audio_device:
        sections.append(["OUT", _abbreviate_device(s.audio_device)])
    if s.aio_rpm is not None:
        sections.append([f"AIO {s.aio_rpm:.0f}rpm"])
    if s.case_fans:
        sections.append(["FAN", *("--" if rpm is None else f"{rpm:.0f}" for _, rpm in s.case_fans)])
    if s.gpu_fan_rpm is not None:
        sections.append([f"GPU-FAN {s.gpu_fan_rpm:.0f}rpm"])
    for disk in s.disks or []:
        sections.append([disk.label, level("disk_temp_c", disk.temp_c, "°C"),
                         level("disk_activity", disk.activity_pct, "%")])
    return "&nbsp;&nbsp;&nbsp;".join(map(" ".join, sections))


class PollWorker(QObject):
    """Runs the Poller on a background thread so blocking I/O (the LHM HTTP
    request and the brightness socket) never stalls the GUI. Owns a QTimer
    that lives in the worker thread once `start` runs there; each tick emits
    the fresh Sample back to the GUI thread via the `sampled` signal."""

    sampled = pyqtSignal(object)

    def __init__(self) -> None:
        super().__init__()
        self._poller: Poller | None = None
        self._profiles = deck.Profiles()
        self._timer: QTimer | None = None

    @pyqtSlot()
    def start(self) -> None:
        self._poller = Poller()  # init backend (NVML/PDH) on the worker thread
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)
        self._timer.start(REFRESH_MS)
        self._poll()

    @pyqtSlot()
    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()

    def _poll(self) -> None:
        sample = self._poller.sample()
        sample.ct_profile = self._profiles.current()
        publish_sample(sample)  # off-thread file write so bar.charts can subscribe
        self.sampled.emit(sample)


class Bar(FloatingWindow):
    def __init__(self) -> None:
        super().__init__(CONFIG_FILE)
        # While True, keep the bar pinned flush to the top-right corner as its
        # width changes (content/platform-dependent). Cleared once the user
        # drags it somewhere, or if a saved position is loaded.
        self._auto_position = not CONFIG_FILE.exists()

        self.label = QLabel("initializing…")
        self.label.setTextFormat(Qt.TextFormat.RichText)
        # Rich-text QLabel intercepts mouse events; make it transparent to them
        # so drag (press/move/release) reaches the parent Bar widget.
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.label.setFont(QFont(MONO, 10))
        self.label.setStyleSheet(
            "background: rgba(20, 20, 22, 200);"
            f"color: {COLOR_DEFAULT};"
            "padding: 6px 14px;"
            "border-radius: 10px;"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label)

        self.adjustSize()
        if self._auto_position:
            self._pin_top_right()
        else:
            self.load_position()

        # Poll on a worker thread so blocking I/O can't freeze the UI.
        self._poll_thread = QThread(self)
        self._worker = PollWorker()
        self._worker.moveToThread(self._poll_thread)
        self._poll_thread.started.connect(self._worker.start)
        self._worker.sampled.connect(self._on_sample)
        self._poll_thread.start()

    def _on_sample(self, sample: Sample) -> None:
        self.label.setText(render(sample))
        self.adjustSize()  # triggers resizeEvent -> re-pin if auto-positioning

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # resizeEvent fires after the new geometry is applied, so width() is
        # reliable here (unlike frameGeometry() right after show()).
        if self._auto_position:
            self._pin_top_right()

    def _pin_top_right(self) -> None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        x = max(area.left(), area.right() - self.width() - 5)
        self.move(x, area.top() + 8)

    def shutdown(self) -> None:
        """Stop the worker's timer and join its thread before the app exits."""
        QMetaObject.invokeMethod(
            self._worker, "stop", Qt.ConnectionType.BlockingQueuedConnection
        )
        self._poll_thread.quit()
        self._poll_thread.wait(2000)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        self._auto_position = False  # user chose a spot; stop auto-pinning


def main() -> int:
    app = QApplication(sys.argv)
    if IS_MACOS:
        from bar.macwin import accessory_mode
        accessory_mode()  # no Dock icon; don't deactivate the widget on focus loss

    single = SingleInstance("hardware-bar", log)
    startup = "--ct-startup" in sys.argv
    # A repeated sign-in launch must leave the existing panel alone.
    if single.signal_existing(b"ping" if startup else b"close"):
        return 0

    classic = "--classic" in sys.argv
    if classic:
        bar = Bar()
        single.become_primary(bar.close)
    else:
        from bar.dashboard import Dashboard
        app.setQuitOnLastWindowClosed(False)
        bar = Dashboard(PollWorker(), local_disks())
        single.become_primary(bar.toggle, toggle_only=True)
        # Both CT launch modes already requested brightness in start_at_login().
        if IS_MACOS and not startup and "--ct" not in sys.argv:
            deck.read_brightness()
    app.aboutToQuit.connect(bar.shutdown)
    if not startup or classic:
        bar.show()
    return app.exec()
