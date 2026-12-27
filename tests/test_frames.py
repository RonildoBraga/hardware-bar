import unittest

from deck.frames import Frames
from deck.game_worker import frame_profile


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
        data = self.frames.snapshot(1)
        self.assertEqual(data["fps"], 100)
        self.assertEqual(data["frame"], 10)
        self.assertIsNone(data["low"])
        self.assertEqual(data["trace"][-1], 10)
        self.assertIsNone(data["trace"][0])

    def test_low_fps_needs_enough_frames_and_preserves_spikes(self):
        self.send(10, 999)
        self.assertIsNone(self.frames.snapshot(10)["pointLow"])
        self.send(10040, 1, 50)
        data = self.frames.snapshot(10.1)
        self.assertEqual(data["avg"], 100)
        self.assertEqual(data["low"], round(1000 / 14))
        self.assertEqual(data["pointLow"], 20)
        self.assertEqual(data["worst"], 50)
        self.assertEqual(data["trace"][-1], 50)
        self.assertEqual(data["spikes"], 1)

    def test_fps_chart_uses_one_second_bins_and_leaves_gaps(self):
        self.send(100, 10)
        self.send(3000, 25, 20)
        data = self.frames.snapshot(3.3)
        self.assertEqual(len(data["history"]), 60)
        self.assertEqual(data["history"][-4:], [100, None, None, 50])
        self.assertEqual(data["history"], self.frames.snapshot(3.4)["history"])
        self.frames.reset(3.5)
        self.send(4000, 10)
        self.assertEqual(self.frames.snapshot(4.2)["history"], [None]*59 + [100])

    def test_stale_or_changed_foreground_clears_data(self):
        self.send(0, 100)
        self.assertTrue(self.frames.snapshot(1))
        self.frames.focus(None, 1)
        self.send(1000, 100)
        self.assertFalse(self.frames.snapshot(2))
        self.frames.focus(12, 2)
        self.send(1000, 100)
        self.assertFalse(self.frames.snapshot(2))
        self.send(2000, 100)
        self.assertTrue(self.frames.snapshot(3))
        self.assertFalse(self.frames.snapshot(6))

    def test_sixty_second_window_and_low_capped_frame_rate(self):
        self.send(0, 100, 200)
        self.send(1000, 6001, 33.33)
        data = self.frames.snapshot(61)
        self.assertEqual(data["low"], 30)
        self.assertEqual(data["spikes"], 0)
        self.assertEqual(data["worst"], 33.3)

    def test_simulator_target_follows_focus_not_display_frequency(self):
        for stem in ("FlightSimulator2024", "flightsimulator", "FLIGHTSIMULATOR2024"):
            self.assertEqual(frame_profile(stem, 120), (60, True))
        self.assertEqual(frame_profile("FlightSimulatorLauncher", 144), (144, False))
        self.assertEqual(frame_profile("", 0), (120, False))

    def test_uncapped_intro_to_stable_60_fps_does_not_produce_false_hitches(self):
        data = [2] * 5000 + [16.667] * 1800
        snap = self.replay(data)
        self.assertEqual(snap["fps"], 60)
        self.assertEqual(snap["spikes"], 0)
        self.assertFalse(any(snap["markers"]))

    def replay(self, intervals):
        ticks = 0
        for ms in intervals:
            ticks += ms
            self.frames.feed(f"12,abc,{round(ticks)},{ms},0,0\n".encode())
        return self.frames.snapshot(ticks / 1000, simulator=True)

    def test_hitches_use_local_cadence_and_group_adjacent_pauses(self):
        snap = self.replay([20]*20 + [49, 68, 109] + [20]*20 + [130] + [20]*10)
        self.assertEqual(snap["spikes"], 2)
        self.assertEqual(sum(snap["markers"]), 2)
        self.assertEqual(snap["worst"], 130)
        for marker, peak in zip(snap["markers"], snap["trace"]):
            if marker:
                self.assertGreaterEqual(peak, 50)

    def test_stable_slow_loading_has_an_fps_reading_and_no_hitches(self):
        snap = self.replay([357]*24)
        self.assertEqual(snap["fps"], 3)
        self.assertEqual(snap["spikes"], 0)
        self.assertFalse(self.frames.snapshot(8.57))

    def test_reset_drops_old_frames_and_intervals_crossing_reset(self):
        self.replay([10]*1000 + [100])
        self.frames.reset(10.2)
        self.assertEqual(self.frames.snapshot(10.2), {})
        self.frames.feed(b"12,abc,10199,99,0,0\n12,abc,10300,200,0,0\n")
        self.send(10310, 12)
        snap = self.frames.snapshot(10.43)
        self.assertEqual(snap["worst"], 10)
        self.assertEqual(snap["avg"], 100)
        self.assertEqual(snap["spikes"], 0)
        self.assertIsNone(snap["low"])
        self.assertIsNone(snap["pointLow"])
        self.assertFalse(any(snap["markers"]))
