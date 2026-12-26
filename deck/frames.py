"""In-memory statistics for the foreground process's primary swap chain."""

from collections import deque
import math


class Frames:
    def __init__(self, frequency):
        self.frequency = frequency
        self.partial = b""
        self.pid = None
        self.streams = {}

    def focus(self, pid, now):
        if self.pid != pid:
            self.streams.clear()
            self.pid = pid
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
            if not (0.01 <= ms <= 5000 and stamp >= self.since):
                continue
            if chain not in self.streams:
                if len(self.streams) >= 32:
                    continue
                self.streams[chain] = deque(maxlen=65536)
            stream = self.streams[chain]
            if stream and stamp <= stream[-1][0]:
                continue
            stream.append((stamp, ms))

    def snapshot(self, now, target):
        best_count = 0
        best = None
        for chain, stream in list(self.streams.items()):
            if not -0.1 <= now - stream[-1][0] <= 2.5:
                del self.streams[chain]
                continue
            end = stream[-1][0]
            while stream[0][0] < end - 60:
                stream.popleft()
            count = 0
            for stamp, _ in reversed(stream):
                if stamp <= end - 1:
                    break
                count += 1
            if count > best_count:
                best, best_count = stream, count
        if best_count < 5:
            return {}

        end = best[-1][0]
        times = [ms for _, ms in best]
        frame = sum(times[-best_count:]) / best_count
        slowest = sorted(times, reverse=True)

        def low(divisor):
            if len(times) >= divisor:
                n = math.ceil(len(times) / divisor)
                return round(1000 * n / sum(slowest[:n]))

        # Peak in each 100 ms bin preserves short hitches on the tiny display.
        trace = [None] * 240
        for stamp, ms in reversed(best):
            i = 239 - int((end - stamp) * 10)
            if i < 0:
                break
            trace[i] = max(trace[i] or 0, round(ms, 2))
        threshold = 2 * max(1000 / target, slowest[len(times) // 2])
        return dict(fps=round(1000 / frame), frame=round(frame, 2),
                    avg=round(1000 * len(times) / sum(times)), low=low(100),
                    pointLow=low(1000), worst=round(slowest[0], 1),
                    spikes=sum(ms > threshold for ms in times), trace=trace)
