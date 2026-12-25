import csv
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from safehomecam import analytics, history
from safehomecam.app import main
from safehomecam.config import load_config
from safehomecam.evaluation import (OTHER, Recording, event_metrics, frame_metrics, scores,
                                    split_recordings)
from safehomecam.events import EVENT_TYPES, Event
from safehomecam.performance import PerformanceMonitor, ResourceSampler, summarize
from safehomecam.simulation import simulated_store
from safehomecam.storage import EVENT_COLUMNS, EventRecorder, EventStore, utc_text

NOW = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
LABELS = ["Call", "Danger", "Help", "ThumbsDown", "ThumbsUp"]


def ago(**kwargs):
    return NOW - timedelta(**kwargs)


@pytest.fixture
def store():
    with EventStore(now=lambda: NOW) as store:
        store.add("Help", ago(days=3), confidence=0.95, latency_ms=50, confirmation_ms=3200)
        store.add("Danger", ago(days=2), confidence=0.82, mode="safehouse", review="false_alarm")
        store.add("UnknownPerson", ago(hours=1), mode="safehouse", review="correct")
        store.add("Help", ago(hours=2), confidence=0.9, simulated=True)
        yield store


# ---- storage ----

@pytest.mark.parametrize("filters,ids", [
    ({}, [3, 4, 2, 1]),
    ({"simulated": False}, [3, 2, 1]),
    ({"event_type": "Help"}, [4, 1]),
    ({"mode": "safehouse", "review": "correct"}, [3]),
    ({"since": ago(days=2)}, [3, 4, 2]),
    ({"until": ago(days=2)}, [1]),
    ({"min_confidence": 0.9}, [4, 1]),
    ({"search": "DANGER false"}, [2]),
    ({"search": "%"}, []),
    ({"search": "' OR 1=1 --"}, []),
])
def test_filtering_and_search(store, filters, ids):
    assert [event["id"] for event in store.events(**filters)] == ids
    assert store.count(**filters) == len(ids)


def test_paging(store):
    assert [e["id"] for e in store.events(limit=2, offset=1)] == [4, 2]


def test_time_zones_are_normalised(store):
    india = timezone(timedelta(hours=5, minutes=30))
    event_id = store.add("Call", datetime(2026, 3, 10, 17, 30, tzinfo=india))
    assert store.events(limit=1)[0]["id"] == event_id
    assert store.events(limit=1)[0]["occurred_at"].startswith("2026-03-10T12:00:00")
    with pytest.raises(ValueError):
        store.add("Call", datetime(2026, 3, 10))


def test_review(store):
    assert store.review(1, "false_alarm")
    assert store.count(review="false_alarm") == 2
    assert not store.review(99, "correct")
    with pytest.raises(ValueError):
        store.review(1, "maybe")


def test_deletion_never_reuses_ids(store):
    assert store.delete([3, 4, 99]) == 2
    assert store.add("Call", NOW) == 5
    assert store.delete_all() == 3 and store.count() == 0


def test_retention(tmp_path):
    path = tmp_path / "events.db"
    with EventStore(path, now=lambda: NOW) as store:
        store.add("Help", ago(days=31))
        store.add("Help", ago(days=29))
        old = store.start_session(ago(days=40))
        store.update_session(old, {"frames": 5}, ago(days=39))
        assert store.purge() == 0  # 0 days = keep everything
        assert store.count() == 2
    with EventStore(path, retention_days=30, now=lambda: NOW) as store:
        assert store.count() == 1 and store.sessions() == []


def test_free_text_and_bad_values_cannot_be_stored(store):
    for values in ({"event_type": "Alex"}, {"event_type": "Help", "mode": "Alex"},
                   {"event_type": "Help", "review": "Alex"},
                   {"event_type": "Help", "confidence": 1.5}):
        with pytest.raises(sqlite3.IntegrityError):
            store.add(**values)
    assert not {"name", "face", "image", "frame"} & set(EVENT_COLUMNS)


def test_csv_export(store, tmp_path):
    path = tmp_path / "out" / "events.csv"
    assert store.export_csv(path, simulated=False) == 3
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert tuple(rows[0]) == EVENT_COLUMNS and [row["id"] for row in rows] == ["3", "2", "1"]


def test_recorder_measures_latency_and_survives_storage_errors(store, capsys):
    recorder = EventRecorder(store, clock=lambda: 103.05)
    recorder.record(Event("Help", 103.0, 99.9, 0.9, True))
    saved = store.events(limit=1)[0]
    assert saved["latency_ms"] == pytest.approx(50)
    assert saved["confirmation_ms"] == pytest.approx(3150)
    assert saved["mode"] == "safehouse" and saved["review"] == "unreviewed"
    recorder.record(Event("NotAType", 103.0, None, None, False))
    assert "could not save" in capsys.readouterr().out


# ---- command line ----

def test_event_commands(tmp_path, monkeypatch, capsys):
    path = tmp_path / "events.db"
    monkeypatch.setattr("safehomecam.app.load_config",
                        lambda: load_config({"DATABASE_PATH": str(path)}))
    with EventStore(path) as store:
        store.add("Help")
        store.add("Call")
    assert main(["events", "review", "1", "false_alarm"]) == 0
    assert main(["events", "review", "9", "correct"]) == 1
    assert main(["events", "list", "--review", "false_alarm"]) == 0
    output = capsys.readouterr().out
    assert "Help" in output and "Call" not in output
    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    assert main(["events", "delete", "--all"]) == 1
    monkeypatch.setattr("builtins.input", lambda prompt: "DELETE")
    assert main(["events", "delete", "--id", "1"]) == 0
    with EventStore(path) as store:
        assert [event["event_type"] for event in store.events()] == ["Call"]
    assert main(["stats", "--output", str(tmp_path / "s.json")]) == 0
    assert json.loads((tmp_path / "s.json").read_text())["total_events"] == 1


def test_demo_statistics_never_open_the_real_database(tmp_path, capsys):
    config = load_config({"DATABASE_PATH": str(tmp_path / "real.db")})

    class Args:
        demo, output = True, None

    history.run_stats(config, Args)
    assert json.loads(capsys.readouterr().out)["data_source"] == "SIMULATED"
    assert not (tmp_path / "real.db").exists()


# ---- analytics ----

def test_counts_and_distribution(store):
    store.add("ModeOnDenied", NOW)
    events = store.events(simulated=False)
    counts = analytics.event_counts(events)
    assert set(counts) == set(EVENT_TYPES) and counts["Help"] == 1 and counts["Call"] == 0
    shares = analytics.gesture_distribution(events)
    assert shares["ThumbsUp"] == {"count": 1, "share": 0.3333}  # UnknownPerson is no gesture
    assert analytics.gesture_distribution([])["Help"] == {"count": 0, "share": 0.0}


def test_timeline_includes_empty_buckets(store):
    events = store.events(simulated=False)
    days = analytics.activity_timeline(events, tz=timezone.utc)
    assert [day["count"] for day in days] == [1, 1, 0, 1]
    assert days[0]["start"] == "2026-03-07"
    hours = analytics.activity_timeline(events, "hour", tz=timezone.utc)
    assert len(hours) == 72 and sum(hour["count"] for hour in hours) == 3
    assert analytics.activity_timeline([]) == []


def test_review_metrics_need_evidence():
    events = [{"event_type": "Help", "review": "correct"}] * 15
    events += [{"event_type": "Call", "review": "false_alarm"}] * 4
    result = analytics.review_summary(events)
    assert result["precision_of_reviewed"]["value"] is None
    assert "has 19" in result["precision_of_reviewed"]["reason"]
    result = analytics.review_summary(events + [{"event_type": "Call", "review": "false_alarm"}])
    assert result["precision_of_reviewed"] == {"value": 0.75, "reason": None}
    assert result["false_alarms_by_type"] == {"Call": 5}
    assert result["recall"]["value"] is None and result["f1"]["value"] is None


def test_false_alarm_rate_needs_hours_and_reviews():
    events = [{"review": "false_alarm"}, {"review": "correct"}]
    sessions = [{"monitored_seconds": 18000}, {"monitored_seconds": 18000}]
    assert analytics.false_alarms_per_hour(events, sessions)["value"] == 0.1
    assert analytics.false_alarms_per_hour(events, sessions[:1])["value"] is None
    unreviewed = events + [{"review": "unreviewed"}]
    assert analytics.false_alarms_per_hour(unreviewed, sessions)["value"] is None
    assert analytics.false_alarms_per_hour([], [])["value"] is None


def test_performance_is_weighted_by_time(store):
    for seconds, fps in ((100, 10), (300, 20)):
        session = store.start_session()
        store.update_session(session, {"monitored_seconds": seconds, "fps": fps, "frames": 1,
                                       "inference_median_ms": fps, "ram_mb": fps})
    store.start_session()  # crashed before saving anything
    result = analytics.performance_summary(store.events(), store.sessions())
    assert result["fps_mean"] == 17.5 and result["latest_inference_median_ms"] == 20
    assert result["ram_mb_peak"] == 20 and result["cpu_percent_mean"] is None
    assert result["confirmation_latency_ms"]["median"] == 3200


def test_simulated_history_is_labelled_and_separate():
    with simulated_store(now=NOW) as store:
        assert store.count() == store.count(simulated=True) > 40
        assert store.notifications() and store.events(limit=1)[0]["occurred_at"] < utc_text(NOW)
        assert analytics.summary(store, simulated=True)["data_source"] == "SIMULATED"
        assert analytics.summary(store)["total_events"] == 0


# ---- performance ----

def test_summarize():
    assert summarize([]) == {"count": 0, "mean": None, "median": None, "p95": None}
    assert summarize(range(1, 101)) == {"count": 100, "mean": 50.5, "median": 50.5, "p95": 95.05}


def test_monitor_ignores_camera_outages():
    readings = iter([(10, 500), (20, 700), (30, 600), (40, 650)])
    monitor = PerformanceMonitor(lambda: next(readings))
    for step in range(101):
        monitor.frame(step / 10)
    for step in range(51):
        monitor.frame(100 + step / 10)
    monitor.inference(5)
    result = monitor.snapshot()
    assert result["monitored_seconds"] == pytest.approx(15) and result["fps"] == 10
    assert result["cpu_percent"] == 25 and result["ram_mb"] == 700


def test_empty_monitor_and_real_sampler():
    empty = PerformanceMonitor().snapshot()
    assert empty["fps"] is None and empty["cpu_percent"] is None
    cpu, ram = ResourceSampler()()
    assert 0 <= cpu <= 110 and ram > 1


# ---- evaluation ----

def recording(truth, seen, confidence=0.95, seconds=4.0):
    count = int(seconds * 10) + 1
    values = np.full((count, 5), (1 - confidence) / 4)
    values[:, LABELS.index(seen)] = confidence
    return Recording(f"{truth}/1", truth, values, 1000 + np.arange(count) / 10)


def test_scores():
    assert scores(3, 1, 2) == {"true_positives": 3, "false_positives": 1, "missed": 2,
                               "precision": 0.75, "recall": 0.6, "f1": 0.6667}
    assert scores(0, 0, 0)["precision"] is None


def test_frame_and_event_levels_differ():
    flicker = recording(OTHER, "Help")
    flicker.probabilities[::4] = 0.2  # every fourth frame is undecided
    data = [recording("Help", "Help"), recording("Call", "Danger"), flicker]
    frames = frame_metrics(data, LABELS, 0.8)
    assert frames["true_positives"] == 41 and frames["missed"] == 41
    assert frames["other_accepted"] == 30 and frames["false_positives"] == 71
    events = event_metrics(data, LABELS, 0.8)
    assert (events["true_positives"], events["false_positives"], events["missed"]) == (1, 1, 1)
    assert [m["recording"] for m in events["mistakes"]] == ["Call/1"]


@pytest.mark.parametrize("gesture", LABELS)
def test_every_gesture_can_be_replayed(gesture):
    assert event_metrics([recording(gesture, gesture)], LABELS, 0.8)["f1"] == 1


def test_short_recordings_are_not_counted_as_missed():
    result = event_metrics([recording("Help", "Help", seconds=2)], LABELS, 0.8)
    assert result["too_short"] == 1 and result["missed"] == 0 and result["recall"] is None


def test_pause_at_the_start_shortens_the_usable_time():
    late = recording("Help", "Help", seconds=3.6)
    late.times[0] -= 0.5  # 4.1 s long, but the filter still needs frames after the pause
    assert event_metrics([late], LABELS, 0.8)["true_positives"] == 1
    short = recording("Help", "Help", seconds=3.3)
    assert event_metrics([short], LABELS, 0.8)["too_short"] == 1


def test_split_recordings():
    times = [5.0, 0.0, 0.1, 5.1, 0.2]
    parts = split_recordings("Help", "Help", np.eye(5), times)
    assert [(p.name, len(p.times)) for p in parts] == [("Help/1", 3), ("Help/2", 2)]
    assert parts[0].probabilities.argmax(1).tolist() == [1, 2, 4]
