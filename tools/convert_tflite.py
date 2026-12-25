"""Convert the Keras gesture model to TFLite, and keep it only if it agrees.

Usage: python tools/convert_tflite.py
Checks against local images in Data/ if present, otherwise random input.
"""
import hashlib
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np

from safehomecam.config import ROOT, load_config
from safehomecam.detection import KerasModel, TFLiteModel, tflite_paths

MAX_DIFFERENCE = 0.001


def samples(count=120):
    images = sorted((ROOT / "Data").glob("*/Image_*.jpg"))
    if images:
        chosen = random.Random(0).sample(images, min(count, len(images)))
        return "local images", [cv2.imread(str(path)) for path in chosen]
    noise = np.random.default_rng(0)
    return "random inputs", [noise.integers(0, 256, (300, 300, 3), np.uint8) for _ in range(count)]


def main():
    import tensorflow as tf

    config = load_config()
    keras = KerasModel(config.model_path, config.labels_path)
    output, stamp = tflite_paths(config.model_path)
    candidate = output.with_name("candidate.tflite")
    try:
        candidate.write_bytes(tf.lite.TFLiteConverter.from_keras_model(keras._model).convert())
        tflite = TFLiteModel(candidate)
        kind, images = samples()
        pairs = [(keras.predict(image), tflite.predict(image)) for image in images]
        same = sum(a.argmax() == b.argmax() for a, b in pairs)
        worst = max(float(np.abs(a - b).max()) for a, b in pairs)
        print(f"{same}/{len(pairs)} {kind} give the same class; largest difference {worst:.2g}")
        if same != len(pairs) or worst > MAX_DIFFERENCE:
            print("Outputs differ, so the TFLite model was not saved.")
            return 1
        del tflite  # Windows cannot replace a file that is still mapped
        output.write_bytes(candidate.read_bytes())
        stamp.write_text(hashlib.sha256(config.model_path.read_bytes()).hexdigest() + "\n")
        print(f"Saved {output.name}")
        return 0
    finally:
        try:
            candidate.unlink(missing_ok=True)
        except PermissionError:
            print(f"Delete {candidate} by hand; it is still in use.")


if __name__ == "__main__":
    sys.exit(main())
