"""Measure the gesture model and event rules on labelled local images.

Usage: python tools/evaluate.py [--data DIR] [--held-out] [--relabel Unknown/5=ThumbsUp ...]
                                [--output FILE.json]

DIR has one folder per gesture, plus Unknown for any other pose. Files are hand
crops named Image_<unix time>.jpg, as in Data/. Only use images of people who
agreed to it. Nothing is uploaded; the output holds numbers and folder names only.
"""
import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np

from safehomecam.config import ROOT, load_config
from safehomecam.detection import load_labels, load_model
from safehomecam.evaluation import OTHER, event_metrics, frame_metrics, split_recordings

THRESHOLDS = (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99)


def load_recordings(folder, model, labels):
    recordings = []
    for truth in (*labels, OTHER):
        found = [(match, path) for path in sorted((folder / truth).glob("*.jpg"))
                 if (match := re.fullmatch(r"Image_(\d+(?:\.\d+)?)", path.stem))]
        if not found:
            continue
        with ThreadPoolExecutor(6) as pool:
            images = list(pool.map(lambda item: cv2.imread(str(item[1])), found))
        usable = [(float(match[1]), image) for (match, _), image in zip(found, images)
                  if image is not None]
        recordings += split_recordings(
            truth, truth, [model.predict(image) for _, image in usable], [t for t, _ in usable])
    return recordings


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=ROOT / "Data")
    parser.add_argument("--held-out", action="store_true",
                        help="these images were NOT used to train the model")
    parser.add_argument("--relabel", nargs="*", default=[], metavar="RECORDING=LABEL")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    config = load_config({})
    labels = load_labels(config.labels_path)
    model = load_model(config.model_path, config.labels_path)
    recordings = load_recordings(args.data, model, labels)
    if not recordings:
        sys.exit("No labelled images found.")
    by_name = {recording.name: recording for recording in recordings}
    for change in args.relabel:
        name, _, label = change.partition("=")
        if name not in by_name or label not in (*labels, OTHER):
            sys.exit(f"Cannot apply --relabel {change}")
        by_name[name].truth = label

    threshold = config.gesture_confidence
    report = {
        "evidence": ("held-out images" if args.held_out else
                     "TRAINING images for the gestures: not evidence of real-world accuracy"),
        "scope": "Starts from saved hand crops: camera, hand finding and faces are not tested",
        "model": model.name,
        "relabelled": args.relabel,
        "real_world_accuracy": {"value": None, "reason": "No labelled live recordings exist"},
        "default_threshold": threshold,
        "other_recordings": [
            {"recording": r.name, "frames": len(r.times), "counted_as": r.truth,
             "accepted_at_default": round(float((r.probabilities.max(1) >= threshold).mean()), 4),
             "mostly_seen_as": labels[int(np.bincount(r.probabilities.argmax(1)).argmax())]}
            for r in recordings if r.name.startswith(OTHER + "/")],
        "thresholds": [{"threshold": value, "frame_level": frame_metrics(recordings, labels, value),
                        "event_level": event_metrics(recordings, labels, value)}
                       for value in THRESHOLDS],
    }
    print(report["evidence"])
    print(f"{'':>5} | {'frame precision/recall':>22} {'other accepted':>14} | "
          f"{'events right/wrong/missed':>25}")
    for row in report["thresholds"]:
        frame, event = row["frame_level"], row["event_level"]
        counts = f"{event['true_positives']}/{event['false_positives']}/{event['missed']}"
        print(f"{row['threshold']:>5} | {frame['precision']!s:>13} {frame['recall']!s:>8} "
              f"{frame['other_acceptance_rate']!s:>14} | {counts:>25}")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
