"""Project-wide shared helpers. Sits at the project root so any module
(bar, brightness, audio, nightlight, meross, discovery) can import from
it without depending on the bar package.

Provides:
    setup_logging(name, filename)        attach file+stderr handlers to a named logger
    run_tool(name, *args)                run a system or Homebrew command, None on failure
    publish_sample / read_published_sample  bar↔chart JSON broadcast
    save_window_pos / load_window_pos    JSON {x,y} persistence for frameless windows
    SingleInstance(name, log)            QLocalServer one-instance toggle (Qt lazy)
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

# Platform flags — used across the project to pick OS-specific backends.
# The hardware bar started life Windows-only (LibreHardwareMonitor, pycaw,
# DDC/CI + SDRWhiteLevel, the Night Light registry blob); the macOS port keeps
# the same public APIs but swaps in Darwin backends behind these flags.
IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

SAMPLE_FILE = Path(tempfile.gettempdir()) / "hardware-bar-sample.json"
SAMPLE_STALE_S = 3.0  # > REFRESH_MS * 2; older = bar not running


def setup_logging(name: str, log_filename: str) -> tuple[logging.Logger, Path]:
    """Configure a module logger writing to %TEMP%/<log_filename> + stderr."""
    log = logging.getLogger(name)
    log.setLevel(logging.INFO)
    log.handlers.clear()
    log_path = Path(tempfile.gettempdir()) / log_filename
    fmt = logging.Formatter("%(asctime)s [%(process)5d] %(levelname)s: %(message)s",
                            datefmt="%H:%M:%S")
    fh = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    try:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        log.addHandler(sh)
    except Exception:
        pass  # pythonw has no stderr
    return log, log_path


def run_tool(name: str, *args: str) -> str | None:
    """Run a command and return its output, or None if it is missing or fails.

    An app started at login on macOS has none of Homebrew's folders on its PATH.
    """
    exe = next(filter(None, map(shutil.which, (
        name, f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}"))), None)
    if exe is None:
        return None
    try:
        result = subprocess.run([exe, *args], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def fmt(val: float | None, unit: str, digits: int = 0) -> str:
    """Format a metric value with its unit, or '--<unit>' when missing."""
    if val is None:
        return f"--{unit}"
    return f"{val:.{digits}f}{unit}"


def colored(text: str, color: str, default: str | None = None) -> str:
    """Wrap text in a coloured HTML span. If `default` is given and equals
    `color`, return the text unwrapped — keeps the bar's markup lean for the
    common (default-colour) case."""
    if default is not None and color == default:
        return text
    return f'<span style="color:{color}">{text}</span>'


def publish_sample(sample: Any) -> None:
    """Atomically write the current Sample to SAMPLE_FILE. Silent on error."""
    try:
        data = asdict(sample) if is_dataclass(sample) else sample
        tmp = SAMPLE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        tmp.replace(SAMPLE_FILE)
    except (OSError, TypeError):
        pass


def read_published_sample() -> dict[str, Any] | None:
    """Return the most recent published sample dict if fresh, else None."""
    try:
        st = SAMPLE_FILE.stat()
        # Allow one Windows clock tick of skew between file and system time.
        if not -0.016 <= time.time() - st.st_mtime <= SAMPLE_STALE_S:
            return None
        sample = json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
        return sample if isinstance(sample, dict) else None
    except (OSError, ValueError):
        return None


def save_window_pos(path: Path, widget) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"x": widget.x(), "y": widget.y()}))
    except OSError:
        pass


def load_window_pos(path: Path, widget, fallback_xy: tuple[int, int]) -> None:
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QRect

    try:
        cfg = json.loads(path.read_text())
        header = QRect(cfg["x"], cfg["y"], min(widget.width(), 160), 24)
        if any(s.availableGeometry().contains(header) for s in QApplication.screens()):
            widget.move(header.topLeft())
            return
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        pass
    widget.move(*fallback_xy)


class SingleInstance:
    """One-instance toggle via QLocalServer (named pipe on Windows).

    Qt is lazy-imported inside the methods so non-Qt modules can import
    `setup_logging` from this file without dragging PyQt6 into their import.
    """

    def __init__(self, name: str, log: logging.Logger) -> None:
        self._name = name
        self._log = log
        self._server = None

    def signal_existing(self, message: bytes = b"close") -> bool:
        from PyQt6.QtNetwork import QLocalSocket
        sock = QLocalSocket()
        sock.connectToServer(self._name)
        if not sock.waitForConnected(500):
            return False
        sock.write(message)
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        sock.waitForDisconnected(500)
        return True

    def become_primary(self, on_close: Callable[[], None], *, toggle_only=False,
                       on_message: Callable[[str], None] | None = None) -> None:
        from PyQt6.QtNetwork import QLocalServer
        from PyQt6.QtWidgets import QApplication
        QLocalServer.removeServer(self._name)
        self._server = QLocalServer()
        if not self._server.listen(self._name):
            self._log.error("listen failed: %s", self._server.errorString())
            self._server = None
            return

        def _on_new_connection() -> None:
            while self._server is not None and self._server.hasPendingConnections():
                conn = self._server.nextPendingConnection()
                if not conn.bytesAvailable():
                    conn.waitForReadyRead(500)
                msg = bytes(conn.readAll()).decode("utf-8", "ignore")
                conn.disconnectFromServer()
                if msg == "close":
                    if toggle_only:
                        on_close()
                        continue
                    try:
                        self._server.close()
                    except Exception:
                        pass
                    QLocalServer.removeServer(self._name)
                    self._server = None
                    on_close()
                    app = QApplication.instance()
                    if app is not None:
                        app.quit()
                elif on_message is not None:
                    on_message(msg)

        self._server.newConnection.connect(_on_new_connection)
