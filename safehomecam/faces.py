"""Optional, local face recognition of consenting, enrolled people.

dlib blocks every Python thread while it runs (about half a second per face), so
recognition runs in a separate local process. Frames never leave this computer.
"""
import multiprocessing
import signal
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import cv2
import numpy as np

from .enrollment import enrolled_images
from .events import UNCERTAIN, UNKNOWN, FaceResult


class FaceRecognizer:
    TOLERANCE = 0.6  # face_recognition's default
    MARGIN = 0.05  # two different people closer than this cannot be told apart

    def __init__(self, faces_dir):
        import face_recognition

        self._fr = face_recognition
        self.names, self.encodings = [], []
        for name, path in enrolled_images(faces_dir):
            encodings = face_recognition.face_encodings(
                face_recognition.load_image_file(str(path)))
            if len(encodings) == 1:  # ambiguous or faceless images are not usable
                self.names.append(name)
                self.encodings.append(encodings[0])

    def match(self, encoding):
        if not self.encodings:
            return UNKNOWN
        distances = np.linalg.norm(np.asarray(self.encodings) - encoding, axis=1)
        nearest = {}
        for name, distance in zip(self.names, distances):
            nearest[name] = min(distance, nearest.get(name, np.inf))
        ranked = sorted(nearest.items(), key=lambda item: item[1])
        if ranked[0][1] > self.TOLERANCE:
            return UNKNOWN
        if len(ranked) > 1 and ranked[1][1] - ranked[0][1] < self.MARGIN:
            return UNCERTAIN
        return ranked[0][0]

    def detect(self, rgb):
        """Return [(name, (top, right, bottom, left)), ...]."""
        boxes = self._fr.face_locations(rgb)
        return [(self.match(encoding), box)
                for encoding, box in zip(self._fr.face_encodings(rgb, boxes), boxes)]


_recognizer = None  # set only inside the worker process


def _start_worker(faces_dir):
    global _recognizer
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C is handled by the main process
    _recognizer = FaceRecognizer(faces_dir)


def _detect(rgb):
    return _recognizer.detect(rgb)


def _ready():
    return True


class FaceWorker:
    """Analyses one frame at a time in the background; never queues old frames."""

    INTERVAL = 0.5
    SCALE = 0.5
    MAX_RESTARTS = 3

    def __init__(self, faces_dir, executor_factory=None):
        self._factory = executor_factory or (lambda: ProcessPoolExecutor(
            1, mp_context=multiprocessing.get_context("spawn"),
            initializer=_start_worker, initargs=(faces_dir,)))
        self._pool = self._factory()
        self._restarts = 0
        self._job = None  # (future, captured_at)
        self._submitted_at = None
        self._result = None

    def wait_ready(self, timeout=60):
        """Wait for the process to load, so the owner is not refused at startup."""
        try:
            self._pool.submit(_ready).result(timeout)
        except BrokenProcessPool:
            self._restart()
        except TimeoutError:
            print("[FACES] still loading; SafeHouse Mode may be refused at first")

    def submit(self, image, captured_at):
        self._collect()
        if self._pool is None or self._job is not None:
            return
        if self._submitted_at is not None and captured_at - self._submitted_at < self.INTERVAL:
            return
        small = cv2.resize(image, (0, 0), fx=self.SCALE, fy=self.SCALE)
        try:
            future = self._pool.submit(_detect, cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
        except BrokenProcessPool:
            self._restart()
            return
        self._job, self._submitted_at = (future, captured_at), captured_at

    def latest(self):
        """Return the newest FaceResult (check its age before trusting it) or None."""
        self._collect()
        return self._result

    def close(self):
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None

    def _collect(self):
        if self._job is None or not self._job[0].done():
            return
        (future, captured_at), self._job = self._job, None
        try:
            found = future.result()
        except BrokenProcessPool:
            self._restart()
        except Exception as error:
            print(f"[FACES] frame skipped: {type(error).__name__}")
        else:
            self._result = FaceResult(
                tuple(name for name, _ in found), captured_at,
                tuple(tuple(int(v / self.SCALE) for v in box) for _, box in found))

    def _restart(self):
        self.close()
        self._restarts += 1
        if self._restarts > self.MAX_RESTARTS:
            print("[FACES] recognition keeps failing and is now off")
            return
        print("[FACES] restarting recognition")
        self._pool = self._factory()
