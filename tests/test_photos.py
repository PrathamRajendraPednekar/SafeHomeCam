"""The real detector on public test photos: gestures are read, other poses are not."""
import cv2
import numpy as np
import pytest

from safehomecam.config import ROOT, Config
from safehomecam.detection import GestureDetector, is_other_pose

SAMPLES = ROOT / "web" / "public" / "samples"


@pytest.fixture(scope="module")
def detector():
    config = Config()
    return GestureDetector(config.model_path, config.labels_path)


def frame(name):
    image = cv2.imread(str(SAMPLES / name))
    canvas = np.full((480, 640, 3), 235, np.uint8)
    left = (640 - image.shape[1]) // 2
    canvas[:image.shape[0], left:left + image.shape[1]] = image
    return canvas


@pytest.mark.parametrize("name, gesture", [("help.jpg", "Help"), ("thumbs-up.jpg", "ThumbsUp"),
                                           ("thumbs-down.jpg", "ThumbsDown")])
def test_gestures_are_recognised(detector, name, gesture):
    for _ in range(4):  # hand tracking settles over a few frames
        found = detector.detect(frame(name))
    assert detector.labels[found.probabilities.argmax()] == gesture
    assert found.probabilities.max() >= 0.8


def test_v_sign_is_seen_but_not_a_gesture(detector):
    for _ in range(4):
        found = detector.detect(frame("v-sign.jpg"))
    assert len(found.boxes) == 1 and found.probabilities is None
    assert is_other_pose(found.landmarks[0])


def test_drawn_gestures_are_never_rejected():
    from dashboard.hands import POINTS

    assert not any(is_other_pose(points) for points in POINTS.values())
