"""Live monitoring: one camera worker, its overlay, and a local-only video stream."""
import atexit
import secrets
import sqlite3
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
# TensorFlow needs this module, which changes how Python imports. Loading it first on the
# camera thread could deadlock with an import on another thread, so load it here.
import setuptools  # noqa: F401

from .app import Session
from .camera import CameraStream, IntruderRecorder
from .detection import GestureDetector
from .enrollment import enrolled_images
from .events import EventEngine
from .notifications import build_notifier, play_sound
from .performance import PerformanceMonitor, ResourceSampler
from .stability import GestureFilter
from .storage import EventRecorder, EventStore

SAVE_EVERY = 60.0  # seconds between saving statistics and applying retention
MASKS = ("off", "surroundings", "landmarks")


def recognition_enabled(config):
    """Only analyse faces when it can be useful: the owner is set and enrolled."""
    if not config.enable_face_recognition:
        print("Face recognition is off: SafeHouse Mode cannot be changed.")
        return False
    if not config.owner_name or config.owner_name not in {
            name for name, _ in enrolled_images(config.faces_dir)}:
        print("OWNER_NAME is not set to an enrolled person: "
              "face recognition is off and SafeHouse Mode cannot be changed.")
        return False
    return True


# ---- picture ----

CYAN, WHITE, AMBER, INK = (222, 204, 52), (240, 237, 230), (66, 176, 240), (24, 19, 14)  # BGR
BONES = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
         (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
         (18, 19), (19, 20), (0, 17))


def apply_mask(image, detection, mask):
    """Hide the scene. Everything is hidden unless a hand was found in this very frame."""
    if mask == "off":
        return image.copy()
    if mask == "landmarks":
        return np.full_like(image, INK)
    height, width = image.shape[:2]
    coarse = cv2.resize(image, (16, 12), interpolation=cv2.INTER_AREA)
    hidden = cv2.resize(coarse, (width, height), interpolation=cv2.INTER_CUBIC)
    for x, y, w, h in detection.boxes if detection else ():
        area = slice(max(0, y - 20), max(0, y + h + 20)), slice(max(0, x - 20), max(0, x + w + 20))
        hidden[area] = image[area]
    return hidden


def _tag(image, text, x, y, color):
    (width, height), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, 0.5, 1)
    x = max(4, min(x, image.shape[1] - width - 16))
    y = max(height + 12, min(y, image.shape[0] - 6))
    cv2.rectangle(image, (x, y - height - 8), (x + width + 12, y + 4), INK, -1)
    cv2.putText(image, text, (x + 6, y - 2), cv2.FONT_HERSHEY_DUPLEX, 0.5, color, 1, cv2.LINE_AA)


def render(source, engine, detection, label, now, mask="off"):
    """The masked frame with the detection overlay. Never changes the source."""
    image = apply_mask(source, detection, mask)
    faces = engine.current_faces(now)
    for name, (top, right, bottom, left) in zip(faces.names, faces.boxes) if faces else ():
        cv2.rectangle(image, (left, top), (right, bottom), WHITE, 1, cv2.LINE_AA)
        _tag(image, name, left, bottom + 22, WHITE)
    for points in detection.landmarks if detection else ():
        for a, b in BONES:
            cv2.line(image, points[a], points[b], CYAN if label else AMBER, 2, cv2.LINE_AA)
        for point in points:
            cv2.circle(image, point, 3, WHITE, -1, cv2.LINE_AA)
    for x, y, w, h in detection.boxes if detection else ():
        color = CYAN if label else AMBER
        cv2.rectangle(image, (x - 20, y - 20), (x + w + 20, y + h + 20), color, 1, cv2.LINE_AA)
        _tag(image, (label or "Uncertain").replace("Thumbs", "Thumbs "), x - 20, y - 26, color)
        progress = engine.hold_progress(now)
        if progress:
            end = x - 20 + int((w + 40) * progress)
            cv2.line(image, (x - 20, y + h + 20), (end, y + h + 20), color, 5, cv2.LINE_AA)
    if engine.status and now < engine.status_until:
        _tag(image, engine.status, 14, image.shape[0] - 14, WHITE)
    return image


# ---- the loop ----

def monitor(config, stop, on_frame, on_started=lambda detector: None, on_lost=lambda: None,
            on_idle=lambda: time.sleep(0.004), detector=None, open_camera=CameraStream):
    """Run until stop is set. Blocks, and always releases the camera.

    on_frame(session, frame, detection, label) returns the picture that may be recorded.
    """
    detector = detector or GestureDetector(config.model_path, config.labels_path,
                                           config.gesture_confidence, config.gesture_backend)
    store = faces = session_id = None
    performance = PerformanceMonitor(ResourceSampler())

    def save_statistics():
        try:
            store.update_session(session_id, performance.snapshot())
            store.purge()
        except sqlite3.Error as error:
            print(f"[HISTORY] could not save statistics: {type(error).__name__}")

    try:
        store = EventStore(config.database_path, config.retention_days)
        recorder = IntruderRecorder(config.captures_dir, config.enable_recording)
        engine = EventEngine(config.owner_name, build_notifier(config, store),
                             EventRecorder(store),
                             play=play_sound if config.enable_sound else lambda name: None,
                             record=recorder.start, hold=config.gesture_hold,
                             cooldown=config.event_cooldown, face_max_age=config.face_max_age)
        if recognition_enabled(config):
            from .faces import FaceWorker

            print("Loading enrolled faces...")
            faces = FaceWorker(config.faces_dir)
            faces.wait_ready()
        if stop.is_set():  # stopped while loading: never touch the camera
            return
        with open_camera(config.camera_index) as camera:
            session = Session(camera, detector, faces, engine,
                              GestureFilter(detector.labels, config.gesture_confidence,
                                            config.gesture_frames), performance=performance)
            session_id = store.start_session()
            next_save = time.perf_counter() + SAVE_EVERY
            on_started(detector)
            while not stop.is_set():
                if time.perf_counter() >= next_save:
                    save_statistics()
                    next_save = time.perf_counter() + SAVE_EVERY
                was_lost = session.lost
                shown = session.step()
                if shown is None:
                    if session.lost and not was_lost:
                        on_lost()
                    on_idle()
                    continue
                recorder.feed(on_frame(session, *shown), shown[0].captured_at)
    finally:
        if faces is not None:
            faces.close()
        if session_id is not None:
            save_statistics()
        if store is not None:
            store.close()


class MonitorService:
    """The dashboard's only camera worker, shared by every browser tab.

    It never starts by itself, and stops when no dashboard has called touch() for a while.
    """

    VIEWER_TIMEOUT = 120.0  # hidden browser tabs may only refresh once a minute

    def __init__(self, open_camera=CameraStream, detector=None):
        self._open_camera = open_camera
        self._detector = detector
        self._lock = threading.Lock()
        self._changed = threading.Condition()
        self._thread = None
        self._stop = threading.Event()
        self._jpeg = None
        self._number = 0
        self._viewers = 0
        self._server = None
        self._token = ""
        self._status = {}
        self._times = deque(maxlen=30)
        self.mask = "surroundings"
        self.state = "off"  # off, starting, active, lost, stopping or error
        self.message = ""
        atexit.register(self.stop)

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, config, mask="surroundings"):
        """Start the camera. Returns False if it is already running."""
        with self._lock:
            if self.running:
                return False
            self.set_mask(mask)
            self._stop = threading.Event()
            self._status, self._jpeg, self.message = {}, None, ""
            self._times.clear()
            self._token = secrets.token_urlsafe(24)  # old video addresses stop working
            self._serve()
            self.touch()
            self.state = "starting"
            self._thread = threading.Thread(target=self._run, args=(config, self._stop),
                                            name="monitor", daemon=True)
            self._thread.start()
            return True

    def stop(self, wait=8.0):
        """Stop the video at once and release the camera. Returns True when released."""
        self._stop.set()
        self._publish(None)
        thread = self._thread
        if thread is None or not thread.is_alive():
            return True
        self.state = "stopping"
        thread.join(wait)
        return not thread.is_alive()

    def touch(self):
        """A dashboard is still open."""
        self._touched = time.perf_counter()

    def set_mask(self, mask):
        if mask not in MASKS:
            raise ValueError("unknown mask")
        self.mask = mask

    def status(self):
        """Latest readings. Empty until the first frame."""
        return {**self._status, "state": self.state, "message": self.message, "mask": self.mask}

    @property
    def video_url(self):
        if self.state != "active" or self._server is None:
            return None
        return f"http://127.0.0.1:{self._server.server_address[1]}/{self._token}"

    # ---- worker thread ----

    def _run(self, config, stop):
        failed = None
        try:
            if self._detector is None:
                self._detector = GestureDetector(config.model_path, config.labels_path,
                                                 config.gesture_confidence, config.gesture_backend)
            monitor(config, stop, self._on_frame, on_started=self._on_started,
                    on_lost=self._on_lost, on_idle=self._on_idle, detector=self._detector,
                    open_camera=self._open_camera)
        except Exception as error:
            known = isinstance(error, (RuntimeError, FileNotFoundError, ValueError))
            failed = str(error) if known else f"Monitoring stopped: {type(error).__name__}"
        self._publish(None)
        self._status = {}
        if failed:
            self.message = failed
        self.state = "error" if failed else "off"

    def _on_started(self, detector):
        if not self._stop.is_set():
            self.state = "active"

    def _on_lost(self):
        if not self._stop.is_set():
            self.state = "lost"
        self._publish(None)

    def _on_idle(self):
        self._check_viewers()
        time.sleep(0.004)

    def _check_viewers(self):
        if time.perf_counter() - self._touched > self.VIEWER_TIMEOUT:
            self.message = "The camera was switched off because no dashboard was open."
            self._stop.set()

    def _on_frame(self, session, frame, detection, label):
        self._check_viewers()
        now, engine = frame.captured_at, session.engine
        image = render(frame.image, engine, detection, label, now, self.mask)
        if not self._stop.is_set():
            self.state = "active"
            if self._viewers:
                ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 82])
                self._publish(data.tobytes() if ok else None)
        self._times.append(now)
        span = self._times[-1] - self._times[0]
        probabilities = None if detection is None else detection.probabilities
        self._status = {
            "fps": (len(self._times) - 1) / span if span else None,
            "latency_ms": (time.perf_counter() - now) * 1000,
            "label": label,
            "hands": len(detection.boxes) if detection else 0,
            "ambiguous": bool(detection and detection.ambiguous),
            "probabilities": {} if probabilities is None else dict(
                zip(session.detector.labels, map(float, probabilities))),
            "hold": engine.hold_progress(now),
            "armed": engine.armed,
            "notice": engine.status if now < engine.status_until else "",
            "model": session.detector.model.name,
            "recognition": session.faces is not None,
            "seconds": session.performance.monitored_seconds,
        }
        return image

    # ---- video stream ----

    def _publish(self, jpeg):
        with self._changed:
            self._jpeg = jpeg
            self._number += 1
            self._changed.notify_all()

    def _frames(self, stop):
        """Yield new JPEGs until this run of the camera stops."""
        seen = -1
        with self._changed:
            self._viewers += 1
        try:
            while not stop.is_set():
                with self._changed:
                    self._changed.wait_for(lambda: self._number != seen or stop.is_set(), 1)
                    fresh, seen, jpeg = self._number != seen, self._number, self._jpeg
                if fresh and jpeg and not stop.is_set():
                    yield jpeg
        finally:
            with self._changed:
                self._viewers -= 1

    def _serve(self):
        if self._server is not None:
            return
        service = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10  # drop browsers that stopped reading

            def do_GET(self):
                host = self.headers.get("Host", "").rsplit(":", 1)[0]
                # Both checks stop other websites from reading the video.
                if (host not in ("127.0.0.1", "localhost") or service._stop.is_set()
                        or not secrets.compare_digest(self.path.strip("/").encode(),
                                                      service._token.encode())):
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    for jpeg in service._frames(service._stop):
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                except OSError:
                    pass  # the browser went away

            def log_message(self, *args):  # would print the secret address
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, name="video", daemon=True).start()
