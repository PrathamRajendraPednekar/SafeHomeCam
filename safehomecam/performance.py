"""Speed and resource measurements for a monitoring session."""
import os
import time
from collections import deque

import numpy as np


def summarize(values):
    """Count, mean, median and p95, with None where there is no data."""
    values = np.asarray(list(values), dtype=float)
    if not values.size:
        return {"count": 0, "mean": None, "median": None, "p95": None}
    return {"count": int(values.size), "mean": round(float(values.mean()), 3),
            "median": round(float(np.median(values)), 3),
            "p95": round(float(np.percentile(values, 95)), 3)}


class ResourceSampler:
    """CPU (share of the whole computer) and RAM of this program and its face process."""

    def __init__(self):
        import psutil

        self._psutil = psutil
        self._known = {}
        self._cores = os.cpu_count() or 1
        self()  # the first CPU reading is always zero

    def __call__(self):
        root = self._psutil.Process()
        cpu, ram, seen = 0.0, 0, {}
        for process in [root, *root.children(recursive=True)]:
            process = self._known.get(process.pid, process)
            try:
                cpu += process.cpu_percent()
                ram += process.memory_info().rss
                seen[process.pid] = process
            except self._psutil.Error:
                continue
        self._known = seen
        return cpu / self._cores, ram / 1024 ** 2


class PerformanceMonitor:
    MAX_GAP = 2.0  # longer gaps mean the camera was lost, so they are not monitored time
    SAMPLE_EVERY = 5.0
    KEEP = 20000  # latest inference times used for the median and p95

    def __init__(self, sampler=None):
        self._sampler = sampler
        self._sampled_at = self._last = None
        self.frames = 0
        self.monitored_seconds = 0.0
        self._intervals = 0
        self._inference = deque(maxlen=self.KEEP)
        self._cpu, self._ram = [0.0, 0], 0.0

    def frame(self, captured_at):
        self.frames += 1
        if self._last is not None and 0 <= captured_at - self._last <= self.MAX_GAP:
            self.monitored_seconds += captured_at - self._last
            self._intervals += 1
        self._last = captured_at
        if self._sampler and (self._sampled_at is None
                              or captured_at - self._sampled_at >= self.SAMPLE_EVERY):
            if self._sampled_at is not None:
                cpu, ram = self._sampler()
                self._cpu = [self._cpu[0] + cpu, self._cpu[1] + 1]
                self._ram = max(self._ram, ram)
            self._sampled_at = captured_at

    def inference(self, milliseconds):
        self._inference.append(milliseconds)

    def snapshot(self):
        """Values for EventStore.update_session. RAM is the peak, CPU the average."""
        times = summarize(self._inference)
        cpu, samples = self._cpu
        return {
            "monitored_seconds": round(self.monitored_seconds, 3), "frames": self.frames,
            "fps": (round(self._intervals / self.monitored_seconds, 2)
                    if self.monitored_seconds else None),
            "inference_count": times["count"], "inference_mean_ms": times["mean"],
            "inference_median_ms": times["median"], "inference_p95_ms": times["p95"],
            "cpu_percent": round(cpu / samples, 1) if samples else None,
            "ram_mb": round(self._ram, 1) if samples else None,
        }
