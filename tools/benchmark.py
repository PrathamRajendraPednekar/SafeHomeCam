"""Time each stage and the whole loop on this computer (about a minute).

The camera is simulated from an image. Nothing is sent or added to your history.

Usage: python tools/benchmark.py [--image PATH] [--output FILE.json]
"""
import argparse
import json
import os
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np

from safehomecam.analytics import performance_summary
from safehomecam.app import Session
from safehomecam.camera import CameraStream
from safehomecam.config import ROOT, load_config
from safehomecam.detection import (GestureDetector, KerasModel, TFLiteModel, tflite_is_current,
                                   tflite_paths)
from safehomecam.events import EventEngine
from safehomecam.faces import FaceRecognizer, FaceWorker
from safehomecam.notifications import LocalNotifier
from safehomecam.performance import PerformanceMonitor, ResourceSampler, summarize
from safehomecam.stability import GestureFilter
from safehomecam.storage import EventRecorder, EventStore

LOOP_SECONDS = 25
SHOW, HIDE = 4.5, 1.5  # the hand is shown and hidden in turn, giving one event each time


def measure(name, function, count):
    for _ in range(3):
        function()
    times = []
    for _ in range(count):
        start = time.perf_counter()
        function()
        times.append((time.perf_counter() - start) * 1000)
    result = summarize(times)
    print(f"{name:28s} mean {result['mean']:6.1f}   median {result['median']:6.1f}   "
          f"p95 {result['p95']:6.1f} ms")
    return result


class ImageCamera:
    """Behaves like cv2.VideoCapture at 30 fps."""

    def __init__(self, frame):
        self._frame, self._blank = frame, np.full_like(frame, 200)
        self._start = time.perf_counter()

    def isOpened(self):
        return True

    def read(self):
        time.sleep(1 / 30)
        shown = (time.perf_counter() - self._start) % (SHOW + HIDE) < SHOW
        return True, (self._frame if shown else self._blank).copy()

    def release(self):
        pass


def run_loop(detector, frame):
    """The real session loop, including the face process, for LOOP_SECONDS."""
    store = EventStore()
    session_id = store.start_session()
    engine = EventEngine("", LocalNotifier(store), EventRecorder(store))
    faces = FaceWorker(ROOT / "no-enrollments")
    try:
        faces.wait_ready()
        performance = PerformanceMonitor(ResourceSampler())
        with CameraStream(0, lambda index: ImageCamera(frame)) as camera:
            session = Session(camera, detector, faces, engine,
                              GestureFilter(detector.labels, detector.threshold),
                              performance=performance)
            end = time.perf_counter() + LOOP_SECONDS
            while time.perf_counter() < end:
                if session.step() is None:
                    time.sleep(0.002)
    finally:
        faces.close()
    store.update_session(session_id, performance.snapshot())
    events = store.events()
    return {"simulated_camera_fps": 30, "seconds": LOOP_SECONDS, "events": len(events),
            **performance_summary(events, store.sessions())}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", type=Path, default=ROOT / "Images" / "Thumpus.png")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    image = cv2.imread(str(args.image))
    if image is None:
        sys.exit("Could not read the image.")
    # The screenshots in Images/ show the camera view in their left half.
    frame = cv2.resize(image[:, :image.shape[1] // 2], (640, 480))

    config = load_config({})
    detector = GestureDetector(config.model_path, config.labels_path)
    found = detector.detect(frame)
    canvas = found.canvas if found.canvas is not None else np.full((300, 300, 3), 255, np.uint8)
    small = cv2.cvtColor(cv2.resize(frame, (0, 0), fx=FaceWorker.SCALE, fy=FaceWorker.SCALE),
                         cv2.COLOR_BGR2RGB)
    recognizer = FaceRecognizer(ROOT / "no-enrollments")
    keras = KerasModel(config.model_path, config.labels_path)

    stages = {"hand_landmarks": measure(
        "hand landmarks", lambda: detector.hands.findHands(frame.copy(), flipType=False), 40)}
    stages["model_keras"] = measure("gesture model, Keras", lambda: keras.predict(canvas), 30)
    if tflite_is_current(config.model_path):
        tflite = TFLiteModel(tflite_paths(config.model_path)[0])
        stages["model_tflite"] = measure(
            "gesture model, TFLite", lambda: tflite.predict(canvas), 40)
    stages["face_pass"] = measure(
        "face pass (own process)", lambda: recognizer.detect(small), 8)

    print(f"\nRunning the whole loop for {LOOP_SECONDS} s...")
    loop = run_loop(detector, frame)
    print(json.dumps(loop, indent=2))
    if args.output:
        report = {
            "computer": {"system": platform.system(), "release": platform.release(),
                         "processor": platform.processor(), "logical_cores": os.cpu_count(),
                         "python": platform.python_version()},
            "input": {"size": "640x480", "hands": len(found.boxes),
                      "faces": len(recognizer.detect(small))},
            "stages_ms": stages, "loop": loop,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
