"""In-memory statistics for the foreground process's primary swap chain."""

from collections import deque
from itertools import islice
import math
from statistics import median
from typing import NamedTuple


class Frame(NamedTuple):
    stamp: float
    ms: float
    slow: bool
    hitch: bool


class Frames:
    def __init__(self, frequency):
        self.frequency = frequency
        self.partial = b""
        self.pid = None
        self.streams = {}

    def focus(self, pid, now):
        if self.pid != pid:
            self.pid = pid
            self.reset(now)

    def reset(self, now):
        self.streams.clear()
        self.since = now

    def feed(self, data):
        # FrameView may split a CSV record across pipe reads. Discard rows
        # from the compositor, other processes and pre-focus pipe backlog.
        *lines, self.partial = (self.partial + data).split(b"\n")
        if len(self.partial) > 1024:
            self.partial = b""
        if not self.pid:
            return
        prefix = str(self.pid).encode() + b","
        for line in lines:
            if not line.startswith(prefix):
                continue
            try:
                _, chain, ticks, interval, _ = line.split(b",", 4)
                stamp = int(ticks) / self.frequency
                ms = float(interval)
            except (ValueError, OverflowError):
                continue
            # An interval crossing the boundary still includes pre-reset time.
            if not (0.01 <= ms <= 5000 and stamp - ms / 1000 >= self.since):
                continue
            if chain not in self.streams:
                if len(self.streams) >= 32:
                    continue
                self.streams[chain] = deque(maxlen=65536)
            stream = self.streams[chain]
            if stream and stamp <= stream[-1].stamp:
                continue
            # Judge each pause once against its local cadence. A fast splash
            # screen must not turn a whole minute of 60 FPS into false hitches.
            slow = (ms >= 50 and len(stream) >= 5 and
                    ms > 2 * median(f.ms for f in islice(reversed(stream), 15)))
            stream.append(Frame(stamp, ms, slow, slow and not stream[-1].slow))

    def snapshot(self, now, *, simulator=False):
        best_count = 0
        best = None
        for chain, stream in list(self.streams.items()):
            if not -0.1 <= now - stream[-1].stamp <= 2.5:
                del self.streams[chain]
                continue
            end = stream[-1].stamp
            while stream[0].stamp < end - 60:
                stream.popleft()
            count = 0
            for entry in reversed(stream):
                if entry.stamp <= end - 1:
                    break
                count += 1
            if count > best_count:
                best, best_count = stream, count
        # The simulator can render only 2–3 FPS during a load. Keep the
        # stricter foreground check for unrelated apps with sporadic redraws.
        if best_count < 5 and not (simulator and best and len(best) >= 5):
            return {}

        end = best[-1].stamp
        times = [entry.ms for entry in best]
        frame = sum(times[-best_count:]) / best_count
        slowest = sorted(times, reverse=True)

        def low(divisor):
            if len(times) >= divisor:
                n = math.ceil(len(times) / divisor)
                return round(1000 * n / sum(slowest[:n]))

        # Compute FPS from the selected swap chain only. Bucket by the frame
        # timestamp, so repeated worker polls never duplicate a measurement.
        counts = [0] * 60
        elapsed = [0.0] * 60
        # Peak in each 100 ms bin preserves short hitches on the tiny display.
        trace = [None] * 240
        markers = [False] * 240
        for entry in reversed(best):
            age = end - entry.stamp
            second = 59 - int(age)
            if second < 0:
                break
            counts[second] += 1
            elapsed[second] += entry.ms
            i = 239 - int(age * 10)
            if i < 0:
                continue
            trace[i] = max(trace[i] or 0, round(entry.ms, 2))
            markers[i] |= entry.hitch
        history = [round(1000 * n / ms) if n else None for n, ms in zip(counts, elapsed)]
        return dict(fps=round(1000 / frame), frame=round(frame, 2), history=history,
                    avg=round(1000 * len(times) / sum(times)), low=low(100),
                    pointLow=low(1000), worst=round(slowest[0], 1),
                    spikes=sum(entry.hitch for entry in best), trace=trace, markers=markers)
