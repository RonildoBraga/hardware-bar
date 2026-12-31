import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QRect, QSize, QTimer
from PyQt6.QtWidgets import QApplication

from bar.charts import ChartWindow, METRICS, WINDOW_W, WINDOW_H, chart_position
from bar.model import Sample


class ChartTests(unittest.TestCase):
    def test_closing_a_chart_ends_its_process(self):
        app = QApplication.instance() or QApplication([])
        window = ChartWindow("cpu")
        # An offscreen window has no native Mac view to raise.
        with patch("bar.window.macwin"):
            window.show()
        QTimer.singleShot(0, window.close)
        QTimer.singleShot(5000, lambda: app.exit(1))
        self.assertEqual(app.exec(), 0)

    def test_vram_chart_reports_percentage_and_handles_missing_capacity(self):
        metric = METRICS["vram"]
        read = metric.series[0][2]
        sample = Sample(gpu_vram_used_gb=4.5, gpu_vram_total_gb=10)
        self.assertEqual(read(sample), 45)
        self.assertIn("45%", metric.header(sample))
        sample.gpu_vram_total_gb = 0
        self.assertIsNone(read(sample))
        self.assertEqual(metric.header(sample), "VRAM --")

    def test_grid_fits_work_area_and_does_not_overlap(self):
        for area in (QRect(-1920, 40, 1920, 1040), QRect(0, 0, 5120, 1392)):
            for count in range(1, len(METRICS) + 1):
                windows = []
                for i in range(count):
                    rect = QRect(chart_position(area, i, count), QSize(WINDOW_W, WINDOW_H))
                    self.assertTrue(area.contains(rect))
                    self.assertFalse(any(rect.intersects(other) for other in windows))
                    windows.append(rect)

    def test_only_valid_arrange_messages_can_move_a_chart(self):
        window = Mock()
        for message in ("", "arrange", "arrange -1 2", "arrange a b", "arrange 2 2", "arrange 1 99", "move 0 1"):
            ChartWindow.handle_message(window, message)
        window.move.assert_not_called()
