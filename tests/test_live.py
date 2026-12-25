"""The camera worker and local video stream, with a fake camera and detector."""
import http.client
import socket
import time
from types import SimpleNamespace

import numpy as np
import pytest

from safehomecam import analytics
from safehomecam.camera import CameraStream
from safehomecam.config import load_config
from safehomecam.detection import Detection
from safehomecam.events import EventEngine
from safehomecam.live import MonitorService, apply_mask, render
from safehomecam.storage import EventStore

LABELS = ["Call", "Danger", "Help", "ThumbsDown", "ThumbsUp"]
SCENE = np.random.default_rng(0).integers(0, 255, (240, 320, 3), np.uint8)
HAND = Detection(np.array([0, 0, 1.0, 0, 0]), ((100, 80, 60, 70),),
                 landmarks=(tuple((100 + i, 80 + i) for i in range(21)),))


class Device:
    open_count = 0

    def __init__(self, index):
        Device.open_count += 1
        self.released = False
        devices.append(self)

    def isOpened(self):
        return True

    def read(self):
        time.sleep(0.005)
        return True, SCENE

    def release(self):
        self.released = True


devices = []


def wait_for(condition, seconds=10):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


@pytest.fixture
def real_sockets(monkeypatch):
    """Undo the network block for this computer only."""
    monkeypatch.undo()
    connect = socket.socket.connect

    def local_only(self, address):
        assert address[0] == "127.0.0.1"
        return connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)


@pytest.fixture
def config(tmp_path):
    return load_config({"DATABASE_PATH": str(tmp_path / "e.db"), "ENABLE_SOUND": "false",
                        "GESTURE_HOLD_SECONDS": "1"})


@pytest.fixture
def service():
    devices.clear()
    detector = SimpleNamespace(labels=LABELS, detect=lambda image: HAND,
                               model=SimpleNamespace(name="fake"))
    service = MonitorService(lambda index: CameraStream(index, Device), detector)
    yield service
    assert service.stop()


def test_camera_is_only_opened_by_start_and_released_by_stop(service, config):
    assert service.state == "off" and service.video_url is None and devices == []
    assert service.start(config)
    assert not service.start(config)  # one worker, however many tabs ask
    wait_for(lambda: service.status().get("label") == "Help")
    status = service.status()
    assert status["state"] == "active" and status["probabilities"]["Help"] == 1
    wait_for(lambda: service.status().get("notice") == "HELP triggered")
    assert service.stop()
    assert service.state == "off" and service.video_url is None
    assert len(devices) == 1 and devices[0].released
    with EventStore(config.database_path) as store:
        assert [e["event_type"] for e in store.events(simulated=False)] == ["Help"]
        assert [n["status"] for n in store.notifications()] == ["simulated"]
        assert store.sessions()[0]["frames"] > 0


def test_stop_while_loading_never_opens_the_camera(service, config, monkeypatch):
    monkeypatch.setattr("safehomecam.live.recognition_enabled",
                        lambda config: service._stop.wait(5) and False)
    service.start(config)
    assert service.stop()
    assert devices == []


def test_camera_stops_when_no_dashboard_is_open(service, config):
    service.VIEWER_TIMEOUT = 0.2
    service.start(config)
    wait_for(lambda: not service.running)
    assert "no dashboard" in service.message and devices[0].released


def test_camera_error_is_reported(service, config, monkeypatch):
    monkeypatch.setattr(Device, "isOpened", lambda self: False)
    service.start(config)
    wait_for(lambda: service.state == "error")
    assert "CAMERA_INDEX" in service.message


def get(url, host=None):
    connection = http.client.HTTPConnection("127.0.0.1", int(url.split(":")[2].split("/")[0]),
                                            timeout=5)
    connection.request("GET", "/" + url.rsplit("/", 1)[1], headers={"Host": host} if host else {})
    return connection.getresponse()


def test_video_needs_the_secret_address_and_ends_on_stop(real_sockets, service, config):
    service.start(config)
    wait_for(lambda: service.video_url)
    url = service.video_url
    assert get(url.rsplit("/", 1)[0] + "/guess").status == 404
    assert get(url, host="evil.example:80").status == 404
    response = get(url)
    assert response.status == 200
    assert b"image/jpeg" in response.read(200)
    service.stop()
    response.read()  # returns because the stream was closed
    assert get(url).status == 404


def test_masks_hide_the_scene():
    assert (apply_mask(SCENE, HAND, "off") == SCENE).all()
    empty = apply_mask(SCENE, None, "landmarks")
    assert len(np.unique(empty.reshape(-1, 3), axis=0)) == 1
    hidden = apply_mask(SCENE, HAND, "surroundings")
    assert (hidden[80:150, 100:160] == SCENE[80:150, 100:160]).all()
    assert hidden[:50].std() < SCENE[:50].std() / 2
    # No hand in this frame: nothing at all is shown.
    assert not (apply_mask(SCENE, None, "surroundings")[80:150, 100:160]
                == SCENE[80:150, 100:160]).all()


def test_overlay_never_changes_the_camera_frame():
    before = SCENE.copy()
    engine = EventEngine("", None, None)
    for mask in ("off", "surroundings", "landmarks"):
        assert render(SCENE, engine, HAND, "Help", 1.0, mask).shape == SCENE.shape
    assert (SCENE == before).all()


def test_saved_retention_replaces_the_configured_one(tmp_path):
    with EventStore(tmp_path / "e.db", 30) as store:
        store.set_retention(7)
        with pytest.raises(ValueError):
            store.set_retention(-1)
    with EventStore(tmp_path / "e.db", 30) as store:
        assert store.retention_days == 7


def test_pattern_histogram_and_insights():
    from datetime import timezone
    row = {"occurred_at": "2026-03-10T18:05:00.000000Z", "event_type": "Help",
           "confidence": 0.93, "review": "false_alarm"}
    grid = analytics.hourly_pattern([row], tz=timezone.utc)
    assert grid[1][18] == 1 and sum(map(sum, grid)) == 1  # a Tuesday
    bins = analytics.confidence_histogram([row, {**row, "confidence": 1.0},
                                           {**row, "confidence": None}])
    assert len(bins) == 10 and bins[8]["count"] == 1 and bins[9]["count"] == 1
    assert analytics.insights([row] * 9) == []
    found = {name: (what, value) for name, what, value in
             analytics.insights([row] * 10, tz=timezone.utc)}
    assert found["most_common"] == ("Help", 1) and found["false_alarms"] == ("Help", 10)
    assert found["busiest_hours"][0][0] in (16, 17, 18)
