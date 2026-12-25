"""Mode, data access and the shared camera worker. Demo and live data never meet."""
import json
import random
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import streamlit as st

from safehomecam.config import ROOT, load_config
from safehomecam.events import UNKNOWN, EventEngine, FaceResult
from safehomecam.notifications import LocalNotifier
from safehomecam.performance import ResourceSampler
from safehomecam.simulation import simulated_store
from safehomecam.storage import EventRecorder, EventStore

PAGES = {}  # name -> st.Page, filled by app.py
RESULTS = ROOT / "docs" / "results"


@st.cache_resource
def config():
    return load_config()


@st.cache_resource
def _sampler():
    return ResourceSampler()


@st.cache_data(ttl=3)
def resources():
    """(CPU % of the whole computer, RAM MB) of the dashboard, right now."""
    return _sampler()()


@st.cache_data
def results(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def is_demo():
    return config().demo_only or st.session_state.get("mode", "Demo") == "Demo"


def service():
    """The one camera worker of this program. Creating it does not touch the camera."""
    from safehomecam import live

    if not hasattr(live, "dashboard_service"):
        live.dashboard_service = live.MonitorService()
    return live.dashboard_service


def running_service():
    """The worker if the camera is in use by any browser tab, without loading anything."""
    live = sys.modules.get("safehomecam.live")
    found = getattr(live, "dashboard_service", None)
    return found if found is not None and found.state != "off" else None


@contextmanager
def store():
    """This visitor's in-memory demo history, or the local database in live mode."""
    if is_demo():
        if "demo_store" not in st.session_state:
            st.session_state.demo_store = simulated_store(any_thread=True)
        yield st.session_state.demo_store
        return
    with EventStore(config().database_path, config().retention_days) as real:
        yield real


def events(**filters):
    with store() as source:
        return source.events(simulated=is_demo(), **filters)


def last_day(rows):
    from safehomecam.storage import utc_text

    start = utc_text(datetime.now(timezone.utc) - timedelta(days=1))
    return [row for row in rows if row["occurred_at"] >= start]


class DemoMonitor:
    """Plays invented gestures through the real event rules, on an invented clock."""

    def __init__(self, target):
        self._store = target
        self._now = 0.0
        self.engine = EventEngine("Owner", LocalNotifier(target),
                                  EventRecorder(target, simulated=True, clock=lambda: self._now + .06))
        self.count = 0
        self.last = None

    def play(self, gesture, view):
        """Hold a gesture (or none) for seven seconds. Returns the new event type or None.

        A visitor can cause two events: the gesture and "unknown person". Both are
        saved; the gesture is the one reported, as it is what was asked for.
        """
        names = {"Owner": ("Owner",), "Visitor": (UNKNOWN,), "Nobody": ()}[view]
        confidence = random.uniform(0.88, 0.99)
        known = {event["id"] for event in self._store.events(limit=5)}
        self._now += 10  # past the cooldown
        start = self._now
        while self._now < start + 7:
            self.engine.update(gesture, FaceResult(names, self._now), self._now, confidence)
            self._now += 0.25
        new = [event["event_type"] for event in self._store.events(limit=5)
               if event["id"] not in known]
        happened = next((kind for kind in new if kind != "UnknownPerson"), new[0] if new else None)
        self.count += 1
        self.last = {"gesture": gesture, "view": view, "confidence": confidence, "event": happened}
        return happened


def demo_monitor():
    with store() as source:
        if "demo_monitor" not in st.session_state:
            st.session_state.demo_monitor = DemoMonitor(source)
    return st.session_state.demo_monitor


def reset_demo():
    for name in ("demo_store", "demo_monitor"):
        st.session_state.pop(name, None)


def armed():
    if is_demo():
        found = st.session_state.get("demo_monitor")
        return bool(found and found.engine.armed)
    worker = running_service()
    return bool(worker and worker.status().get("armed"))
