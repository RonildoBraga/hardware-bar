"""Test the Mac CT workers against the real frameworks without posting input."""
import json
import queue
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from _common import IS_MACOS
from deck.tiling import Rect

if IS_MACOS:
    from ApplicationServices import AXValueCreate, AXValueGetValue, kAXValueCGPointType
    from Quartz import (
        CGEventGetFlags, CGEventGetIntegerValueField, CGPoint, kCGKeyboardEventKeycode,
        kCGScrollWheelEventDeltaAxis1,
    )
    from deck import mac_input as worker, mac_windows as windows


@unittest.skipUnless(IS_MACOS, "Requires macOS frameworks")
class InputTests(unittest.TestCase):
    def setUp(self):
        self.posted = []
        for target, name, value in [
            (worker, "CGEventPost", lambda _, event: self.posted.append(event)),
            (worker, "permission", lambda: None), (worker, "modifier_held", lambda: False),
        ]:
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def send(self, *args, age=0):
        return worker.dispatch(dict(at=time.time() * 1000 - age, args=list(args)))

    def test_every_shortcut_resolves_to_a_key_or_known_action(self):
        for name, keys in worker.SHORTCUTS.items():
            if keys.startswith("@"):
                self.assertTrue(keys in worker.OPEN or keys in worker.DOCK or keys in worker.SNAP
                                or keys in worker.MEDIA or keys == "@clipboard", name)
            else:
                self.assertIsInstance(worker.chord(keys)[0], int, name)

    def test_shortcut_posts_one_press_and_release_with_its_modifiers(self):
        self.assertTrue(self.send("shortcut", "copy"))
        self.assertEqual(len(self.posted), 2)
        for event in self.posted:
            self.assertEqual(CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode),
                             worker.key_code("C"))
            self.assertTrue(CGEventGetFlags(event) & worker.MODIFIERS["CMD"])
            self.assertFalse(CGEventGetFlags(event) & worker.MODIFIERS["SHIFT"])

    def test_media_keys_and_bounded_scrolling(self):
        self.assertTrue(self.send("shortcut", "play"))
        self.assertEqual(len(self.posted), 2)
        self.posted.clear()
        for ticks, lines in [("1", 3), ("-2", -6), ("90", 15)]:
            self.assertTrue(self.send("scroll", ticks))
            self.assertEqual(CGEventGetIntegerValueField(
                self.posted.pop(), kCGScrollWheelEventDeltaAxis1), lines)

    def test_stale_unknown_and_modified_input_does_nothing(self):
        self.assertFalse(self.send("shortcut", "paste", age=5000))
        self.assertFalse(self.send("shortcut", "other"))
        self.assertFalse(self.send("scroll", "0"))
        with patch.object(worker, "modifier_held", return_value=True):
            self.assertFalse(self.send("shortcut", "enter"))
            self.assertFalse(self.send("scroll", "1"))
        self.assertEqual(self.posted, [])

    def test_queued_volume_turns_are_added_without_reordering_other_input(self):
        pending = queue.Queue()
        mute = dict(at=4, args=["audio", "--mute"])
        for message in (dict(at=2, args=["audio", "--vol", "4"]), dict(at=3, args=["audio", "--vol", "-2"]), mute):
            pending.put(message)
        merged, held = worker.merge(dict(at=1, args=["audio", "--vol", "2"]), pending)
        self.assertEqual(merged, dict(at=3, args=["audio", "--vol", "4"]))
        self.assertEqual(held, (mute,))

    def test_worker_process_answers_and_exits_with_its_pipe(self):
        lines = [json.dumps(dict(at=0, args=["scroll", "1"])), "{", json.dumps(dict(at=0, args=["none"]))]
        result = subprocess.run([sys.executable, "-u", "-m", "deck.mac_input"], text=True,
                                input="\n".join(lines) + "\n", capture_output=True, timeout=30)
        self.assertEqual((result.stdout.split(), result.returncode), (["skipped"] * 2, 0), result.stderr)


@unittest.skipUnless(IS_MACOS, "Requires macOS frameworks")
class WindowTests(unittest.TestCase):
    def test_private_calls_and_geometry_bridge_exist(self):
        self.assertIn("_AXUIElementGetWindow", windows._private)
        self.assertIn("CoreDockSendNotification", worker._dock)
        point = AXValueCreate(kAXValueCGPointType, CGPoint(12, 34))
        ok, value = AXValueGetValue(point, kAXValueCGPointType, None)
        self.assertTrue(ok)
        self.assertEqual((value.x, value.y), (12, 34))
        self.assertIsInstance(windows.trusted(), bool)

    def test_work_area_sits_inside_its_display_below_the_menu_bar(self):
        for display, bounds in windows.displays().items():
            area = windows.work_area(display)
            self.assertTrue(bounds.x <= area.x and bounds.y <= area.y)
            self.assertLessEqual(area.x + area.w, bounds.x + bounds.w)
            self.assertLessEqual(area.y + area.h, bounds.y + bounds.h)
        list(windows.on_screen())

    def test_real_window_can_be_read_moved_and_restored(self):
        if not windows.trusted():
            self.skipTest("Accessibility is not granted")
        subprocess.run(["open", "-b", "com.apple.TextEdit", "/etc/hosts"], check=True)
        self.addCleanup(subprocess.run, ["pkill", "-x", "TextEdit"])
        window = None
        for _ in range(60):
            window = windows.focused()
            if window and windows.eligible(window[1]):
                break
            time.sleep(.25)
        else:
            self.skipTest("No desktop session")
        desktop = windows.Desktop()
        area, found, front = desktop.scan()
        self.assertIn(window[0], found)
        self.assertEqual(front, window[0])
        original = desktop.capture(front)
        target = Rect(area.x + 40, area.y + 40, 700, 500)
        self.assertEqual(desktop.place(front, target), target)
        self.assertTrue(desktop.activate(front))
        self.assertTrue(desktop.restore(front, original))
        self.assertEqual(desktop.rect(front), original)

    def test_snap_uses_the_work_area_and_restore_returns_to_the_first_frame(self):
        area, start = Rect(0, 25, 1001, 700), Rect(50, 60, 300, 200)
        moves = []
        with (patch.object(windows, "focused", return_value=((7, 8), "window")),
              patch.object(windows, "eligible", return_value=True),
              patch.object(windows, "frame", return_value=start),
              patch.object(windows, "display_of", return_value=1),
              patch.object(windows, "work_area", return_value=area),
              patch.object(windows, "put", return_value=True) as put,
              patch.object(windows, "move", side_effect=lambda e, p, r: moves.append(r) or True)):
            snapper = windows.Snapper()
            for action in ("snap-left", "snap-right", "maximize", "restore"):
                self.assertTrue(snapper.run(action))
            self.assertEqual(moves, [Rect(0, 25, 500, 700), Rect(500, 25, 501, 700), area, start])
            put.assert_not_called()
            self.assertTrue(snapper.run("restore"))
            put.assert_called_once_with("window", "AXMinimized", True)


if __name__ == "__main__":
    unittest.main()
