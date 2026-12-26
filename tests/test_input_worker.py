"""Test the Windows bridge without sending input to the foreground window."""
import ctypes
import time
import unittest
from unittest.mock import patch

from _common import IS_WINDOWS

if IS_WINDOWS:
    from deck import input_worker as worker


@unittest.skipUnless(IS_WINDOWS, "Requires Windows native APIs")
class InputTests(unittest.TestCase):
    def test_windows_abi_and_key_release_order(self):
        self.assertEqual(ctypes.sizeof(worker.Input), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
        for action, names in worker.SHORTCUTS.items():
            batch = [msg.data.keyboard for msg in worker.events(action)]
            down, up = batch[:len(names)], batch[len(names):]
            self.assertTrue(all(not (e.flags & 2) for e in down))
            self.assertTrue(all(e.flags & 2 for e in up))
            self.assertEqual([e.vk for e in down], [e.vk for e in reversed(up)])

    def test_shortcuts_are_dispatched_in_one_batch(self):
        with patch.object(worker, "user") as fake:
            fake.GetAsyncKeyState.return_value = 0
            fake.SendInput.return_value = 6
            self.assertTrue(worker.shortcut("prev-tab"))
            self.assertEqual(fake.SendInput.call_count, 1)
            self.assertEqual([i.data.keyboard.vk for i in fake.SendInput.call_args.args[1]],
                             [17, 16, 9, 9, 16, 17])

    def test_stale_unknown_and_modified_input_does_nothing(self):
        with patch.object(worker, "user") as fake:
            fake.GetAsyncKeyState.return_value = 0x8000
            now = time.time() * 1000
            self.assertFalse(worker.dispatch(dict(at=now, args=["shortcut", "enter"])))
            self.assertFalse(worker.dispatch(dict(at=now, args=["shortcut", "other"])))
            self.assertFalse(worker.dispatch(dict(at=now, args=["scroll", "-1"])))
            fake.GetAsyncKeyState.return_value = 0
            self.assertFalse(worker.dispatch(dict(at=now, args=["scroll", "0"])))
            self.assertFalse(worker.dispatch(dict(at=now - 5000, args=["scroll", "1"])))
            self.assertFalse(worker.dispatch(dict(at=now - 5000, args=["shortcut", "paste"])))
            fake.SendInput.assert_not_called()

    def test_scroll_sends_bounded_signed_wheel_events(self):
        with patch.object(worker, "user") as fake:
            fake.GetAsyncKeyState.return_value = 0
            fake.SendInput.return_value = 1
            for ticks, delta in [("1", 120), ("-2", -240), ("90", 600)]:
                self.assertTrue(worker.dispatch(dict(at=time.time()*1000, args=["scroll", ticks])))
                count, ptr, size = fake.SendInput.call_args.args
                msg = ctypes.cast(ptr, ctypes.POINTER(worker.Input)).contents
                self.assertEqual((count, size, msg.type), (1, ctypes.sizeof(worker.Input), 0))
                self.assertEqual(msg.data.mouse.flags, 0x0800)
                self.assertEqual(ctypes.c_int32(msg.data.mouse.data).value, delta)

    def test_audio_delta_is_bounded(self):
        with patch("audio.set_volume_delta", return_value=20) as adjust:
            self.assertTrue(worker.dispatch(dict(at=time.time()*1000, args=["audio","--vol","1000"])))
            adjust.assert_called_once_with(10)
