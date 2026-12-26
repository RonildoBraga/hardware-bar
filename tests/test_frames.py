import unittest

from deck.frames import Frames


class FrameTests(unittest.TestCase):
    def setUp(self):
        self.frames = Frames(1000)
        self.frames.focus(12, 0)

    def send(self, start, count, duration=10, chain="abc", pid=12):
        self.frames.feed("".join(
            f"{pid},{chain},{start + i * 10},{duration},0,0\r\n"
            for i in range(count)).encode())

    def test_split_records_filter_other_processes_and_chains(self):
        self.frames.feed(b"ProcessId,SwapChainAddress,QpcTime,MsBetweenPresents\r\n")
        self.send(0, 90)
        self.send(0, 100, 5, pid=123)
        self.send(0, 50, 50, chain="def")
        self.frames.feed(b"12,abc,900,1")
        self.frames.feed(b"0,0,0\r\n12,abc,910,nan,0,0\n12,abc,X,10,0,0\n12,abc,920,0,0,0\n")
        data = self.frames.snapshot(1, 120)
        self.assertEqual(data["fps"], 100)
        self.assertEqual(data["frame"], 10)
        self.assertIsNone(data["low"])
        self.assertEqual(data["trace"][-1], 10)
        self.assertIsNone(data["trace"][0])

    def test_low_fps_needs_enough_frames_and_preserves_spikes(self):
        self.send(0, 999)
        self.assertIsNone(self.frames.snapshot(10, 120)["pointLow"])
        self.send(10030, 1, 50)
        data = self.frames.snapshot(10.1, 120)
        self.assertEqual(data["avg"], 100)
        self.assertEqual(data["low"], round(1000 / 14))
        self.assertEqual(data["pointLow"], 20)
        self.assertEqual(data["worst"], 50)
        self.assertEqual(data["trace"][-1], 50)
        self.assertEqual(data["spikes"], 1)

    def test_stale_or_changed_foreground_clears_data(self):
        self.send(0, 100)
        self.assertTrue(self.frames.snapshot(1, 120))
        self.frames.focus(None, 1)
        self.send(1000, 100)
        self.assertFalse(self.frames.snapshot(2, 120))
        self.frames.focus(12, 2)
        self.send(1000, 100)
        self.assertFalse(self.frames.snapshot(2, 120))
        self.send(2000, 100)
        self.assertTrue(self.frames.snapshot(3, 120))
        self.assertFalse(self.frames.snapshot(6, 120))

    def test_sixty_second_window_and_low_capped_frame_rate(self):
        self.send(0, 100, 200)
        self.send(1000, 6001, 33.33)
        data = self.frames.snapshot(61, 120)
        self.assertEqual(data["low"], 30)
        self.assertEqual(data["spikes"], 0)
        self.assertEqual(data["worst"], 33.3)
