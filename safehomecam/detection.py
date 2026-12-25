"""Local hand detection and gesture classification."""
import hashlib
from dataclasses import dataclass
from typing import Any, Optional

import cv2
import numpy as np

OFFSET = 20
SIZE = 300
INPUT = 224


def load_labels(path):
    """Read Teachable Machine labels ('0 Help' or 'Help'), one per line."""
    labels = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            number, _, rest = line.strip().partition(" ")
            labels.append(rest.strip() if rest and number.isdigit() else line.strip())
    return labels


def square_crop(frame, box):
    """Fit the hand region, centred, on a white SIZE x SIZE canvas."""
    x, y, w, h = box
    height, width = frame.shape[:2]
    crop = frame[max(0, y - OFFSET):min(height, y + h + OFFSET),
                 max(0, x - OFFSET):min(width, x + w + OFFSET)]
    if crop.size == 0 or w <= 0 or h <= 0:
        return None
    canvas = np.full((SIZE, SIZE, 3), 255, np.uint8)
    # Same scaling as the training images: based on the box, not the padded crop.
    if h > w:
        new_w = min(SIZE, max(1, int(np.ceil(SIZE / h * w))))
        gap = (SIZE - new_w) // 2
        canvas[:, gap:gap + new_w] = cv2.resize(crop, (new_w, SIZE))
    else:
        new_h = min(SIZE, max(1, int(np.ceil(SIZE / w * h))))
        gap = (SIZE - new_h) // 2
        canvas[gap:gap + new_h, :] = cv2.resize(crop, (SIZE, new_h))
    return canvas


def to_input(canvas):
    """Same preprocessing as cvzone's Classifier."""
    return (cv2.resize(canvas, (INPUT, INPUT)).astype(np.float32) / 127.0 - 1)[None]


class KerasModel:
    """The original model, loaded through cvzone."""

    name = "keras"

    def __init__(self, model_path, labels_path):
        from cvzone.ClassificationModule import Classifier

        self._model = Classifier(str(model_path), str(labels_path)).model

    def predict(self, canvas):
        return self._model.predict(to_input(canvas), verbose=0)[0]


class TFLiteModel:
    """The same weights converted by tools/convert_tflite.py."""

    name = "tflite"

    def __init__(self, path):
        import tensorflow as tf

        self._interpreter = tf.lite.Interpreter(model_path=str(path), num_threads=2)
        self._interpreter.allocate_tensors()
        self._input = self._interpreter.get_input_details()[0]["index"]
        self._output = self._interpreter.get_output_details()[0]["index"]

    def predict(self, canvas):
        self._interpreter.set_tensor(self._input, to_input(canvas))
        self._interpreter.invoke()
        return self._interpreter.get_tensor(self._output)[0]


def tflite_paths(model_path):
    """The converted model, and a file holding the hash of its source .h5."""
    return model_path.with_suffix(".tflite"), model_path.with_suffix(".tflite.source-sha256")


def tflite_is_current(model_path):
    converted, stamp = tflite_paths(model_path)
    return (converted.is_file() and stamp.is_file() and stamp.read_text().strip()
            == hashlib.sha256(model_path.read_bytes()).hexdigest())


def load_model(model_path, labels_path, backend="auto"):
    """Prefer an up-to-date TFLite model; fall back to Keras in 'auto' mode."""
    for path in (model_path, labels_path):
        if not path.is_file():
            raise FileNotFoundError(f"Missing model file: {path}")
    if backend != "keras":
        try:
            if not tflite_is_current(model_path):
                raise RuntimeError("TFLite model is missing or out of date; "
                                   "run: python tools/convert_tflite.py")
            return TFLiteModel(tflite_paths(model_path)[0])
        except Exception as error:
            if backend == "tflite":
                raise
            print(f"[MODEL] using Keras instead of TFLite ({error})")
    return KerasModel(model_path, labels_path)


@dataclass(frozen=True)
class Detection:
    probabilities: Any = None  # None when there is no single usable gesture
    boxes: tuple = ()
    ambiguous: bool = False
    canvas: Optional[Any] = None
    landmarks: tuple = ()  # per hand, 21 (x, y) points


def combine(predictions, threshold):
    """Merge per-hand predictions. Returns (probabilities or None, ambiguous)."""
    if not predictions:
        return None, False
    confident = [p for p in predictions if p.max() >= threshold]
    if not confident:
        return max(predictions, key=lambda p: p.max()), False
    if len({int(p.argmax()) for p in confident}) > 1:
        return None, True
    return np.mean(confident, axis=0), False


def is_other_pose(points):
    """True for a V sign or a pointing finger: index straight, ring and little finger folded.

    The model must always pick one of its five gestures and reads these as ThumbsUp. None of
    the five has this shape. points: 21 (x, y) landmarks; works at any size and rotation.
    """
    points = np.asarray(points, float)

    def distance(a, b):
        return float(np.linalg.norm(points[a] - points[b]))

    palm = max(distance(0, 9), distance(5, 17))

    def finger(knuckle):  # (reach past the middle joint, length), both relative
        return (distance(0, knuckle + 3) / max(distance(0, knuckle + 1), 1e-6),
                distance(knuckle, knuckle + 3) / max(palm, 1e-6))

    index, ring, little = finger(5), finger(13), finger(17)
    return (index[0] > 1.2 and index[1] > 0.6
            and all(reach < 1.0 and length < 0.5 for reach, length in (ring, little)))


class GestureDetector:
    MAX_HANDS = 2  # a second hand must be seen to know the input is ambiguous

    def __init__(self, model_path, labels_path, threshold=0.8, backend="auto"):
        self.model = load_model(model_path, labels_path, backend)
        self.labels = load_labels(labels_path)
        self.threshold = threshold
        from cvzone.HandTrackingModule import HandDetector

        self.hands = HandDetector(maxHands=self.MAX_HANDS)

    def detect(self, frame):
        # The model was trained on crops with landmarks drawn, so draw on a copy.
        hands, drawn = self.hands.findHands(frame.copy(), flipType=False)
        boxes = tuple(tuple(hand["bbox"]) for hand in hands)
        landmarks = tuple(tuple((p[0], p[1]) for p in hand["lmList"]) for hand in hands)
        crops = [crop for crop, points in zip((square_crop(drawn, box) for box in boxes), landmarks)
                 if crop is not None and not is_other_pose(points)]
        probabilities, ambiguous = combine(
            [self.model.predict(crop) for crop in crops], self.threshold)
        return Detection(probabilities, boxes, ambiguous, crops[0] if crops else None, landmarks)
