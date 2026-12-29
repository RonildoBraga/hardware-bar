"""Tray dashboard for the hardware monitor on Windows and macOS. All sensor I/O stays on the poll thread."""
from collections import deque
from datetime import datetime
from pathlib import Path
from time import monotonic

from PyQt6.QtCore import Qt, QThread, QMetaObject, QTimer, QPointF, QSettings
from PyQt6.QtGui import QColor, QCursor, QIcon, QPainter, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton,
    QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from _common import IS_MACOS, load_window_pos, save_window_pos
from bar import deck, macwin

POSITION = Path(__file__).resolve().parents[1] / ".charts" / "hardware.json"
COMPACT_WIDTH = 552
PAGES = ("Overview", "Cooling", "Storage", "Desktop")
DARK = "#1B1D22 #282B32 #3C414B #F5F6F8 #B5BECB #90D2FF #273F52 #65DFB5 #F4C36B #C8A5FF"
LIGHT = "#F3F5F9 #FFFFFF #DDE2EA #192334 #526379 #005EAA #DCEEFE #007452 #965400 #7846BB"
FONT = ".AppleSystemUIFont" if IS_MACOS else "Segoe UI"
ICON_FONT = "" if IS_MACOS else "font:15px 'Segoe Fluent Icons';"
COMPUTER = "This Mac" if IS_MACOS else "Local PC"
BLUE_LIGHT = "Night Shift" if IS_MACOS else "Night Light"
COOLING = ([("fan", "Fans")] if IS_MACOS else
           [("pump", "AIO pump"), ("fan", "Case fans"), ("gf", "GPU fans")])
# The Windows icon font does not exist on macOS, so the same shapes are drawn there.
GLYPHS = {"pin": "\ue718", "more": "\ue712", "close": "\ue8bb"}


def value(n, suffix="", digits=0):
    return "—" if n is None else f"{n:.{digits}f}{suffix}"


def memory(used, total):
    return "—" if used is None or not total else f"{used:.1f} / {total:.1f} GB"


def chip_icon():
    image = QPixmap(96, 96)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.scale(2, 2)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#90D2FF"), 3))
    p.setBrush(QColor("#273F52"))
    p.drawRoundedRect(8, 8, 32, 32, 6, 6)
    p.drawRect(17, 17, 14, 14)
    for n in (15, 24, 33):
        for a, b in ((2, 8), (40, 46)):
            p.drawLine(n, a, n, b)
            p.drawLine(a, n, b, n)
    p.end()
    return QIcon(image)


def glyph_icon(name, color):
    """Draw a header button's symbol on a 16-unit grid, sharp on Retina displays."""
    image = QPixmap(64, 64)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(4, 4)
    p.setPen(QPen(QColor(color), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    if name == "close":
        p.drawLine(QPointF(3.5, 3.5), QPointF(12.5, 12.5))
        p.drawLine(QPointF(12.5, 3.5), QPointF(3.5, 12.5))
    elif name == "more":
        p.setBrush(QColor(color))
        for x in (3, 8, 13):
            p.drawEllipse(QPointF(x, 8), 0.7, 0.7)
    else:
        p.translate(8, 8)
        p.rotate(45)
        p.drawPolygon([QPointF(x, y) for x, y in (
            (-2.5, -7), (2.5, -7), (2, -2), (4, 1), (-4, 1), (-2, -2))])
        p.drawLine(QPointF(0, 1), QPointF(0, 7))
    p.end()
    return QIcon(image)


class History(QWidget):
    """One minute of timestamped samples. Leave gaps for missing readings."""
    def __init__(self):
        super().__init__()
        self.points = deque(maxlen=100)
        self.setFixedHeight(104)
        self.colors = ()
        self.unit = "%"

    def paintEvent(self, event):
        if not self.colors:
            return
        edge, muted, *lines = self.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        end = self.points[-1][0] if self.points else monotonic()
        peak = max((v for _, pair in self.points for v in pair if v is not None), default=0)
        scale = max(100, 25 * ((int(peak) + 24) // 25))
        w = self.width() - 51
        for y, tick in ((10, scale), (46, scale / 2), (82, 0)):
            p.setPen(QColor(edge))
            p.drawLine(0, y, w, y)
            p.setPen(QColor(muted))
            p.drawText(w + 7, y + 5, f"{tick:g}{self.unit}")
        p.drawText(0, 101, "60s ago")
        p.drawText(w - 27, 101, "Now")
        for index, color in enumerate(lines):
            p.setPen(QPen(QColor(color), 2))
            prev = None
            last = 0.0
            for stamp, pair in self.points:
                n = pair[index]
                if n is None:
                    prev = None
                    continue
                pt = QPointF(w * (1 + (stamp - end) / 60), 82 - n * 72 / scale)
                if prev is not None and stamp - last < 3:
                    p.drawLine(prev, pt)
                else:
                    p.drawPoint(pt)
                prev, last = pt, stamp
        p.end()

    def add(self, now, a, b):
        self.points.append((now, (a, b)))
        while self.points[0][0] < now - 60:
            self.points.popleft()
        self.update()


class Pages(QStackedWidget):
    """Size the panel to the selected page, including shorter device lists."""
    def sizeHint(self):
        return self.currentWidget().sizeHint() if self.currentWidget() else super().sizeHint()

    def minimumSizeHint(self):
        return self.sizeHint()


class Dashboard(QWidget):
    def __init__(self, worker, disks):
        # macOS hides Tool windows whenever another app is in front, and draws a
        # shadow that goes stale when a translucent window changes size.
        kind = (Qt.WindowType.Window | Qt.WindowType.NoDropShadowWindowHint if IS_MACOS
                else Qt.WindowType.Tool)
        super().__init__(None, kind | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Hardware")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(COMPACT_WIDTH)
        self.settings = QSettings("HardwareBar", "Dashboard")
        self.disks = disks
        self.fields = {}
        self.graphs = []
        self.last_sample = None
        self.drag = None
        self.hidden_at = 0.0
        self.icon = chip_icon()
        self.setWindowIcon(self.icon)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(objectName="panel")
        outer.addWidget(panel)
        body = QVBoxLayout(panel)
        body.setContentsMargins(16, 14, 16, 12)
        body.setSpacing(10)
        header = QHBoxLayout()
        badge = QLabel()
        badge.setPixmap(self.icon.pixmap(34, 34))
        header.addWidget(badge)
        header.addWidget(QLabel("Hardware", objectName="title"), 1)
        self.state = QLabel("Starting")
        header.addWidget(self.state)
        self.pin = QPushButton(objectName="icon")
        self.pin.setCheckable(True)
        # The Mac widget replaces an always-visible bar, so it starts out pinned.
        self.pin.setChecked(self.settings.value("pin", IS_MACOS, type=bool))
        self.pin.toggled.connect(self.pin_changed)
        more = QPushButton(objectName="icon")
        close = QPushButton(objectName="icon")
        self.glyphs = {"pin": self.pin, "more": more, "close": close}
        close.clicked.connect(self.hide)
        for button, name in ((self.pin, "Keep open"), (more, "Settings"), (close, "Hide (Esc)")):
            button.setToolTip(name)
            button.setAccessibleName(name)
            header.addWidget(button)
        body.addLayout(header)
        self.source = QLabel("Waiting for sensors", objectName="muted")
        body.addWidget(self.source)
        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self.tabs = []
        self.stack = Pages()
        for i, name in enumerate(PAGES):
            tab = QPushButton(name)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            tab.setCheckable(True)
            tab.clicked.connect(lambda _, n=i: self.select(n))
            QShortcut(f"Ctrl+{i+1}", self, activated=lambda n=i: self.select(n))
            tabs.addWidget(tab)
            self.tabs.append(tab)
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(10)
            self.stack.addWidget(page)
        body.addLayout(tabs)
        body.addWidget(self.stack)
        self.build_pages()
        self.select(0)
        self.footer = QLabel("Collecting readings…", objectName="muted")
        body.addWidget(self.footer)
        self.menu = QMenu(self)
        self.menu.addAction("Show / hide", self.toggle)
        theme = self.menu.addAction("Light theme")
        theme.setCheckable(True)
        theme.setChecked(self.settings.value("light", False, type=bool))
        theme.triggered.connect(self.apply_theme)
        self.usb = self.menu.addMenu("Loupedeck CT")
        self.usb.aboutToShow.connect(self.refresh_usb_menu)
        self.usb_state = self.usb.addAction("Offline")
        self.usb_state.setEnabled(False)
        self.usb_toggle = self.usb.addAction("Start USB", self.toggle_usb)
        self.usb_ready = 0
        self.menu.addSeparator()
        self.menu.addAction("Quit hardware monitor", QApplication.quit)
        more.clicked.connect(lambda: self.menu.popup(more.mapToGlobal(more.rect().bottomLeft())))
        self.apply_theme(theme.isChecked())
        self.tray = QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip("Hardware")
        if not IS_MACOS:  # there, a left click would open the menu as well
            self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_click)
        self.tray.show()
        QShortcut("Esc", self, activated=self.hide)
        QShortcut("Ctrl+Q", self, activated=QApplication.quit)
        self.adjustSize()
        self.anchor()
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.check_age)
        self.watch.start(1000)
        self.thread_poll = QThread(self)
        self.worker = worker
        worker.moveToThread(self.thread_poll)
        self.thread_poll.started.connect(worker.start)
        worker.sampled.connect(self.refresh)
        self.thread_poll.finished.connect(worker.deleteLater)
        self.thread_poll.start()

    def card(self, page, title, rows):
        box = QFrame(objectName="card")
        layout = QGridLayout(box)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setVerticalSpacing(9)
        layout.addWidget(QLabel(title, objectName="heading"), 0, 0, 1, 2)
        for row, (key, label) in enumerate(rows, 1):
            field = QLabel("—", objectName="reading")
            field.setTextFormat(Qt.TextFormat.PlainText)
            field.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.fields[key] = field
            layout.addWidget(QLabel(label, objectName="muted"), row, 0)
            layout.addWidget(field, row, 1)
        self.stack.widget(page).layout().addWidget(box)
        return layout

    def build_pages(self):
        for i, (title, unit) in enumerate((("Utilization", "%"), ("Temperature", "°C"))):
            grid = self.card(i, title, [])
            legend = QHBoxLayout()
            for key, name in (("cpu", "CPU"), ("gpu", "GPU")):
                label = QLabel(name, objectName=key)
                self.fields[key + unit] = label
                legend.addWidget(label)
            grid.addLayout(legend, 1, 0, 1, 2)
            graph = History()
            graph.unit = unit
            grid.addWidget(graph, 2, 0, 1, 2)
            self.graphs.append(graph)
        self.card(0, "Memory", [("ram", "System"), ("vram", "Graphics")])
        self.card(0, "Network", [("down", "↓  Download"), ("up", "↑  Upload")])
        self.card(1, "Power and clocks", [("cpu", "Processor"), ("gpu", "Graphics")])
        self.card(1, "Cooling", COOLING)
        for d in self.disks:
            self.card(2, f"{d.label}    ·    {d.lhm_model}",
                      [(d.label, "Temperature   /   Activity")])
        self.card(3, "Audio", [("out", "Output"), ("vol", "Volume")])
        self.card(3, "Display", [("bri", "Brightness"), ("nl", BLUE_LIGHT)])
        for i in range(self.stack.count()):
            self.stack.widget(i).layout().addStretch()

    def refresh_usb_menu(self):
        running, state = deck.connection()
        self.usb_state.setText(state.replace("&", "&&"))
        self.usb_toggle.setText("Stop USB" if running else "Start USB")
        self.usb_toggle.setData(not running)
        self.usb_toggle.setEnabled(monotonic() >= self.usb_ready)

    def toggle_usb(self):
        try:
            deck.set_running(self.usb_toggle.data())
            self.usb_ready = monotonic() + 3
        except OSError as exc:
            QMessageBox.warning(self, "Loupedeck CT", str(exc))

    def pin_changed(self, pinned):
        self.settings.setValue("pin", pinned)
        self.color_glyphs()

    def color_glyphs(self):
        """Match the drawn symbols to the theme. Windows takes them from its icon font."""
        for name, button in self.glyphs.items():
            if IS_MACOS:
                button.setIcon(glyph_icon(name, self.colors[button.isChecked()]))
            else:
                button.setText(GLYPHS[name])

    def apply_theme(self, light):
        self.settings.setValue("light", light)
        bg, card, edge, ink, muted, accent, tint, good, warn, violet = (LIGHT if light else DARK).split()
        self.setStyleSheet(f"""
            QWidget {{color:{ink}; font: 13px '{FONT}';}}
            #panel, QMenu {{background:{bg}; border:1px solid {edge}; border-radius:13px;}}
            #card {{background:{card}; border-radius:9px;}}
            #title {{font-size:22px; font-weight:600;}}
            #heading {{font-size:15px; font-weight:600;}}
            #muted {{color:{muted};}}
            #reading, QPushButton {{font-weight:600;}}
            #cpu, #gpu {{font-size:17px; font-weight:600; color:{accent};}}
            #gpu {{color:{violet};}}
            #live {{color:{good};}}
            #warn {{color:{warn};}}
            QPushButton, QMenu::item {{padding:7px 10px; border:none; border-radius:6px;}}
            QPushButton:hover, QMenu::item:selected {{background:{edge};}}
            QPushButton:checked {{background:{tint}; color:{accent};}}
            #icon {{{ICON_FONT} padding:9px;}}
            QMenu::item:disabled {{color:{muted};}}
            QMenu {{padding:5px;}}
        """)
        self.colors = ink, accent
        self.color_glyphs()
        for graph in self.graphs:
            graph.colors = edge, muted, accent, violet
            graph.update()

    def select(self, index):
        self.stack.setCurrentIndex(index)
        for i, tab in enumerate(self.tabs):
            tab.setChecked(i == index)
        self.stack.updateGeometry()
        if self.isVisible():
            self.adjustSize()
            area = self.screen().availableGeometry()
            if self.frameGeometry().bottom() > area.bottom():
                self.move(self.x(), max(area.top(), area.bottom() + 1 - self.height()))

    def status(self, text, ok):
        name = "live" if ok else "warn"
        if self.state.objectName() != name:
            self.state.setObjectName(name)
            self.state.style().polish(self.state)
        self.state.setText(text)

    def check_age(self):
        if self.last_sample and monotonic() - self.last_sample > 4:
            self.status("Stale", False)
            self.footer.setText("Waiting for a new sample")

    def refresh(self, s):
        self.last_sample = now = monotonic()
        self.graphs[0].add(now, s.cpu_pct, s.gpu_pct)
        self.graphs[1].add(now, s.cpu_temp_c, s.gpu_temp_c)
        self.source.setText(COMPUTER + "    ·    " + datetime.now().strftime("Updated %H:%M:%S"))
        for prefix, name in (("cpu", "CPU"), ("gpu", "GPU")):
            self.fields[prefix+"%"].setText(name + "   " + value(getattr(s, prefix+"_pct"), "%"))
            self.fields[prefix+"°C"].setText(name + "   " + value(getattr(s, prefix+"_temp_c"), " °C"))
            self.fields[prefix].setText(value(getattr(s, prefix+"_power_w"), " W") + "   ·   " +
                                        value(getattr(s, prefix+"_clock_ghz"), " GHz", 2))
        readings = {
            "ram": memory(s.ram_used_gb, s.ram_total_gb),
            "vram": memory(s.gpu_vram_used_gb, s.gpu_vram_total_gb),
            "down": value(s.net_down_mbps, " MiB/s", 2),
            "up": value(s.net_up_mbps, " MiB/s", 2),
            "pump": value(s.aio_rpm, " RPM"), "gf": value(s.gpu_fan_rpm, " RPM"),
            "fan": "   ·   ".join(value(rpm, " RPM") for _, rpm in s.case_fans or []) or "—",
            "vol": "Muted" if s.volume_muted else value(s.volume_pct, "%"),
            "out": s.audio_device or "—",
            "nl": {None: "—", True: "On", False: "Off"}[s.nightlight_on],
            "bri": "   ·   ".join(value(n, "%") for n in s.brightness_pcts) or "—",
        }
        available = 0
        for disk in self.disks:
            readings[disk.label] = "No sensor data"
        for d in s.disks or []:
            if d.temp_c is not None or d.activity_pct is not None:
                readings[d.label] = value(d.temp_c, " °C") + "   /   " + value(d.activity_pct, "%")
                available += 1
        for key, text in readings.items():
            label = self.fields.get(key)
            if label is None:  # a row this platform leaves out
                continue
            label.setToolTip(text)
            label.setText(label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 312))
        self.status("Cached sensors" if s.lhm_cached else "Live", not s.lhm_cached)
        self.footer.setText(f"Storage sensors    {available} of {len(self.disks)} reporting")
        self.tray.setToolTip("Hardware    ·    " + self.fields["cpu%"].text() +
                             "    ·    " + self.fields["gpu%"].text())

    def anchor(self):
        area = QApplication.primaryScreen().availableGeometry()
        load_window_pos(POSITION, self, (
            area.right()-self.width()-14, max(area.top(), area.bottom()-self.height()-14)))
        area = self.screen().availableGeometry()
        self.move(max(area.left(), min(self.x(), area.right() - self.width() + 1)),
                  max(area.top(), min(self.y(), area.bottom() - self.height() + 1)))

    def showEvent(self, event):
        super().showEvent(event)
        if IS_MACOS:
            macwin.float_on_all_spaces(self)
        # Qt finishes laying out the active page after the first show on Windows.
        QTimer.singleShot(0, self.anchor)

    def tray_click(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            # Clicking the menu bar icon can take focus first, which hides an
            # unpinned panel. Don't let the same click bring it straight back.
            if not IS_MACOS or self.isVisible() or monotonic() - self.hidden_at > 0.3:
                self.toggle()
        elif IS_MACOS and reason == QSystemTrayIcon.ActivationReason.Context:
            self.menu.popup(QCursor.pos())

    def toggle(self):
        if self.isVisible():
            self.hide()
        else:
            self.anchor()
            self.show()
            self.raise_()
            if IS_MACOS:
                macwin.activate()
            self.activateWindow()

    def changeEvent(self, event):
        super().changeEvent(event)
        if (event.type() == event.Type.ActivationChange and not self.isActiveWindow()
                and hasattr(self, "menu") and not self.menu.isVisible()
                and not self.pin.isChecked() and not QApplication.activePopupWidget()):
            self.hidden_at = monotonic()
            self.hide()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 60:
            self.drag = event.globalPosition().toPoint() - self.pos()
            if not self.pin.isChecked():
                self.pin.click()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.move(event.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, event):
        if self.drag is not None:
            self.drag = None
            save_window_pos(POSITION, self)

    def shutdown(self):
        self.tray.hide()
        QMetaObject.invokeMethod(self.worker, "stop", Qt.ConnectionType.BlockingQueuedConnection)
        self.thread_poll.quit()
        self.thread_poll.wait()
