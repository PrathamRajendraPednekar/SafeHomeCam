"""The optional guided tour: a small card that walks through the pages."""
import streamlit as st

from dashboard import state, ui

STEPS = (
    ("command", "Start here", "The command center shows whether the camera is on, what happened in "
     "the last 24 hours and anything that needs your attention."),
    ("live", "Try a gesture", "In demo mode, press a gesture to see it held, confirmed and logged. "
     "In live mode, this page has the camera preview and its start and stop buttons."),
    ("history", "Check what happened", "Select an event to see its details, then mark it as correct "
     "or as a false alarm. Reviews are what make the statistics meaningful."),
    ("analytics", "Look for patterns", "See when events happen, which gestures are used and how "
     "many alerts were false."),
    ("performance", "Know the limits", "Speed was measured with a simulated camera. Accuracy at "
     "home has not been measured, and this page says so."),
    ("settings", "Stay in control", "Choose how the video is masked, how long events are kept, and "
     "delete your data."),
)


def start():
    st.session_state.tour = 0
    st.switch_page(state.PAGES[STEPS[0][0]])


def show(page):
    step = st.session_state.get("tour")
    if step is None:
        return
    target, title, text = STEPS[step]
    with st.container(key="tour"):
        ui.html('<div class="dots">' + "".join(
            f'<i class="{"d" if i <= step else ""}"></i>' for i in range(len(STEPS))) + "</div>")
        ui.heading(title, f"{step + 1} of {len(STEPS)}")
        ui.note(text)
        go = None
        with st.container(horizontal=True, gap="small"):
            if page != target and st.button("Back to the tour", key="tour_return"):
                go = step
            if step and st.button("Previous", key="tour_back"):
                go = step - 1
            if step < len(STEPS) - 1:
                if st.button("Next", key="tour_next", type="primary"):
                    go = step + 1
            if st.button("Finish" if step == len(STEPS) - 1 else "End tour", key="tour_end"):
                st.session_state.tour = None
                st.rerun()
        if go is not None:
            st.session_state.tour = go
            st.switch_page(state.PAGES[STEPS[go][0]])
