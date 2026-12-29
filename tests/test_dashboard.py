"""Dashboard regressions without touching any real devices or tray settings."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PyQt6.QtWidgets import QApplication, QWidget

from _common import load_window_pos
from bar.dashboard import History, glyph_icon, value, memory


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_zero_is_distinct_from_missing(self):
        self.assertEqual(value(0, "%"), "0%")
        self.assertEqual(value(None, "%"), "—")
        self.assertEqual(memory(0, 10), "0.0 / 10.0 GB")
        self.assertEqual(memory(None, 10), "—")

    def test_drawn_header_symbols_differ(self):
        images = [glyph_icon(name, "#FFFFFF").pixmap(16, 16).toImage()
                  for name in ("pin", "more", "close")]
        for i, image in enumerate(images):
            self.assertNotIn(image, images[:i])

    def test_graph_expires_by_time_and_preserves_gaps(self):
        chart = History()
        chart.add(1, 10, 20)
        chart.add(30, None, 0)
        chart.add(62, 12, 34)
        self.assertEqual(list(chart.points), [(30, (None, 0)), (62, (12, 34))])

    def test_offscreen_window_returns_to_fallback(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "pos.json"
            path.write_text('{"x": -999999, "y": -999999}')
            window = QWidget()
            load_window_pos(path, window, (40, 50))
            self.assertEqual((window.x(), window.y()), (40, 50))

    def test_on_screen_position_is_preserved(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "pos.json"
            area = self.app.primaryScreen().availableGeometry()
            x, y = area.left() + 12, area.top() + 20
            path.write_text(f'{{"x": {x}, "y": {y}}}')
            window = QWidget()
            load_window_pos(path, window, (-500, -500))
            self.assertEqual((window.x(), window.y()), (x, y))
