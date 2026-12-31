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

        with (patch.object(_win, "CpuCounters") as cpu,
              patch.object(_win, "NvmeSensors") as nvme,
              patch.object(_win.pynvml, "nvmlInit", side_effect=_win.pynvml.NVMLError(9))):
            backend = sensors.make_backend()
        self.assertIsInstance(backend, _win.WindowsBackend)
        cpu.return_value.sample.return_value = (35.0, 4.3)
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
        self.assertEqual((fallback.cpu_pct, fallback.cpu_clock_ghz), (35, 4.3))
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
        self.assertEqual(charts.METRICS["cpu"].y_range, (0, 100))

    @unittest.skipUnless(IS_WINDOWS, "Windows sensors")
    def test_cpu_load_prefers_hypervisor_and_clock_includes_turbo(self):
        from bar import _win
        from deck.game_worker import core_load

        counters = _win.CpuCounters()
        with patch.object(counters, "_counters") as pdh:
            pdh.read.return_value = [43.0, 25.0, 2100.0, 205.0]
            busy, clock = counters.sample()
            self.assertEqual(busy, 43)
            self.assertAlmostEqual(clock, 4.305)
            pdh.read.return_value = [None, 25.0, None, 205.0]
            self.assertEqual(counters.sample(), (25, None))
            pdh.read.return_value = [None] * 4
            self.assertEqual(counters.sample(), (None, None))

        with patch("deck.game_worker.psutil.cpu_percent", return_value=[10, 20, 30]):
            pdh = Mock()
            pdh.read.return_value = [40.0, 60.0, 101.0]
            self.assertEqual(core_load([[0, 1], [2]], pdh), [50, 100])
            pdh.read.return_value = [40.0, None, 90.0]
            self.assertEqual(core_load([[0, 1], [2]], pdh), [15, 30])

    @unittest.skipUnless(IS_WINDOWS, "Windows sensors")
    def test_missing_counters_read_as_none(self):
        from bar._pdh import Counters

        self.assertEqual(Counters([r"\No Such Object(_Total)\% Load"]).read(), [None])

    @unittest.skipUnless(IS_MACOS, "Mac dashboard")
    def test_mac_opens_dashboard_and_keeps_classic_bar(self):
        def launch(*args):
            with (patch.object(sys, "argv", ["bar", *args]),
                  patch.object(main, "QApplication"),
                  patch.object(main, "SingleInstance") as single,
                  patch.object(main, "PollWorker") as worker,
                  patch.object(main, "local_disks") as disks,
                  patch.object(main, "_start_brightness") as brightness,
                  patch("bar.macwin.accessory_mode") as accessory,
                  patch("bar.macwin.float_on_all_spaces") as floating,
                  patch.object(main, "Bar") as bar,
                  patch("bar.dashboard.Dashboard") as dashboard):
                single.return_value.signal_existing.return_value = False
                main.main()
                accessory.assert_called_once()
                if "--classic" in args:
                    dashboard.assert_not_called()
                    bar.return_value.show.assert_called_once()
                    floating.assert_called_once_with(bar.return_value)
                    return
                bar.assert_not_called()
                dashboard.assert_called_once_with(worker.return_value, disks.return_value)
                single.return_value.become_primary.assert_called_once_with(
                    dashboard.return_value.toggle, toggle_only=True)
                hidden = "--ct-startup" in args
                self.assertEqual(dashboard.return_value.show.called, not hidden)
                self.assertEqual(brightness.called, not hidden and "--ct" not in args)

        for args in ((), ("--ct",), ("--ct-startup",), ("--classic",)):
            with self.subTest(args=args):
                launch(*args)

    @unittest.skipUnless(IS_MACOS, "Mac bridge launch")
    def test_mac_starts_the_ct_bridge_only_when_asked(self):
        for args, calls in ((["bar"], 0), (["bar", "--ct-startup"], 1), (["bar", "--ct"], 1)):
            with (self.subTest(args=args), patch.object(sys, "argv", args),
                  patch.object(__main__, "setup_logging", return_value=(Mock(), None)),
                  patch.object(main, "main", return_value=0),
                  patch("bar.deck.start_at_login") as start):
                self.assertEqual(__main__.launch(), 0)
                self.assertEqual(start.call_count, calls)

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
              patch.object(_mac, "_make_gpu_temp_reader") as gpu_temp,
              patch.object(_mac, "_make_fan_reader") as fans):
            backend = sensors.make_backend()
        self.assertIsInstance(backend, _mac.MacBackend)
        thermal.return_value.read.return_value = {"cpu_temp_c": 55, "ssd_temp_c": 36}
        gpu_temp.return_value.read.return_value = 50.4
        fans.return_value.read_rpms.return_value = [1500, 0]
        fans.return_value.percent.side_effect = [25, None]
        gpu = {"PerformanceStatistics": {"Device Utilization %": 13,
                                         "In use system memory": 2 * 1024**3}}
        sample = Sample()
        busy = [{"disk0": Mock(read_time=100, write_time=0)},
                {"disk0": Mock(read_time=300, write_time=50)}]
        with (patch.object(backend, "_read_pm", return_value=None),
              patch.object(_mac, "_ioreg", return_value=[gpu]),
              patch.object(_mac.psutil, "disk_io_counters", side_effect=busy),
              patch.object(_mac.time, "monotonic", side_effect=[10, 11])):
            backend.populate(Sample())
            fans.return_value.percent.side_effect = [25, None]
            backend.populate(sample)
        self.assertEqual(sample.cpu_temp_c, 55)
        self.assertEqual((sample.gpu_pct, sample.gpu_temp_c, sample.gpu_vram_used_gb), (13, 50.4, 2))
        self.assertEqual(sample.case_fan_pcts, {0: 25})
        self.assertAlmostEqual(sample.disks[0].activity_pct, 25)
        self.assertIsNone(sample.cpu_power_w)
        self.assertEqual(charts.METRICS["cpu"].y_range, (0, 100))
        self.assertAlmostEqual(charts.METRICS["disk"].series[0][2](sample), 25)
        self.assertEqual(charts.METRICS["disk-temps"].series[0][2](sample), 36)
