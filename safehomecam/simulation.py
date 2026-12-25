"""Invented history for demos. Every row is marked simulated; none of it is evidence."""
import random
from datetime import datetime, timedelta, timezone

from .events import EventEngine
from .storage import EventStore

KINDS = {"Help": 5, "Call": 5, "Danger": 2, "ModeOn": 7, "ModeOff": 7, "ModeOnDenied": 1,
         "ModeOffDenied": 1, "UnknownPerson": 3}
BUSY_HOURS = (7, 8, 8, 9, 12, 13, 17, 18, 18, 19, 19, 20, 21, 22)


class _Messages:
    """Stores the notifications that the real event rules produce for an event."""

    def __init__(self, store, moment):
        self.store, self.moment = store, moment

    def sms(self, recipient, message):
        self.store.add_notification("sms", recipient, message, self.moment)

    def call(self, recipient, message):
        self.store.add_notification("call", recipient, message, self.moment)

    def record(self, event):
        pass


def add_event(store, kind, moment, pick, review="unreviewed"):
    latency = pick.uniform(40, 90)
    store.add(kind, moment,
              confidence=None if kind == "UnknownPerson" else 1 - pick.betavariate(1.2, 6) * 0.2,
              latency_ms=latency, confirmation_ms=pick.uniform(3100, 3600) + latency,
              mode="safehouse" if kind in ("UnknownPerson", "ModeOn", "ModeOffDenied") else "normal",
              review=review, simulated=True)
    engine = EventEngine("", _Messages(store, moment), _Messages(store, moment))
    if kind in ("Help", "Call", "Danger"):
        engine._alert(kind, 0.0)
    elif kind == "UnknownPerson":
        engine._alert_unknown(0.0)


def simulated_store(days=14, now=None, seed=7, any_thread=False):
    """An in-memory EventStore with made-up events, notifications and sessions."""
    pick = random.Random(seed)
    now = now or datetime.now(timezone.utc)
    store = EventStore(any_thread=any_thread)
    moments = [now - timedelta(minutes=minutes) for minutes in (12, 47, 135, 260, 415)]
    for day in range(1, days):
        local = (now - timedelta(days=day)).astimezone()
        weekend = local.weekday() >= 5
        for _ in range(pick.randint(5, 9) if weekend else pick.randint(2, 6)):
            moments.append(local.replace(hour=pick.choice(BUSY_HOURS), minute=pick.randrange(60),
                                         second=pick.randrange(60)))
        session = store.start_session(local, simulated=True)
        fps, mean = pick.uniform(20, 25), pick.uniform(35, 45)
        store.update_session(session, {
            "monitored_seconds": 36000, "frames": int(36000 * fps), "fps": round(fps, 2),
            "inference_count": int(36000 * fps), "inference_mean_ms": mean,
            "inference_median_ms": mean - 1, "inference_p95_ms": mean + 9,
            "cpu_percent": pick.uniform(15, 25), "ram_mb": pick.uniform(800, 900),
        }, local)
    for moment in sorted(moments):
        kind = pick.choices(list(KINDS), list(KINDS.values()))[0]
        recent = now - moment < timedelta(days=2)
        review = "unreviewed" if recent and pick.random() < 0.7 else pick.choices(
            ("correct", "false_alarm", "unreviewed"), (16, 2, 1))[0]
        add_event(store, kind, moment, pick, review)
    return store
