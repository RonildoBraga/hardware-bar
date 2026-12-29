"""Tests for the powermetrics plist parsing in macos/powermetrics_daemon.py.

powermetrics needs root, so the daemon can't be exercised end-to-end in CI;
these pin the mW->W conversion and the GPU active-residency math against
synthetic plist dicts shaped like Apple Silicon powermetrics output.
"""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from macos import powermetrics_daemon
from macos.powermetrics_daemon import parse_sample


class ParseSampleTests(unittest.TestCase):
    def test_cpu_and_gpu_power_mw_to_w(self):
        pl = {
            "processor": {"cpu_power": 8000.0, "gpu_power": 1500.0},
            "gpu": {"idle_ratio": 0.85},
        }
        out = parse_sample(pl)
        self.assertEqual(out["cpu_power_w"], 8.0)
        self.assertEqual(out["gpu_power_w"], 1.5)

    def test_gpu_pct_from_idle_ratio(self):
        out = parse_sample({"gpu": {"idle_ratio": 0.85}})
        self.assertEqual(out["gpu_pct"], 15.0)

    def test_gpu_pct_prefers_active_ratio(self):
        out = parse_sample({"gpu": {"active_ratio": 0.40, "idle_ratio": 0.85}})
        self.assertEqual(out["gpu_pct"], 40.0)

    def test_gpu_power_under_gpu_dict(self):
        out = parse_sample({"gpu": {"gpu_power": 2200.0}})
        self.assertEqual(out["gpu_power_w"], 2.2)

    def test_missing_fields_are_omitted(self):
        self.assertEqual(parse_sample({}), {})
        out = parse_sample({"processor": {"cpu_power": 5000.0}})
        self.assertEqual(out, {"cpu_power_w": 5.0})

    def test_clocks_use_fastest_cluster_and_either_unit(self):
        out = parse_sample({"processor": {"clusters": [{"freq_hz": 1.2e9}, {"freq_hz": 4.056e9}]},
                            "gpu": {"freq_hz": 338.0}})
        self.assertEqual((out["cpu_clock_ghz"], out["gpu_clock_ghz"]), (4.06, 0.34))

    def test_case_insensitive_keys(self):
        out = parse_sample({"processor": {"CPU_Power": 3000.0}})
        self.assertEqual(out["cpu_power_w"], 3.0)


class WriteTests(unittest.TestCase):
    """_write runs as root in world-writable /tmp, so planted paths must not be followed."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / "sample.json"
        patcher = mock.patch.object(powermetrics_daemon, "OUT_FILE", str(self.out))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _plant_symlinks(self) -> Path:
        victim = self.dir / "victim"
        victim.write_text("untouched")
        (self.dir / "sample.json.tmp").symlink_to(victim)
        self.out.symlink_to(victim)
        return victim

    def test_writes_json(self):
        powermetrics_daemon._write({"gpu_pct": 12.5})
        self.assertEqual(json.loads(self.out.read_text())["gpu_pct"], 12.5)

    @unittest.skipUnless(os.name == "posix", "Unix file mode")
    def test_sample_is_world_readable(self):
        powermetrics_daemon._write({"gpu_pct": 12.5})
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o644)

    @unittest.skipUnless(os.name == "posix", "Unix daemon symlink handling")
    def test_does_not_follow_planted_symlinks(self):
        victim = self._plant_symlinks()
        powermetrics_daemon._write({"gpu_pct": 12.5})
        self.assertEqual(victim.read_text(), "untouched")
        self.assertFalse(self.out.is_symlink())
        self.assertEqual(json.loads(self.out.read_text())["gpu_pct"], 12.5)

    def test_failed_write_leaves_no_temp_file(self):
        with mock.patch.object(os, "replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                powermetrics_daemon._write({"gpu_pct": 12.5})
        self.assertEqual(list(self.dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
