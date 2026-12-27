import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from _common import IS_WINDOWS
from bar import deck


class DeckTests(unittest.TestCase):
    @unittest.skipUnless(IS_WINDOWS, "Windows CT launcher")
    def test_login_launch_uses_background_bridge_and_reads_brightness(self):
        with patch("bar.deck.subprocess.Popen") as spawn:
            deck.start_at_login()
            bridge, brightness = spawn.call_args_list
            self.assertEqual(bridge.args[0], ["node.exe", str(deck.ROOT / "main.js"), "--log"])
            self.assertEqual(bridge.kwargs["cwd"], deck.ROOT)
            self.assertEqual(brightness.args[0][1:], ["-m", "brightness.client", "--cmd", "status"])
            for call in (bridge, brightness):
                self.assertEqual(call.kwargs["creationflags"], deck.subprocess.CREATE_NO_WINDOW)

    @unittest.skipUnless(IS_WINDOWS, "Windows sign-in task")
    def test_login_does_not_toggle_an_existing_dashboard(self):
        from bar import __main__, main
        with (patch.object(__main__, "setup_logging", return_value=(Mock(), None)),
              patch.object(main, "QApplication"),
              patch.object(main, "SingleInstance") as single,
              patch.object(deck, "start_at_login") as start):
            single.return_value.signal_existing.return_value = True
            with patch.object(main.sys, "argv", ["bar", "--ct-startup"]):
                self.assertEqual(__main__.launch(), 0)
            start.assert_called_once_with()
            single.return_value.signal_existing.assert_called_once_with(b"ping")
            with patch.object(main.sys, "argv", ["bar"]):
                self.assertEqual(__main__.launch(), 0)
            single.return_value.signal_existing.assert_called_with(b"close")
            start.assert_called_once()

    @unittest.skipIf(IS_WINDOWS, "POSIX launcher")
    def test_bridge_starts_detached_and_reports_missing_parts(self):
        with TemporaryDirectory() as folder, patch.object(deck, "ROOT", Path(folder)), \
                patch("bar.deck.shutil.which", return_value="/opt/homebrew/bin/node"), \
                patch("bar.deck.subprocess.Popen") as spawn:
            with self.assertRaisesRegex(OSError, "npm --prefix deck ci"):
                deck.set_running(True)
            spawn.assert_not_called()
            (Path(folder) / "node_modules").mkdir()
            deck.set_running(True)
            self.assertEqual(spawn.call_args.args[0],
                             ["/opt/homebrew/bin/node", str(Path(folder) / "main.js"), "--log"])
            self.assertTrue(spawn.call_args.kwargs["start_new_session"])

    @unittest.skipIf(IS_WINDOWS, "POSIX launcher")
    def test_node_is_found_without_a_login_shell_path(self):
        with TemporaryDirectory() as folder, patch("bar.deck.shutil.which", return_value=None), \
                patch("bar.deck.Path.home", return_value=Path(folder)):
            for version in ("v9.1.0", "v22.15.1"):
                path = Path(folder) / ".nvm/versions/node" / version / "bin/node"
                path.parent.mkdir(parents=True)
                path.touch()
            found = deck.node()
            self.assertTrue(found.endswith("v22.15.1/bin/node") or not found.startswith(folder))

    def test_empty_profiles_do_not_query_foreground_window(self):
        with patch("psutil.Process") as process:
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
