import cv2
import numpy as np
import pytest

from safehomecam import app
from safehomecam.camera import IntruderRecorder
from safehomecam.config import ROOT, load_config
from safehomecam.detection import load_labels, square_crop
from safehomecam.enrollment import enrolled_images, forget, person_folder, record_consent
from safehomecam.events import UNCERTAIN, UNKNOWN
from safehomecam.faces import FaceRecognizer


@pytest.fixture
def config(tmp_path):
    return load_config({"FACES_DIR": str(tmp_path / "faces")})


@pytest.fixture
def photos(tmp_path):
    folder = tmp_path / "photos"
    folder.mkdir()
    cv2.imwrite(str(folder / "a.jpg"), np.zeros((8, 8, 3), np.uint8))
    (folder / "notes.txt").write_text("x")
    return folder


def test_no_consent_stores_nothing(config, photos, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    assert app.enroll(config, "Alex", photos) == 1
    assert not config.faces_dir.exists()


def test_enroll_and_forget(config, photos, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "I CONSENT")
    assert app.enroll(config, "Alex", photos) == 0
    assert [(n, p.name) for n, p in enrolled_images(config.faces_dir)] == [("Alex", "a.jpg")]
    assert forget(config.faces_dir, "Alex") and not forget(config.faces_dir, "Alex")
    assert (photos / "a.jpg").exists()


def test_folder_without_consent_is_skipped(config):
    folder = record_consent(config.faces_dir, "Alex")
    cv2.imwrite(str(folder / "a.jpg"), np.zeros((8, 8, 3), np.uint8))
    (folder / "consent.json").unlink()
    assert list(enrolled_images(config.faces_dir)) == []


@pytest.mark.parametrize("name", ["", "..", "../x", "a/b", "a\\b", "C:x", "unknown", "x."])
def test_unsafe_names_rejected(tmp_path, name):
    with pytest.raises(ValueError):
        person_folder(tmp_path, name)


def test_recorder_off_by_default_and_bounded_when_on(tmp_path):
    frame = np.zeros((8, 8, 3), np.uint8)
    off = IntruderRecorder(tmp_path / "off", load_config({}).enable_recording)
    assert off.start(0) is False
    off.feed(frame, 0)
    assert not (tmp_path / "off").exists()
    on = IntruderRecorder(tmp_path / "on", True)
    assert on.start(0) is True
    for step in range(100):
        on.feed(frame, step / 10)
    assert len(list((tmp_path / "on").iterdir())) == 5


@pytest.mark.parametrize("box", [(50, 50, 40, 90), (50, 50, 90, 40), (-5, -5, 60, 60), (50, 50, 1, 150)])
def test_square_crop_shape(box):
    assert square_crop(np.zeros((240, 320, 3), np.uint8), box).shape == (300, 300, 3)


def test_square_crop_off_screen():
    assert square_crop(np.zeros((240, 320, 3), np.uint8), (900, 900, 10, 10)) is None


def test_labels_match_model_class_order():
    # Order verified by running the model on the original training folders.
    assert load_labels(ROOT / "Model" / "labels.txt") == [
        "Call", "Danger", "Help", "ThumbsDown", "ThumbsUp"]


def test_face_matching():
    recognizer = FaceRecognizer.__new__(FaceRecognizer)
    recognizer.names, recognizer.encodings = [], []
    assert recognizer.match(np.zeros(128)) == UNKNOWN
    recognizer.names, recognizer.encodings = ["Alex", "Sam"], [np.zeros(128), np.ones(128)]
    assert recognizer.match(np.full(128, 0.99)) == "Sam"
    assert recognizer.match(np.full(128, 0.5)) == UNKNOWN
    # Equally close to two different people: do not guess.
    recognizer.encodings = [np.zeros(128), np.full(128, 0.02)]
    assert recognizer.match(np.full(128, 0.01)) == UNCERTAIN
    # Two pictures of the same person are not a conflict.
    recognizer.names = ["Alex", "Alex"]
    assert recognizer.match(np.full(128, 0.01)) == "Alex"
