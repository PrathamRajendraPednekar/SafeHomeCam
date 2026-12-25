"""Local SQLite event history. Holds no names, faces, phone numbers or images."""
import csv
import io
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from .events import EVENT_TYPES

MODES = ("normal", "safehouse")
REVIEWS = ("unreviewed", "correct", "false_alarm")
EVENT_COLUMNS = ("id", "occurred_at", "event_type", "confidence", "latency_ms",
                 "confirmation_ms", "mode", "review", "simulated")
CHANNELS = ("sms", "call")
RECIPIENTS = ("owner", "secondary")
SESSION_METRICS = ("monitored_seconds", "frames", "fps", "inference_count", "inference_mean_ms",
                   "inference_median_ms", "inference_p95_ms", "cpu_percent", "ram_mb")


def _one_of(values):
    return "IN (" + ", ".join(f"'{value}'" for value in values) + ")"


# The CHECK rules stop free text, and so personal details, from being stored.
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type {_one_of(EVENT_TYPES)}),
    confidence REAL CHECK (confidence BETWEEN 0 AND 1),
    latency_ms REAL,
    confirmation_ms REAL,
    mode TEXT NOT NULL CHECK (mode {_one_of(MODES)}),
    review TEXT NOT NULL DEFAULT 'unreviewed' CHECK (review {_one_of(REVIEWS)}),
    simulated INTEGER NOT NULL DEFAULT 0 CHECK (simulated IN (0, 1))
);
CREATE INDEX IF NOT EXISTS events_by_time ON events (occurred_at);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    simulated INTEGER NOT NULL DEFAULT 0 CHECK (simulated IN (0, 1)),
    {", ".join(f"{name} REAL" for name in SESSION_METRICS)}
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    channel TEXT NOT NULL CHECK (channel {_one_of(CHANNELS)}),
    recipient TEXT NOT NULL CHECK (recipient {_one_of(RECIPIENTS)}),
    message TEXT NOT NULL CHECK (length(message) <= 160),
    status TEXT NOT NULL DEFAULT 'simulated' CHECK (status = 'simulated')
);
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def utc_text(moment):
    """Fixed-width UTC text, so that text order is time order."""
    if moment.tzinfo is None:
        raise ValueError("a time zone is required")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def from_text(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def _now():
    return datetime.now(timezone.utc)


class EventStore:
    """Use from one thread at a time. retention_days=0 keeps everything.

    A retention period saved with set_retention() replaces the one passed in.
    """

    def __init__(self, path=":memory:", retention_days=0, now=_now, any_thread=False):
        if path != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self._now = now
        self._db = sqlite3.connect(path, check_same_thread=not any_thread)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA secure_delete = ON")  # overwrite deleted rows on disk
        self._db.executescript(SCHEMA)
        self.retention_days = int(self.setting("retention_days", retention_days))
        self.purge()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self._db.close()

    # ---- events ----

    def add(self, event_type, occurred_at=None, confidence=None, latency_ms=None,
            confirmation_ms=None, mode="normal", review="unreviewed", simulated=False):
        with self._db:
            return self._db.execute(
                "INSERT INTO events (occurred_at, event_type, confidence, latency_ms, "
                "confirmation_ms, mode, review, simulated) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (utc_text(occurred_at or self._now()), event_type, confidence, latency_ms,
                 confirmation_ms, mode, review, int(simulated))).lastrowid

    @staticmethod
    def _where(event_type=None, review=None, mode=None, simulated=None, since=None, until=None,
               min_confidence=None, search=None):
        """since is inclusive, until exclusive. search matches type, mode or review."""
        tests = [("event_type = ?", event_type), ("review = ?", review), ("mode = ?", mode),
                 ("simulated = ?", None if simulated is None else int(simulated)),
                 ("occurred_at >= ?", since and utc_text(since)),
                 ("occurred_at < ?", until and utc_text(until)),
                 ("confidence >= ?", min_confidence)]
        clauses = [clause for clause, value in tests if value is not None]
        values = [value for _, value in tests if value is not None]
        for word in (search or "").split():
            clauses.append("instr(lower(event_type || ' ' || mode || ' ' || review), ?) > 0")
            values.append(word.lower())
        return (" WHERE " + " AND ".join(clauses) if clauses else ""), values

    def events(self, limit=None, offset=0, **filters):
        """Matching events, newest first, as dictionaries."""
        where, values = self._where(**filters)
        rows = self._db.execute(
            f"SELECT {', '.join(EVENT_COLUMNS)} FROM events{where} "
            "ORDER BY occurred_at DESC, id DESC LIMIT ? OFFSET ?",
            [*values, -1 if limit is None else limit, offset])
        return [{**dict(row), "simulated": bool(row["simulated"])} for row in rows]

    def count(self, **filters):
        where, values = self._where(**filters)
        return self._db.execute(f"SELECT count(*) FROM events{where}", values).fetchone()[0]

    def review(self, event_id, status):
        if status not in REVIEWS:
            raise ValueError("review must be one of: " + ", ".join(REVIEWS))
        with self._db:
            return self._db.execute("UPDATE events SET review = ? WHERE id = ?",
                                    (status, event_id)).rowcount == 1

    def delete(self, ids):
        with self._db:
            return sum(self._db.execute("DELETE FROM events WHERE id = ?", (i,)).rowcount
                       for i in ids)

    def delete_before(self, moment):
        """Delete older events, notifications, and sessions that ended before then."""
        with self._db:
            deleted = self._db.execute("DELETE FROM events WHERE occurred_at < ?",
                                       (utc_text(moment),)).rowcount
            self._db.execute("DELETE FROM sessions WHERE updated_at < ?", (utc_text(moment),))
            self._db.execute("DELETE FROM notifications WHERE occurred_at < ?", (utc_text(moment),))
        return deleted

    def delete_all(self):
        with self._db:
            deleted = self._db.execute("DELETE FROM events").rowcount
            self._db.execute("DELETE FROM sessions")
            self._db.execute("DELETE FROM notifications")
        return deleted

    def purge(self):
        """Apply the retention period. Returns the number of events deleted."""
        if not self.retention_days:
            return 0
        return self.delete_before(self._now() - timedelta(days=self.retention_days))

    def csv_text(self, **filters):
        """Matching events as CSV text, and how many there are."""
        events = self.events(**filters)
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, EVENT_COLUMNS)
        writer.writeheader()
        writer.writerows(events)
        return output.getvalue(), len(events)

    def export_csv(self, path, **filters):
        text, count = self.csv_text(**filters)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
        return count

    # ---- simulated notifications ----

    def add_notification(self, channel, recipient, message, occurred_at=None):
        with self._db:
            return self._db.execute(
                "INSERT INTO notifications (occurred_at, channel, recipient, message) "
                "VALUES (?, ?, ?, ?)",
                (utc_text(occurred_at or self._now()), channel, recipient, message)).lastrowid

    def notifications(self, limit=50):
        return [dict(row) for row in self._db.execute(
            "SELECT * FROM notifications ORDER BY occurred_at DESC, id DESC LIMIT ?", (limit,))]

    # ---- settings ----

    def setting(self, name, default=None):
        row = self._db.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
        return default if row is None else row["value"]

    def set_setting(self, name, value):
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, str(value)))

    def set_retention(self, days):
        """Save the period and apply it now. Returns the number of events deleted."""
        if not 0 <= int(days) <= 3650:
            raise ValueError("retention must be from 0 to 3650 days")
        self.set_setting("retention_days", int(days))
        self.retention_days = int(days)
        return self.purge()

    # ---- monitoring sessions ----

    def start_session(self, started_at=None, simulated=False):
        started = utc_text(started_at or self._now())
        with self._db:
            return self._db.execute(
                "INSERT INTO sessions (started_at, updated_at, simulated) VALUES (?, ?, ?)",
                (started, started, int(simulated))).lastrowid

    def update_session(self, session_id, metrics, updated_at=None):
        names = [name for name in SESSION_METRICS if name in metrics]
        with self._db:
            self._db.execute(
                f"UPDATE sessions SET {''.join(f'{name} = ?, ' for name in names)}updated_at = ? "
                "WHERE id = ?", [*(metrics[name] for name in names),
                                 utc_text(updated_at or self._now()), session_id])

    def sessions(self, simulated=None):
        where, values = ("", []) if simulated is None else (" WHERE simulated = ?", [int(simulated)])
        return [dict(row) for row in
                self._db.execute(f"SELECT * FROM sessions{where} ORDER BY started_at", values)]


class EventRecorder:
    """Saves engine events. A storage problem never stops monitoring."""

    def __init__(self, store, simulated=False, clock=time.perf_counter):
        self._store = store
        self._simulated = simulated
        self._clock = clock

    def record(self, event):
        latency = max(0.0, self._clock() - event.captured_at) * 1000
        waited = None if event.onset is None else (event.captured_at - event.onset) * 1000
        try:
            self._store.add(event.event_type, confidence=event.confidence, latency_ms=latency,
                            confirmation_ms=None if waited is None else waited + latency,
                            mode="safehouse" if event.armed else "normal",
                            simulated=self._simulated)
        except sqlite3.Error as error:
            print(f"[HISTORY] could not save event: {type(error).__name__}")
