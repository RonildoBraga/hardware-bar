"""Check the login item the macOS installer writes, using a throwaway home folder."""

import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/install/install-bar-autostart.sh"


@unittest.skipUnless(os.name == "posix" and os.geteuid() != 0, "Unix installer, not run as root")
class MacAutostartTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.home = base / "home"
        self.root = base / "Tools & bars"
        self.script = self.root / "scripts/install" / SCRIPT.name
        self.script.parent.mkdir(parents=True)
        shutil.copy(SCRIPT, self.script)
        self.python = self.root / ".venv/bin/python"
        self.plist = self.home / "Library/LaunchAgents/com.ronildo.hardware-bar.bar.plist"

    def run_script(self, *args):
        return subprocess.run(
            ["/bin/bash", str(self.script), *args], env=dict(os.environ, HOME=str(self.home)),
            capture_output=True, encoding="utf8", timeout=30,
        )

    def test_install_then_uninstall(self):
        self.python.parent.mkdir(parents=True)
        self.python.symlink_to(sys.executable)
        for _ in range(2):  # a second install replaces the first
            result = self.run_script()
            self.assertEqual(result.returncode, 0, result.stderr)
        agent = plistlib.loads(self.plist.read_bytes())
        self.assertEqual(agent["ProgramArguments"], [str(self.python), "-m", "bar"])
        self.assertEqual(agent["WorkingDirectory"], str(self.root))
        self.assertTrue(agent["RunAtLoad"])
        self.assertNotIn("KeepAlive", agent)  # Exit must stay closed
        for _ in range(2):  # removing a missing item is fine
            self.assertEqual(self.run_script("--uninstall").returncode, 0)
            self.assertFalse(self.plist.exists())

    def test_ct_login_options_replace_each_other_and_preserve_default(self):
        self.python.parent.mkdir(parents=True)
        self.python.symlink_to(sys.executable)
        for args in (("--ct",), ("--ct-startup",), ()):
            result = self.run_script(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            agent = plistlib.loads(self.plist.read_bytes())
            self.assertEqual(agent["ProgramArguments"], [str(self.python), "-m", "bar", *args])
        installed = self.plist.read_bytes()
        for args in (("--ct", "--uninstall"), ("--unknown",)):
            self.assertEqual(self.run_script(*args).returncode, 2)
            self.assertEqual(self.plist.read_bytes(), installed)

    def test_missing_environment_installs_nothing(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Python not found", result.stderr)
        self.assertFalse(self.plist.exists())


if __name__ == "__main__":
    unittest.main()
