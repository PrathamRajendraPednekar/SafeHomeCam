"""Frame-level and event-level metrics for labelled recordings. No ML imports."""
from dataclasses import dataclass

import numpy as np

from .events import GESTURE_OF, EventEngine, FaceResult
from .stability import GestureFilter

OTHER = "Unknown"  # any pose that is not one of the model's gestures


@dataclass
class Recording:
    """Consecutive frames of one pose: the true label, class probabilities and times."""

    name: str
    truth: str
    probabilities: np.ndarray
    times: np.ndarray


def split_recordings(name, truth, probabilities, times, gap=1.0):
    """Split a folder of timestamped frames wherever capture paused."""
    order = np.argsort(times, kind="stable")
    probabilities, times = np.asarray(probabilities)[order], np.asarray(times)[order]
    pieces = np.split(np.arange(len(times)), np.where(np.diff(times) > gap)[0] + 1)
    return [Recording(f"{name}/{number}", truth, probabilities[piece], times[piece])
            for number, piece in enumerate(pieces, 1) if len(piece)]


def scores(true_positive, false_positive, missed):
    """Precision, recall and F1; None when undefined."""
    found, actual = true_positive + false_positive, true_positive + missed
    precision = true_positive / found if found else None
    recall = true_positive / actual if actual else None
    f1 = 2 * true_positive / (found + actual) if found + actual else None
    return {"true_positives": true_positive, "false_positives": false_positive, "missed": missed,
            **{name: None if value is None else round(value, 4)
               for name, value in (("precision", precision), ("recall", recall), ("f1", f1))}}


def frame_metrics(recordings, labels, threshold):
    """Each frame alone. A wrong class on a gesture frame is a false positive and a miss."""
    right = wrong = missed = other = other_accepted = 0
    for recording in recordings:
        best = recording.probabilities.argmax(1)
        accepted = recording.probabilities.max(1) >= threshold
        if recording.truth == OTHER:
            other += len(best)
            other_accepted += int(accepted.sum())
            continue
        correct = accepted & (best == labels.index(recording.truth))
        right += int(correct.sum())
        wrong += int((accepted & ~correct).sum())
        missed += int((~correct).sum())
    return {**scores(right, wrong + other_accepted, missed), "other_frames": other,
            "other_accepted": other_accepted,
            "other_acceptance_rate": round(other_accepted / other, 4) if other else None}


class _Events:
    """Collects engine events and swallows notifications."""

    def __init__(self):
        self.gestures = []

    def record(self, event):
        self.gestures.append(GESTURE_OF[event.event_type])

    def sms(self, *args):
        pass

    call = sms


def replay(recording, labels, threshold, frames=5, hold=3.0):
    """Gestures confirmed by the real filter and event rules for one recording."""
    found = _Events()
    engine = EventEngine("owner", found, found, hold=hold)
    gesture_filter = GestureFilter(labels, threshold, frames)
    start = recording.times[0]
    for probabilities, moment in zip(recording.probabilities, recording.times):
        now = float(moment - start)
        engine.update(gesture_filter.update(probabilities, now), FaceResult(("owner",), now), now)
    return found.gestures


def event_metrics(recordings, labels, threshold, frames=5, hold=3.0):
    """Each recording should give one event, or none for other poses.

    The hold starts once the filter has seen enough frames. Recordings that end before it
    could finish cannot trigger whatever the model says, so they are left out.
    """
    right = wrong = missed = skipped = 0
    seconds, mistakes = 0.0, []
    for recording in recordings:
        length = float(recording.times[-1] - recording.times[0])
        if (len(recording.times) < frames
                or recording.times[-1] - recording.times[frames - 1] < hold):
            skipped += 1
            continue
        found = replay(recording, labels, threshold, frames, hold)
        if recording.truth == OTHER:
            seconds += length
            expected = 0
        else:
            expected = min(1, found.count(recording.truth))
            missed += 1 - expected
        right += expected
        wrong += len(found) - expected
        if len(found) != expected or (recording.truth != OTHER and not expected):
            mistakes.append({"recording": recording.name, "truth": recording.truth,
                             "events": found})
    return {**scores(right, wrong, missed), "recordings": len(recordings) - skipped,
            "too_short": skipped, "other_seconds": round(seconds, 1), "mistakes": mistakes}
