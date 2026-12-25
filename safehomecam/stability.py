"""Turns noisy per-frame predictions into stable labels. No ML or camera imports."""
from collections import deque

import numpy as np


class GestureFilter:
    """Accept a label only after consecutive, confident, agreeing frames."""

    MAX_GAP = 1.0  # seconds; older predictions say nothing about the current gesture

    def __init__(self, labels, threshold=0.8, frames=5):
        self.labels = labels
        self.threshold = threshold
        self._window = deque(maxlen=frames)
        self._last = None
        self._label = None
        self.confidence = None  # average over the window, for the last accepted label
        self.since = None  # when the current run of agreeing frames began

    def reset(self):
        self._window.clear()
        self._label = self.confidence = self.since = None

    def update(self, probabilities, now):
        """Feed class probabilities (None = no usable hand); return a label or None."""
        if self._last is not None and now - self._last > self.MAX_GAP:
            self.reset()
        self._last = now
        if probabilities is None or not np.all(np.isfinite(probabilities)):
            self.reset()
            return None
        self._window.append(np.asarray(probabilities))
        self.confidence = None
        if int(self._window[-1].argmax()) != self._label:
            self._label, self.since = int(self._window[-1].argmax()), now
        if len(self._window) < self._window.maxlen:
            return None
        if len({int(p.argmax()) for p in self._window}) != 1:
            return None
        mean = np.mean(self._window, axis=0)
        best = int(mean.argmax())
        if mean[best] < self.threshold or best >= len(self.labels):
            return None
        self.confidence = min(1.0, float(mean[best]))
        return self.labels[best]


class FrameScheduler:
    """Analyse every frame while a hand is visible, fewer when the scene is idle."""

    IDLE_AFTER = 2.0
    IDLE_INTERVAL = 0.2

    def __init__(self):
        self._active_until = None
        self._last = None

    def due(self, now):
        if self._active_until is None:
            self._active_until = now + self.IDLE_AFTER
        if (now < self._active_until or self._last is None
                or now - self._last >= self.IDLE_INTERVAL):
            self._last = now
            return True
        return False

    def report(self, hand_visible, now):
        if hand_visible:
            self._active_until = now + self.IDLE_AFTER
