import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bar import deck


class DeckTests(unittest.TestCase):
    def test_login_launch_uses_background_bridge_and_reads_brightness(self):
        for handoff in (False, True):
            with patch("bar.deck.subprocess.Popen") as spawn:
                deck.start_at_login(handoff=handoff)
                bridge, brightness = spawn.call_args_list
                expected = ["node.exe", str(deck.ROOT / "main.js"), "--log"]
                self.assertEqual(bridge.args[0], expected + (["--handoff"] if handoff else []))
                self.assertEqual(bridge.kwargs["cwd"], deck.ROOT)
                self.assertEqual(brightness.args[0][1:], ["-m", "brightness.client", "--cmd", "status"])
                for call in (bridge, brightness):
                    self.assertEqual(call.kwargs["creationflags"], deck.subprocess.CREATE_NO_WINDOW)

    def test_login_does_not_toggle_an_existing_dashboard(self):
        from bar import main
        with (patch.object(main, "setup_logging", return_value=(None, None)),
              patch.object(main, "QApplication"),
              patch.object(main, "SingleInstance") as single,
              patch.object(main, "start_at_login") as start):
            single.return_value.signal_existing.return_value = True
            with patch.object(main.sys, "argv", ["bar", "--ct-startup", "--handoff"]):
                self.assertEqual(main.main(), 0)
            start.assert_called_once_with(handoff=True)
            single.return_value.signal_existing.assert_called_once_with(b"ping")
            with patch.object(main.sys, "argv", ["bar"]):
                self.assertEqual(main.main(), 0)
            single.return_value.signal_existing.assert_called_with(b"close")
            start.assert_called_once()

    def test_empty_profiles_do_not_query_foreground_window(self):
        with patch("bar.deck.psutil.Process") as process:
            self.assertEqual(deck.foreground_profile(set()), "")
            process.assert_not_called()

    def test_live_profile_reload_and_invalid_intermediate_file(self):
        with TemporaryDirectory() as folder, patch("bar.deck.foreground_profile", side_effect=sorted):
            path = Path(folder) / "config.local.json"
            profiles = deck.Profiles(path)
            path.write_text(json.dumps({"pages": [{"app": "Code.exe"}, {"app": ""}]}))
            self.assertEqual(profiles.current(), ["code.exe"])
            path.write_text("{")
            self.assertEqual(profiles.current(), ["code.exe"])
            path.write_text(json.dumps({"pages": [{"app": "Paint.exe"}]}))
            self.assertEqual(profiles.current(), ["paint.exe"])

    def test_connection_reports_active_page_and_expires(self):
        with TemporaryDirectory() as folder, patch("bar.deck.time.time", return_value=10):
            path = Path(folder) / "ct.json"
            with patch.object(deck, "STATUS", path):
                self.assertEqual(deck.connection(), (False, "Offline"))
                data = {"time": 9500, "state": "Connected", "page": "Hardware"}
                path.write_text(json.dumps(data))
                self.assertEqual(deck.connection(), (True, "Connected · Hardware"))
                path.write_text(json.dumps(dict(data, time=100)))
                self.assertEqual(deck.connection(), (False, "Offline"))
                path.write_text(json.dumps(dict(data, time=12000)))
                self.assertEqual(deck.connection(), (False, "Offline"))
