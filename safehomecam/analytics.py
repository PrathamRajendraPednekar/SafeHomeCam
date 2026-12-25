"""Reusable summaries of stored events. Takes plain dictionaries from EventStore.

A metric without enough evidence is {"value": None, "reason": "..."}, never a guess.
"""
from collections import Counter
from datetime import timedelta

from .events import EVENT_TYPES, GESTURE_OF
from .performance import summarize
from .storage import from_text

MIN_REVIEWED = 20
MIN_HOURS = 8


def _metric(value, reason=None):
    return {"value": None if reason else round(value, 4), "reason": reason}


def event_counts(events):
    counts = Counter(event["event_type"] for event in events)
    return {name: counts[name] for name in EVENT_TYPES}


def gesture_distribution(events):
    """Count and share of each confirmed gesture, including refused mode changes."""
    counts = Counter(GESTURE_OF[event["event_type"]] for event in events
                     if event["event_type"] in GESTURE_OF)
    total = sum(counts.values())
    return {name: {"count": counts[name], "share": round(counts[name] / total, 4) if total else 0.0}
            for name in sorted(set(GESTURE_OF.values()))}


def activity_timeline(events, bucket="day", tz=None):
    """[{start, count}] in local time (or tz), with empty buckets included."""
    if bucket not in ("hour", "day"):
        raise ValueError("bucket must be 'hour' or 'day'")
    if not events:
        return []
    times = [from_text(event["occurred_at"]) for event in events]

    def label(moment):
        return moment.astimezone(tz).strftime("%Y-%m-%d" if bucket == "day" else "%Y-%m-%d %H:00")

    counts = Counter(map(label, times))
    # Stepping by the hour in UTC visits every local hour and day, even across clock changes.
    moment, labels = min(times), []
    while moment < max(times):
        labels.append(label(moment))
        moment += timedelta(hours=1)
    labels.append(label(max(times)))
    return [{"start": name, "count": counts[name]} for name in dict.fromkeys(labels)]


def hourly_pattern(events, tz=None):
    """7 rows (Monday first) of 24 counts, in local time or tz."""
    grid = [[0] * 24 for _ in range(7)]
    for event in events:
        moment = from_text(event["occurred_at"]).astimezone(tz)
        grid[moment.weekday()][moment.hour] += 1
    return grid


def confidence_histogram(events, low=0.5, width=0.05):
    """[{start, end, count}] for events that have a confidence."""
    bins = round((1 - low) / width)
    counts = [0] * bins
    for event in events:
        if event["confidence"] is not None:
            position = int((event["confidence"] - low) / width + 1e-9)
            counts[min(bins - 1, max(0, position))] += 1
    return [{"start": round(low + i * width, 4), "end": round(low + (i + 1) * width, 4),
             "count": count} for i, count in enumerate(counts)]


def insights(events, tz=None):
    """Short factual statements about the events. Says nothing without enough of them."""
    if len(events) < 10:
        return []
    found = []
    name, top = Counter(event["event_type"] for event in events).most_common(1)[0]
    found.append(("most_common", name, top / len(events)))
    hours = [sum(column) for column in zip(*hourly_pattern(events, tz))]
    start = max(range(24), key=lambda h: sum(hours[(h + i) % 24] for i in range(3)))
    share = sum(hours[(start + i) % 24] for i in range(3)) / len(events)
    found.append(("busiest_hours", (start, (start + 3) % 24), share))
    false = Counter(e["event_type"] for e in events if e["review"] == "false_alarm")
    if false:
        name, count = false.most_common(1)[0]
        found.append(("false_alarms", name, count))
    waiting = sum(event["review"] == "unreviewed" for event in events)
    if waiting:
        found.append(("unreviewed", waiting, waiting / len(events)))
    return found


def review_summary(events):
    counts = Counter(event["review"] for event in events)
    correct, false = counts["correct"], counts["false_alarm"]
    reviewed = correct + false
    missed = "Missed gestures are not recorded, so this needs a labelled test recording"
    return {
        "correct": correct, "false_alarm": false, "unreviewed": counts["unreviewed"],
        "false_alarms_by_type": dict(Counter(
            event["event_type"] for event in events if event["review"] == "false_alarm")),
        "precision_of_reviewed": _metric(
            correct / reviewed if reviewed else 0,
            None if reviewed >= MIN_REVIEWED else
            f"Needs {MIN_REVIEWED} reviewed events, has {reviewed}"),
        "recall": _metric(0, missed),
        "f1": _metric(0, missed),
    }


def false_alarms_per_hour(events, sessions):
    hours = sum(session["monitored_seconds"] or 0 for session in sessions) / 3600
    unreviewed = sum(event["review"] == "unreviewed" for event in events)
    false = sum(event["review"] == "false_alarm" for event in events)
    reason = None
    if hours < MIN_HOURS:
        reason = f"Needs {MIN_HOURS} monitored hours, has {hours:.1f}"
    elif unreviewed:
        reason = f"{unreviewed} event(s) have not been reviewed"
    return {**_metric(false / hours if hours else 0, reason), "monitored_hours": round(hours, 2)}


def performance_summary(events, sessions):
    """Averages over sessions are weighted by monitored time (or inference count).

    Medians cannot be combined, so median and p95 come from the latest session.
    """
    measured = [s for s in sessions if s["frames"]]

    def average(value, weight):
        rows = [(s[value], s[weight]) for s in measured if s[value] is not None and s[weight]]
        total = sum(w for _, w in rows)
        return round(sum(v * w for v, w in rows) / total, 2) if total else None

    latest = measured[-1] if measured else {}
    return {
        "sessions": len(measured),
        "fps_mean": average("fps", "monitored_seconds"),
        "inference_mean_ms": average("inference_mean_ms", "inference_count"),
        "latest_inference_median_ms": latest.get("inference_median_ms"),
        "latest_inference_p95_ms": latest.get("inference_p95_ms"),
        "cpu_percent_mean": average("cpu_percent", "monitored_seconds"),
        "ram_mb_peak": max((s["ram_mb"] for s in measured if s["ram_mb"] is not None), default=None),
        "processing_latency_ms": summarize(
            e["latency_ms"] for e in events if e["latency_ms"] is not None),
        "confirmation_latency_ms": summarize(
            e["confirmation_ms"] for e in events if e["confirmation_ms"] is not None),
    }


def summary(store, simulated=False):
    """Everything a dashboard needs. Simulated and recorded data are never mixed."""
    events, sessions = store.events(simulated=simulated), store.sessions(simulated=simulated)
    return {
        "data_source": "SIMULATED" if simulated else "recorded",
        "total_events": len(events),
        "event_counts": event_counts(events),
        "gesture_distribution": gesture_distribution(events),
        "timeline_by_day": activity_timeline(events),
        "reviews": review_summary(events),
        "false_alarms_per_monitored_hour": false_alarms_per_hour(events, sessions),
        "performance": performance_summary(events, sessions),
    }
