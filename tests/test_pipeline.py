"""Filtering, camera recovery, background faces and the session loop, all with fakes."""
import time
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool

import numpy as np
import pytest

from safehomecam import detection
from safehomecam.app import Session
from safehomecam.camera import CameraStream, Frame
from safehomecam.config import load_config
from safehomecam.detection import Detection, combine, load_model, tflite_paths
from safehomecam.events import EventEngine, FaceResult
from safehomecam.faces import FaceWorker
from safehomecam.live import recognition_enabled
from safehomecam.stability import FrameScheduler, GestureFilter

LABELS = ["Call", "Danger", "Help", "ThumbsDown", "ThumbsUp"]
IMAGE = np.zeros((48, 64, 3), np.uint8)


def probs(label, confidence=0.96):
    values = np.full(5, (1 - confidence) / 4)
    values[LABELS.index(label)] = confidence
    return values


def wait_for(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


# ---- filter and scheduler ----

def feed(gesture_filter, sequence, start=0.0):
    return [gesture_filter.update(p, start + i / 10) for i, p in enumerate(sequence)]


def test_filter_needs_consecutive_agreement():
    assert feed(GestureFilter(LABELS), [probs("Help")] * 6) == [None] * 4 + ["Help"] * 2
    broken = [probs("Help")] * 4 + [probs("Call")] + [probs("Help")] * 4
    assert feed(GestureFilter(LABELS), broken) == [None] * 9
    lost = [probs("Help")] * 4 + [None] + [probs("Help")] * 4
    assert feed(GestureFilter(LABELS), lost) == [None] * 9


def test_filter_threshold_uses_the_average():
    assert feed(GestureFilter(LABELS), [probs("Help", 0.7)] * 8) == [None] * 8
    one_weak = [probs("Help", 0.95)] * 4 + [probs("Help", 0.6)]
    assert feed(GestureFilter(LABELS), one_weak)[-1] == "Help"


def test_filter_ignores_old_and_invalid_predictions():
    gesture_filter = GestureFilter(LABELS)
    feed(gesture_filter, [probs("Help")] * 4)
    assert gesture_filter.update(probs("Help"), 30) is None
    assert feed(GestureFilter(LABELS, frames=1), [np.full(5, np.nan)]) == [None]


def test_scheduler_slows_down_only_when_idle():
    scheduler = FrameScheduler()
    times = [i / 30 for i in range(300)]
    analysed = [t for t in times if scheduler.due(t)]
    assert len([t for t in analysed if t < 2]) == 60
    assert 35 <= len([t for t in analysed if t >= 2]) <= 41  # about 5 per second for 8 s
    scheduler.report(True, 10)
    assert all(scheduler.due(10 + i / 30) for i in range(30))


def test_combining_two_hands():
    assert combine([], 0.8) == (None, False)
    assert combine([probs("Help"), probs("Call")], 0.8) == (None, True)
    merged, ambiguous = combine([probs("Help"), probs("Help")], 0.8)
    assert merged.argmax() == 2 and not ambiguous
    merged, ambiguous = combine([probs("Help"), probs("Call", 0.5)], 0.8)
    assert merged.argmax() == 2 and not ambiguous


# ---- model backend ----

def test_backend_falls_back_to_keras(tmp_path, monkeypatch):
    import hashlib
    model, labels = tmp_path / "m.h5", tmp_path / "labels.txt"
    model.write_bytes(b"one")
    labels.write_text("0 Help")
    converted, stamp = tflite_paths(model)
    monkeypatch.setattr(detection, "KerasModel", lambda *a: "keras")
    monkeypatch.setattr(detection, "TFLiteModel", lambda path: "tflite")
    assert load_model(model, labels) == "keras"  # not converted yet
    with pytest.raises(RuntimeError):
        load_model(model, labels, "tflite")
    converted.write_bytes(b"x")
    stamp.write_text(hashlib.sha256(b"one").hexdigest())
    assert load_model(model, labels) == "tflite"
    assert load_model(model, labels, "keras") == "keras"
    model.write_bytes(b"retrained")
    assert load_model(model, labels) == "keras"
    stamp.write_text(hashlib.sha256(b"retrained").hexdigest())

    def broken(path):
        raise ValueError("bad file")

    monkeypatch.setattr(detection, "TFLiteModel", broken)
    assert load_model(model, labels) == "keras"


# ---- camera ----

class FakeDevice:
    def __init__(self, frames, opened=True):
        self.frames, self.opened, self.released = frames, opened, False

    def isOpened(self):
        return self.opened

    def read(self):
        time.sleep(0.001)
        if self.frames == 0:
            return False, None
        self.frames -= 1
        return True, IMAGE

    def release(self):
        self.released = True


def test_camera_reconnects_and_releases(monkeypatch):
    monkeypatch.setattr(CameraStream, "RETRY_DELAYS", (0.01,))
    devices = [FakeDevice(3), FakeDevice(0, opened=False), FakeDevice(10**6)]
    created = []

    def opener(index):
        created.append(devices[len(created)])
        return created[-1]

    with CameraStream(0, opener) as camera:
        wait_for(lambda: camera.latest() and camera.latest().number > 5)
    assert len(created) == 3 and all(device.released for device in created)


def test_camera_survives_driver_exception(monkeypatch):
    monkeypatch.setattr(CameraStream, "RETRY_DELAYS", (0.01,))
    bad, good = FakeDevice(1), FakeDevice(10**6)
    bad.read = lambda: 1 / 0
    queue = [bad, good]
    with CameraStream(0, lambda index: queue.pop(0)) as camera:
        wait_for(lambda: camera.latest())
    assert bad.released and good.released


def test_missing_camera_fails_at_once():
    device = FakeDevice(0, opened=False)
    with pytest.raises(RuntimeError, match="CAMERA_INDEX"):
        CameraStream(0, lambda index: device).__enter__()
    assert device.released


# ---- background faces ----

class FakePool:
    def __init__(self):
        self.jobs, self.closed = [], False

    def submit(self, function, *args):
        self.jobs.append(Future())
        return self.jobs[-1]

    def shutdown(self, **kwargs):
        self.closed = True


def test_face_worker_keeps_capture_time_and_never_queues():
    pool = FakePool()
    worker = FaceWorker(None, lambda: pool)
    worker.submit(IMAGE, 1.0)
    worker.submit(IMAGE, 5.0)
    assert len(pool.jobs) == 1 and worker.latest() is None
    pool.jobs[0].set_result([("Alex", (1, 2, 3, 4))])
    assert worker.latest() == FaceResult(("Alex",), 1.0, ((2, 4, 6, 8),))
    worker.submit(IMAGE, 1.2)
    assert len(pool.jobs) == 1  # too soon
    worker.submit(IMAGE, 6.0)
    pool.jobs[1].set_exception(ValueError("private detail"))
    assert worker.latest().captured_at == 1.0
    worker.close()
    assert pool.closed


def test_face_worker_waits_for_loading_and_handles_a_crash(monkeypatch):
    pools = [FakePool(), FakePool()]
    ready, broken = Future(), Future()
    ready.set_result(True)
    broken.set_exception(BrokenProcessPool())
    queue = list(pools)
    worker = FaceWorker(None, lambda: queue.pop(0))
    monkeypatch.setattr(pools[0], "submit", lambda function: ready)
    worker.wait_ready()
    assert len(queue) == 1
    monkeypatch.setattr(pools[0], "submit", lambda function: broken)
    worker.wait_ready()
    assert queue == [] and pools[0].closed


def test_face_worker_restarts_are_limited():
    pools = []

    def factory():
        pools.append(FakePool())
        return pools[-1]

    worker = FaceWorker(None, factory)
    for second in range(10):
        worker.submit(IMAGE, float(second))
        if pools[-1].jobs:
            job = pools[-1].jobs[-1]
            if not job.done():
                job.set_exception(BrokenProcessPool())
        worker.latest()
    assert len(pools) == 1 + FaceWorker.MAX_RESTARTS and all(pool.closed for pool in pools)


def test_recognition_needs_flag_and_enrolled_owner(tmp_path):
    from safehomecam.enrollment import record_consent
    env = {"FACES_DIR": str(tmp_path), "OWNER_NAME": "Alex"}
    assert not recognition_enabled(load_config(env))
    (record_consent(tmp_path, "Alex") / "a.jpg").write_bytes(b"x")
    assert recognition_enabled(load_config(env))
    assert not recognition_enabled(load_config({**env, "ENABLE_FACE_RECOGNITION": "false"}))
    assert not recognition_enabled(load_config({**env, "OWNER_NAME": "Sam"}))


# ---- the whole loop ----

class World:
    """Fake camera, detector, face worker and notifier on a manual clock."""

    def __init__(self, recognise=True):
        self.now, self.number, self.sent, self.logged = 0.0, 0, [], []
        self.hand, self.names, self.frame, self.analysed = None, (), None, 0
        self.engine = EventEngine("Alex", self, self)
        self.session = Session(self, self, self if recognise else None, self.engine,
                               GestureFilter(LABELS), clock=lambda: self.now)

    def latest(self):  # serves both the camera and the face worker
        return self.frame if self.asking_camera else self.result

    def submit(self, image, captured_at):
        self.asking_camera = False
        self.result = FaceResult(self.names, captured_at)

    def detect(self, image):
        self.analysed += 1
        return Detection(self.hand, ((1, 1, 5, 5),) if self.hand is not None else ())

    def sms(self, *args):
        self.sent.append(args)

    call = sms

    def record(self, event):
        self.logged.append(event)

    def run(self, seconds, frames=True):
        for _ in range(int(seconds * 10)):
            self.now += 0.1
            if frames:
                self.number += 1
                self.frame = Frame(self.number, IMAGE, self.now)
            self.asking_camera = True
            self.session.step()


def test_session_end_to_end():
    world = World()
    world.hand, world.names = probs("ThumbsUp"), ("Alex",)
    world.run(5)
    assert world.engine.armed
    world.hand, world.names = None, ("Unknown",)
    world.run(5)
    assert len(world.sent) == 3
    armed = world.logged[0]
    assert armed.confidence == pytest.approx(0.96)
    # Seen from the first frame, although the filter only accepted it on the fifth.
    assert armed.onset == pytest.approx(0.1)
    assert world.session.performance.frames == 100


def test_session_processes_each_frame_once():
    world = World()
    world.run(0.1)
    world.run(1, frames=False)
    assert world.analysed == 1


def test_camera_loss_restarts_the_hold():
    world = World()
    world.hand = probs("Help")
    world.run(3)
    assert world.sent == []
    world.run(3, frames=False)
    assert world.session.lost
    world.run(2)
    assert world.sent == [] and not world.session.lost
    world.run(2)
    assert len(world.sent) == 1


def test_session_without_recognition():
    world = World(recognise=False)
    world.hand = probs("ThumbsUp")
    world.run(8)
    assert not world.engine.armed and world.logged[-1].event_type == "ModeOnDenied"
