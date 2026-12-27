from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import _common


class PublishedSampleTests(unittest.TestCase):
    def test_only_current_objects_reach_chart_readers(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.json"
            with patch.object(_common, "SAMPLE_FILE", path):
                self.assertIsNone(_common.read_published_sample())
                _common.publish_sample({"cpu_pct": 0})
                self.assertEqual(_common.read_published_sample(), {"cpu_pct": 0})
                now = path.stat().st_mtime
                with patch.object(_common.time, "time", return_value=now - 0.001):
                    self.assertEqual(_common.read_published_sample(), {"cpu_pct": 0})
                for age in (-10, -0.017, _common.SAMPLE_STALE_S + 0.001):
                    with patch.object(_common.time, "time", return_value=now + age):
                        self.assertIsNone(_common.read_published_sample())
                for content in ("null", "[1]", "{"):
                    path.write_text(content, encoding="utf-8")
                    self.assertIsNone(_common.read_published_sample())
