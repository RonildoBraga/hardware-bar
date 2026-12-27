"""Check platform selection and the data shared by the dashboard, CT and charts."""

from dataclasses import asdict
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from _common import IS_MACOS, IS_WINDOWS
from bar import __main__, charts, main, sensors
from bar.model import DISKS, Sample, _LhmReadings


class PlatformTests(unittest.TestCase):
    @unittest.skipUnless(IS_WINDOWS or IS_MACOS, "Desktop launchers")
    def test_direct_file_shortcuts_can_load_their_backends(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, TMP=folder, TEMP=folder, TMPDIR=folder, PYTHONUTF8="1")
            for module in ("audio", "brightness", "nightlight"):
                with self.subTest(module=module):
                    result = subprocess.run(
                        [sys.executable, "-B", str(root / module / "core.py"), "--help"],
                        cwd=folder, env=env, capture_output=True, encoding="utf8", timeout=30,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("Usage:", result.stdout)

    @unittest.skipUnless(IS_WINDOWS, "Windows dashboard")
    def test_windows_sign_in_keeps_dashboard_hidden_and_home_available(self):
        with (patch.object(sys, "argv", ["bar", "--ct-startup"]),
              patch.object(main, "QApplication") as app,
              patch.object(main, "SingleInstance") as single,
              patch.object(main, "PollWorker") as worker,
              patch("bar.dashboard.Dashboard") as dashboard):
            single.return_value.signal_existing.return_value = False
            main.main()
            dashboard.assert_called_once_with(worker.return_value, DISKS)
            dashboard.return_value.show.assert_not_called()
            app.return_value.setQuitOnLastWindowClosed.assert_called_once_with(False)
            single.return_value.become_primary.assert_called_once_with(
                dashboard.return_value.toggle, toggle_only=True)

    @unittest.skipUnless(IS_WINDOWS, "Windows sensors")
    def test_windows_storage_fallback_and_ct_sample(self):
        from bar import _win

        with (patch.object(_win, "CpuUtility") as cpu,
              patch.object(_win, "NvmeSensors") as nvme,
              patch.object(_win.pynvml, "nvmlInit", side_effect=_win.pynvml.NVMLError(9))):
            backend = sensors.make_backend()
        self.assertIsInstance(backend, _win.WindowsBackend)
        cpu.return_value.sample.return_value = 125.0
        nvme.assert_called_once_with({"CT1000P2SSD8": "P2", "CT2000T500SSD8": "T500"})
        nvme.return_value.sample.return_value = {"P2": (41, None), "T500": (None, 0)}
        nvme.return_value.numbers = {"P2": 0, "T500": 3}
        cached = _LhmReadings(cpu_temp_c=55, disks={
            (disk.lhm_model, disk.lhm_index): (30 + i, 10 + i)
            for i, disk in enumerate(DISKS)
        })
        live, fallback = Sample(), Sample()
        cached.disk_numbers = {(DISKS[2].lhm_model, 0): 2, (DISKS[3].lhm_model, 1): 1}
        cached.motherboard_fans = {2: 640, 6: 2399}
        cached.motherboard_fan_pcts = {2: 18, 6: 80}
        cached.gpu_fan_rpms = {1: 0, 2: 1234}
        cached.gpu_fan_pcts = {1: 0, 2: 48}
        with (patch.object(_win.requests, "get", side_effect=[Mock(), _win.requests.Timeout()]),
              patch.object(_win, "_parse_lhm", return_value=cached),
              patch.object(_win, "drive_letters", return_value={0:"C:",1:"D:",2:"F:",3:"G:"}) as lookup,
              patch.object(backend, "_maybe_start_lhm")):
            backend.populate(live)
            backend.populate(fallback)
            lookup.assert_called_once()
        self.assertFalse(live.lhm_cached)
        self.assertEqual(live.case_fans, [(2, 640)])
        self.assertEqual(live.case_fan_pcts, {2: 18})
        self.assertEqual((live.aio_rpm, live.aio_pct), (2399, 80))
        self.assertEqual(live.gpu_fan_rpms, {1: 0, 2: 1234})
        self.assertEqual(live.gpu_fan_pcts, {1: 0, 2: 48})
        self.assertTrue(fallback.lhm_cached)
        self.assertEqual(fallback.cpu_temp_c, 55)
        self.assertEqual(fallback.cpu_pct, 125)
        worker = main.PollWorker()
        worker._poller = Mock()
        worker._poller.sample.return_value = fallback
        with (patch.object(worker._profiles, "current", return_value="game.exe"),
              patch.object(main, "publish_sample") as publish):
            worker._poll()
        sample = charts._sample_from_json(asdict(publish.call_args.args[0]))
        self.assertEqual(sample.ct_profile, "game.exe")
        self.assertEqual([d.drive_letter for d in sample.disks], ["C:", "G:", "F:", "D:"])
        self.assertTrue(sample.lhm_cached)
        self.assertEqual([(d.label, d.temp_c, d.activity_pct) for d in sample.disks],
                         [("P2", 41, 10), ("T500", 31, 0), ("BX500-1", 32, 12), ("BX500-2", 33, 13)])
        self.assertEqual([name for name, _, _ in charts.METRICS["disk"].series],
                         ["P2", "T500", "BX500-1", "BX500-2"])
        self.assertEqual(charts.METRICS["cpu"].y_range, (0, 200))

    @unittest.skipUnless(IS_MACOS, "Apple Silicon bar")
    def test_mac_opens_floating_bar_without_windows_startup(self):
        with (patch.object(sys, "argv", ["bar", "--ct-startup"]),
              patch.object(__main__, "setup_logging", return_value=(Mock(), None)),
              patch.object(main, "QApplication"),
              patch.object(main, "SingleInstance") as single,
              patch("bar.deck.start_at_login") as start,
              patch("bar.macwin.accessory_mode") as accessory,
              patch("bar.macwin.float_on_all_spaces") as floating,
              patch.object(main, "Bar") as bar):
            single.return_value.signal_existing.return_value = False
            __main__.launch()
            start.assert_not_called()
            accessory.assert_called_once()
            bar.return_value.show.assert_called_once()
            floating.assert_called_once_with(bar.return_value)
            self.assertIsNone(main.PollWorker()._profiles)

    @unittest.skipUnless(IS_MACOS, "Native Mac object bridge")
    def test_mac_window_bridge_wraps_native_object_pointer(self):
        import objc
        from Foundation import NSObject
        from bar.macwin import float_on_all_spaces

        class HardwareBarTestView(NSObject):
            def window(self):
                return self

            def setLevel_(self, level):
                self.level = level

            def setCollectionBehavior_(self, flags):
                self.flags = flags

        view = HardwareBarTestView.alloc().init()
        widget = Mock()
        widget.winId.return_value = objc.pyobjc_id(view)
        self.assertTrue(float_on_all_spaces(widget))
        self.assertEqual(view.level, 25)
        self.assertTrue(view.flags & 1)

    @unittest.skipUnless(IS_MACOS, "Apple Silicon sensors")
    def test_mac_without_power_daemon_keeps_thermal_readings(self):
        from bar import _mac

        with (patch.object(_mac, "_make_thermal_reader") as thermal,
              patch.object(_mac, "_make_fan_reader", return_value=None)):
            backend = sensors.make_backend()
        self.assertIsInstance(backend, _mac.MacBackend)
        thermal.return_value.read.return_value = {"cpu_temp_c": 55, "ssd_temp_c": 36}
        sample = Sample()
        with patch.object(backend, "_read_pm", return_value=None):
            backend.populate(sample)
        self.assertEqual(sample.cpu_temp_c, 55)
        self.assertIsNone(sample.gpu_pct)
        self.assertNotIn("GPU", main.render(sample))
        self.assertEqual(charts.METRICS["cpu"].y_range, (0, 100))
        self.assertNotIn("gpu-temp", charts.METRICS)
        self.assertNotIn("disk", charts.METRICS)
        self.assertEqual(charts.METRICS["disk-temps"].series[0][2](sample), 36)
