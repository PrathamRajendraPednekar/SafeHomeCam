"""Dashboard entry point: navigation, top bar, camera watch and guided tour."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from dashboard import state, tour, ui
from dashboard.views import analytics, command, guide, history, live, performance, settings

STATIC = Path(__file__).parent / "static"
VIEWS = (  # section, key, title, icon, view
    ("Monitor", "command", "Command center", "home", command),
    ("Monitor", "live", "Live monitor", "videocam", live),
    ("Monitor", "history", "Event history", "history", history),
    ("Insight", "analytics", "Analytics", "bar_chart", analytics),
    ("Insight", "performance", "AI performance", "speed", performance),
    ("System", "settings", "Privacy and settings", "shield_lock", settings),
    ("System", "guide", "Help and guide", "help", guide),
)


def mode_changed():
    """Demo mode never runs next to the camera in the same tab."""
    worker = state.running_service()
    if st.session_state.mode == "Demo" and worker:
        worker.stop()
    st.session_state.pop("seen_event", None)


@st.fragment(run_every=2)
def camera_watch(shown, page):
    """Keeps the camera chip true on every page, and tells the worker someone is here."""
    worker = state.running_service()
    now = worker.state if worker else "off"
    if worker:
        worker.touch()
    if now != shown:
        st.rerun()
    with st.container(horizontal=True, vertical_alignment="center", gap="small",
                      width="content"):
        if now in ("active", "lost"):
            text = "Camera on" if now == "active" else "Camera reconnecting"
            ui.html(ui.chip(text, kind="on", dot="live" if now == "active" else "warn"))
            # The live page has its own, larger stop button.
            if page != "live" and st.button("Stop camera", key="stop_camera_bar",
                                            icon=":material/videocam_off:"):
                worker.stop()
                st.rerun()
        elif now in ("starting", "stopping"):
            ui.html(ui.chip(f"Camera {now}", dot="warn"))
        else:
            ui.html(ui.chip("Camera off", "videocam_off"))
    if not state.is_demo():
        announce()


def announce():
    """Show a local alert for events that arrived since the last look."""
    latest = state.events(limit=5)
    newest = latest[0]["id"] if latest else 0
    seen = st.session_state.setdefault("seen_event", newest)
    for event in reversed([e for e in latest if e["id"] > seen]):
        label, icon, _, meaning = ui.EVENT[event["event_type"]]
        st.toast(f"**{label}**  \n{meaning}", icon=f":material/{icon}:", duration="long")
    st.session_state.seen_event = newest


def top_bar(title, page):
    with st.container(key="topbar", horizontal=True, vertical_alignment="center",
                      horizontal_alignment="distribute"):
        st.title(title, width="content", anchor=False)
        with st.container(horizontal=True, vertical_alignment="center", gap="small",
                          width="content", key="topbar_status"):
            if state.is_demo():
                ui.html(ui.chip("Demo, simulated data", "science", "demo"))
            else:
                ui.html(ui.chip("Live data", "database"))
            worker = state.running_service()
            if worker or not state.is_demo():
                camera_watch(worker.state if worker else "off", page)
            else:
                ui.html(ui.chip("Camera off", "videocam_off"))
            with state.store() as store:
                messages = store.notifications(limit=30)
            with st.popover("Notifications", icon=":material/notifications:", width="content"):
                ui.heading("Notifications", "External sending is disabled")
                kind = st.segmented_control("Show", ["All", "SMS", "Call"], default="All",
                                            key="notification_kind", label_visibility="collapsed")
                with st.container(height=340, border=False):
                    ui.notification_list([m for m in messages if kind in (None, "All")
                                          or m["channel"] == kind.lower()])


def main():
    st.set_page_config(page_title="SafeHomeCam", page_icon=str(STATIC / "mark.svg"),
                       layout="wide")
    ui.load_css()
    st.logo(str(STATIC / "logo.svg"), icon_image=str(STATIC / "mark.svg"), size="large")

    sections = {}
    for section, key, title, icon, view in VIEWS:
        page = st.Page(view.show, title=title, icon=f":material/{icon}:", url_path=key,
                       default=key == "command")
        state.PAGES[key] = page
        sections.setdefault(section, []).append(page)
    current = st.navigation(sections, expanded=True)
    key = next(k for k, page in state.PAGES.items() if page.title == current.title)

    with st.sidebar:
        if state.config().demo_only:
            st.caption("Demo version. The camera is not available here.")
        else:
            st.segmented_control("Mode", ["Demo", "Live"], default="Demo", key="mode",
                                 on_change=mode_changed, required=True, width="stretch",
                                 help="Demo uses simulated data and never opens the camera. "
                                      "Live uses the history stored on this computer.")
            st.caption("Simulated data. The camera cannot start." if state.is_demo()
                       else "Real data from this computer. The camera starts only when you ask.")

    top_bar(current.title, key)
    with st.container(key=f"page_{key}"):
        current.run()
    tour.show(key)


main()
