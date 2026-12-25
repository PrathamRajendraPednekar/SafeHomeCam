"""Live monitoring loop and command line."""
import argparse
import sqlite3
import time
from pathlib import Path

import numpy as np

from .config import ConfigError, load_config
from .demo import run_demo
from .enrollment import ask_consent, forget, import_images, record_consent
from .history import add_commands, run_events, run_stats
from .performance import PerformanceMonitor
from .stability import FrameScheduler

# time.perf_counter is used throughout: time.monotonic only ticks every 16 ms on Windows.
WINDOW = "SafeHomeCam"
CAMERA_LOST_AFTER = 2.0  # seconds without a new frame


class Session:
    """One monitoring session. Everything it uses is passed in, so tests can fake it."""

    def __init__(self, camera, detector, faces, engine, gesture_filter, clock=time.perf_counter,
                 performance=None):
        self.camera = camera
        self.detector = detector
        self.faces = faces  # None when recognition is off
        self.engine = engine
        self.filter = gesture_filter
        self.scheduler = FrameScheduler()
        self.clock = clock
        self.performance = performance or PerformanceMonitor()
        self.lost = False
        self._last_number = None
        self._last_time = clock()

    def step(self):
        """Process the newest frame. Returns (frame, detection, label) or None."""
        frame = self.camera.latest()
        if frame is None or frame.number == self._last_number:
            if not self.lost and self.clock() - self._last_time > CAMERA_LOST_AFTER:
                self.lost = True
                self.engine.interrupt()
                self.filter.reset()
            return None
        self.lost = False
        self._last_number, self._last_time = frame.number, frame.captured_at
        now = frame.captured_at
        self.performance.frame(now)

        result = None
        if self.faces is not None:
            self.faces.submit(frame.image, now)
            result = self.faces.latest()
        detection, label = None, None
        if self.scheduler.due(now):
            started = self.clock()
            detection = self.detector.detect(frame.image)
            self.performance.inference((self.clock() - started) * 1000)
            self.scheduler.report(bool(detection.boxes), now)
            label = self.filter.update(detection.probabilities, now)
        self.engine.update(label, result, now, self.filter.confidence, self.filter.since)
        if detection is not None and detection.ambiguous:
            self.engine.set_status("Conflicting gestures: show one hand", now, 1)
        return frame, detection, label


def run_live(config):
    """Command line monitoring in a desktop window. The dashboard uses live.MonitorService."""
    import threading

    import cv2

    from .live import monitor, render

    stop = threading.Event()

    def keys(delay):
        if cv2.waitKey(delay) & 0xFF == ord("q"):
            stop.set()

    def started(detector):
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        cv2.setWindowProperty(WINDOW, cv2.WND_PROP_TOPMOST, 1)
        print(f"Model {detector.model.name}, external notifications disabled, "
              f"recording {'ON' if config.enable_recording else 'off'}. Press q to quit.")

    def show(session, frame, detection, label):
        image = render(frame.image, session.engine, detection, label, frame.captured_at)
        cv2.imshow(WINDOW, image)
        if config.debug_windows and detection and detection.canvas is not None:
            cv2.imshow("Hand crop", detection.canvas)
        keys(1)
        return image

    def lost():
        print("No camera frames: monitoring is paused.")
        blank = np.zeros((480, 640, 3), np.uint8)
        cv2.putText(blank, "CAMERA LOST - reconnecting", (60, 240),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
        cv2.imshow(WINDOW, blank)

    try:
        monitor(config, stop, show, on_started=started, on_lost=lost, on_idle=lambda: keys(10))
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        cv2.destroyAllWindows()


def capture_faces(config, folder, wanted=10):
    """Save single-face frames when the person presses SPACE."""
    import cv2
    import face_recognition

    from .camera import CameraStream

    saved, hint = 0, "SPACE = save, q = finish"
    with CameraStream(config.camera_index) as camera:
        while saved < wanted:
            newest = camera.latest()
            if newest is None:
                if cv2.waitKey(10) & 0xFF == ord("q"):
                    break
                continue
            frame = newest.image
            view = frame.copy()
            cv2.putText(view, f"{saved}/{wanted}  {hint}", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            cv2.imshow("Enrollment", view)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord(" "):
                boxes = face_recognition.face_locations(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                if len(boxes) != 1:
                    hint = "Exactly one face must be visible"
                    continue
                path = folder / f"face_{time.time_ns()}.jpg"
                if cv2.imwrite(str(path), frame):
                    saved, hint = saved + 1, "SPACE = save, q = finish"
                else:
                    hint = "Could not save image"
    cv2.destroyAllWindows()
    return saved


def enroll(config, name, source=None):
    if source and not source.is_dir():
        raise ValueError("--from-dir is not a folder")
    if not ask_consent(config.faces_dir, name):
        print("Consent not given. Nothing was stored.")
        return 1
    folder = record_consent(config.faces_dir, name)
    count = import_images(source, folder) if source else capture_faces(config, folder)
    print(f"Enrolled '{name}' with {count} new image(s). Stored locally only.")
    return 0 if count else 1


def run_dashboard():
    import subprocess
    import sys
    import threading
    import webbrowser

    from .config import ROOT

    opener = threading.Timer(4, webbrowser.open, ["http://127.0.0.1:8501"])
    opener.daemon = True
    opener.start()
    try:
        # cwd matters: Streamlit reads .streamlit/config.toml from it.
        return subprocess.call([sys.executable, "-m", "streamlit", "run",
                                str(ROOT / "dashboard" / "app.py"),
                                "--server.address", "127.0.0.1", "--server.port", "8501"],
                               cwd=ROOT)
    except KeyboardInterrupt:
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="SafeHomeCam (runs the safe demo by default)")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("demo", help="simulated events; no camera, no network (default)")
    commands.add_parser("run", help="start live monitoring with the camera")
    add = commands.add_parser("enroll", help="enroll a consenting person")
    add.add_argument("--name", required=True)
    add.add_argument("--from-dir", type=Path, help="import images instead of using the camera")
    remove = commands.add_parser("forget", help="erase a person's enrollment")
    remove.add_argument("--name", required=True)
    add_commands(commands)
    commands.add_parser("dashboard", help="open the dashboard on this computer (starts in demo mode)")
    args = parser.parse_args(argv)

    try:
        config = load_config()
        if args.command == "run":
            run_live(config)
        elif args.command == "dashboard":
            return run_dashboard()
        elif args.command == "events":
            return run_events(config, args)
        elif args.command == "stats":
            return run_stats(config, args)
        elif args.command == "enroll":
            return enroll(config, args.name, args.from_dir)
        elif args.command == "forget":
            if input(f"Type '{args.name}' to erase this enrollment: ").strip() != args.name:
                print("Cancelled.")
                return 1
            print("Erased." if forget(config.faces_dir, args.name) else "No such enrollment.")
        else:
            run_demo(config)
    except (ConfigError, ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        print(f"Error: {error}")
        return 2
    return 0
