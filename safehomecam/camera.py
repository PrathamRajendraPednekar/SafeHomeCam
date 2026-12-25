"""Local camera access with automatic recovery, and opt-in image capture."""
import threading
import time
from typing import Any, NamedTuple

import cv2


class Frame(NamedTuple):
    number: int
    image: Any
    captured_at: float


class CameraStream:
    """Reads the camera on its own thread and keeps only the newest frame.

    If the camera fails after starting, it is reopened with increasing delays.
    Use as a context manager so the device is always released.
    """

    MAX_BAD_READS = 5
    RETRY_DELAYS = (1, 2, 5, 10)

    def __init__(self, index, opener=None, clock=time.perf_counter):
        self._index = index
        self._opener = opener or cv2.VideoCapture
        self._clock = clock
        self._stop = threading.Event()
        self._started = threading.Event()
        self._opened_once = False
        self._latest = None
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)

    def __enter__(self):
        self._thread.start()
        self._started.wait(20)
        if not self._opened_once:
            self.close()
            raise RuntimeError(f"Could not open camera {self._index}. Check CAMERA_INDEX.")
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self._stop.set()
        self._thread.join(5)
        if self._thread.is_alive():
            print("[CAMERA] driver is not responding; it is released when the program exits")

    def latest(self):
        """Return the newest Frame, or None before the first one."""
        return self._latest

    def _run(self):
        attempt = 0
        try:
            while not self._stop.is_set():
                if self._stream():
                    attempt = 0
                if not self._opened_once:
                    return  # never worked: report it instead of retrying
                if self._stop.is_set():
                    return
                delay = self.RETRY_DELAYS[min(attempt, len(self.RETRY_DELAYS) - 1)]
                attempt += 1
                print(f"[CAMERA] connection lost; retrying in {delay}s")
                self._stop.wait(delay)
        finally:
            self._started.set()

    def _stream(self):
        """Read until stopped or failing. Returns True if any frame arrived."""
        device, got_frame, bad_reads = None, False, 0
        try:
            device = self._opener(self._index)
            if not device.isOpened():
                return False
            self._opened_once = True
            self._started.set()
            while not self._stop.is_set() and bad_reads < self.MAX_BAD_READS:
                ok, image = device.read()
                if ok and image is not None and image.size:
                    number = self._latest.number + 1 if self._latest else 0
                    self._latest = Frame(number, image, self._clock())
                    got_frame, bad_reads = True, 0
                else:
                    bad_reads += 1
                    self._stop.wait(0.05)
        except Exception as error:  # driver errors must not end monitoring
            print(f"[CAMERA] {type(error).__name__}")
        finally:
            if device is not None:
                device.release()
        return got_frame


class IntruderRecorder:
    """Saves a short burst of frames to disk, only if recording is enabled."""

    COUNT = 5
    INTERVAL = 0.3

    def __init__(self, folder, enabled):
        self.folder = folder
        self.enabled = enabled
        self._remaining = 0
        self._next_at = 0.0
        self._stamp = ""

    def start(self, now):
        if not self.enabled:
            return False
        self._stamp = time.strftime("%Y%m%d_%H%M%S")
        self._remaining, self._next_at = self.COUNT, now
        return True

    def feed(self, frame, now):
        if not self._remaining or now < self._next_at:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        number = self.COUNT - self._remaining + 1
        path = self.folder / f"Unknown_{self._stamp}_{number}.jpg"
        if not cv2.imwrite(str(path), frame):
            print("[RECORD] could not save image")
        self._remaining -= 1
        self._next_at = now + self.INTERVAL
