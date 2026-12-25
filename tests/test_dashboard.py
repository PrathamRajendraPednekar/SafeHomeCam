"""Every dashboard page, in demo and live mode, without a camera or network."""
import sys

import pytest
from streamlit.testing.v1 import AppTest

from safehomecam.config import ROOT, load_config
from safehomecam.storage import EventStore

PAGES = ("command", "live", "history", "analytics", "performance", "settings", "guide")
SCRIPT = f"""
import importlib, sys
sys.path.insert(0, {str(ROOT)!r})
import streamlit as st
from dashboard import state
target = st.session_state.target
for name in {PAGES!r}:
    view = importlib.import_module("dashboard.views." + name)
    state.PAGES[name] = st.Page(view.show, title=name, url_path=name, default=name == target)
st.navigation(list(state.PAGES.values())).run()
"""


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    from dashboard import state

    config = load_config({"DATABASE_PATH": str(tmp_path / "live.db")})
    monkeypatch.setattr(state, "config", lambda: config)

    def no_camera(*args):
        raise AssertionError("camera opened in a test")

    monkeypatch.setattr("cv2.VideoCapture", no_camera)
    return config


def open_page(name, **session):
    app = AppTest.from_string(SCRIPT, default_timeout=30)
    app.session_state["target"] = name
    for key, value in session.items():
        app.session_state[key] = value
    app.run()
    assert not app.exception, app.exception[0].message
    return app


def text(app):
    return " ".join(item.value for item in app.markdown)


@pytest.mark.parametrize("name", PAGES)
@pytest.mark.parametrize("mode", ["Demo", "Live"])
def test_page_renders(name, mode, config):
    open_page(name, mode=mode)
    assert "twilio" not in sys.modules
    if mode == "Demo":
        assert not config.database_path.exists()  # the demo never touches real data


def test_app_starts_in_demo_mode():
    app = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert app.session_state["mode"] == "Demo"
    assert "Demo, simulated data" in text(app) and "Camera off" in text(app)


def test_demo_has_no_camera_button_and_live_does():
    assert "start_camera" not in {b.key for b in open_page("live").button}
    app = open_page("live", mode="Live")
    assert "start_camera" in {b.key for b in app.button}
    assert "Camera is off" in text(app)


def test_demo_gestures_follow_the_real_rules():
    app = open_page("live")
    store = app.session_state["demo_store"]
    before, messages = store.count(), len(store.notifications(limit=1000))
    app.button(key="play_visitor").click().run()
    assert store.count() == before and "SafeHouse mode is off" in text(app)
    app.button(key="play_ThumbsUp").click().run()
    assert store.events(limit=1)[0]["event_type"] == "ModeOn"
    app.button(key="play_visitor").click().run()
    newest = store.events(limit=1)[0]
    assert newest["event_type"] == "UnknownPerson" and newest["simulated"]
    assert len(store.notifications(limit=1000)) == messages + 3
    app.session_state["demo_view"] = "Visitor"
    app.run()
    app.button(key="play_ThumbsDown").click().run()
    # Both really happen: the refusal, and a stranger in view while armed.
    assert {e["event_type"] for e in store.events(limit=2)} == {"ModeOffDenied", "UnknownPerson"}
    assert app.session_state["demo_monitor"].last["event"] == "ModeOffDenied"
    assert app.session_state["demo_monitor"].engine.armed


def test_review_and_delete_one_live_event(config):
    with EventStore(config.database_path) as store:
        store.add("Help", confidence=0.9)
        store.add("Call", confidence=0.9)
    app = open_page("history", mode="Live")
    app.button(key="mark_false").click().run()
    assert not app.exception
    with EventStore(config.database_path) as store:
        assert [e["review"] for e in store.events()] == ["false_alarm", "unreviewed"]
    app.button(key="delete_one").click().run()
    with EventStore(config.database_path) as store:
        assert [e["event_type"] for e in store.events()] == ["Help"]


def test_live_history_never_shows_simulated_rows(config):
    with EventStore(config.database_path) as store:
        store.add("Help", simulated=True)
    assert "No matching events" in text(open_page("history", mode="Live"))


def test_delete_everything_needs_confirmation(config):
    with EventStore(config.database_path) as store:
        store.add("Help")
    app = open_page("settings", mode="Live")
    assert app.button(key="delete_settings").disabled
    app.checkbox(key="sure_settings").check().run()
    app.button(key="delete_settings").click().run()
    assert not app.exception
    with EventStore(config.database_path) as store:
        assert store.count() == 0


def test_retention_is_saved(config):
    app = open_page("settings", mode="Live")
    app.number_input(key="days_settings").set_value(7).run()
    app.button(key="save_settings").click().run()
    with EventStore(config.database_path, 30) as store:
        assert store.retention_days == 7


def test_performance_page_matches_saved_results_and_admits_gaps():
    shown = text(open_page("performance"))
    for value in ("7.5", "23.2", "3.23", "18", "851"):
        assert value in shown
    assert "Not real-world accuracy" in shown and "Unavailable" in shown
    assert "External notifications" in text(open_page("settings"))
    assert "Disabled" in text(open_page("settings"))


def test_dashboard_is_local_and_sends_no_usage_data():
    import tomllib

    settings = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert settings["server"]["address"] == "127.0.0.1"
    assert settings["browser"]["gatherUsageStats"] is False
    assert settings["runner"]["postScriptGC"] is False  # it stalls detection
