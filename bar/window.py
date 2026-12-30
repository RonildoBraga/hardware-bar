"""Frameless window that stays on top, can be dragged and remembers its place."""

from pathlib import Path

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from _common import IS_MACOS, load_window_pos, save_window_pos
from bar import macwin

MONO = ["Menlo"] if IS_MACOS else ["Cascadia Mono", "Consolas"]


class FloatingWindow(QWidget):
    def __init__(self, position_file: Path) -> None:
        super().__init__()
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        # Tool keeps the window off the Windows taskbar. On macOS it would hide
        # the window whenever another app is in front.
        if not IS_MACOS:
            flags |= Qt.WindowType.Tool
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Qt doesn't count Tool windows, so the process would outlive this one.
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose)
        self.position_file = position_file
        self._drag_offset: QPoint | None = None

    def load_position(self) -> None:
        area = QApplication.primaryScreen().availableGeometry()
        load_window_pos(self.position_file, self,
                        (area.center().x() - self.width() // 2, area.top() + 60))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if IS_MACOS:
            macwin.float_on_all_spaces(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        save_window_pos(self.position_file, self)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.addAction("Close", self.close)
        menu.exec(event.globalPos())
