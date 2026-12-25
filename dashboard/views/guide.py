"""Help and guide."""
import streamlit as st

from dashboard import state, tour, ui
from dashboard.hands import hand

GESTURES = (
    ("Help", "Open palm", "Plays an alarm and adds a simulated SMS to the owner."),
    ("Call", "Thumb and little finger out", "Adds a simulated call and SMS to the owner."),
    ("Danger", "Fist", "Plays an alarm and alerts the owner and the second contact."),
    ("ThumbsUp", "Thumb up", "Switches SafeHouse mode on. Only works for the enrolled owner, alone."),
    ("ThumbsDown", "Thumb down", "Switches SafeHouse mode off, with the same condition."),
)
PAGES = (
    ("command", "See the camera state, recent events and system health at a glance."),
    ("live", "Start and stop the camera, or play gestures in the demo."),
    ("history", "Search events, mark false alarms, export and delete."),
    ("analytics", "See when events happen and which gestures are used."),
    ("performance", "Check speed, test results and known limits."),
    ("settings", "Control video privacy, storage and deletion."),
)
WORDS = (
    ("Confidence", "How strongly the model prefers one gesture over the other four. It is not the "
     "chance of being right."),
    ("Frames per second", "How many pictures are checked each second. More means quicker reactions."),
    ("Latency", "The delay between the camera seeing something and the app acting on it."),
    ("Median and p95", "Half of the results are below the median. 95 of 100 are below the p95."),
    ("Precision", "Of the alerts raised, how many were right."),
    ("Recall", "Of the gestures made, how many were noticed."),
    ("F1", "One score that combines precision and recall. 1 is perfect."),
)
QUESTIONS = (
    ("Does my video leave this computer?", "No. Frames are processed here and shown only in this "
     "dashboard, which other devices cannot open."),
    ("Will it phone anyone?", "No. This version cannot send messages or make calls. It is a student "
     "project, so never rely on it in an emergency."),
    ("What is SafeHouse mode?", "While it is on, a person who is not enrolled raises an alert after "
     "being seen for three seconds."),
    ("Why must I hold a gesture?", "Three seconds filters out most accidental poses."),
    ("Is the demo real?", "The event rules are real. The gestures, confidence values and history are "
     "invented and kept in memory."),
)
PROBLEMS = (
    ("The camera does not start", "Close other apps that use it, allow desktop apps in the Windows "
     "camera settings, then try CAMERA_INDEX=1 in the .env file."),
    ("My gesture is not recognised", "Face the camera in good light and show one hand, about a metre "
     "away. If it stays uncertain, lower GESTURE_CONFIDENCE slightly in .env."),
    ("Thumbs up is refused", "Set OWNER_NAME to an enrolled person. Only that person may be in view."),
    ("The video is slow", "Close other heavy programs. A lower rate is normal on older computers."),
)


def show():
    left, right = st.columns([1.35, 1], gap="small")
    with left, ui.panel("gestures", fill=True):
        ui.heading("Gestures", "Hold each for 3 seconds")
        ui.html("".join(f'<div class="gesture">{hand(name)}<div><b>{ui.GESTURE.get(name, name)}</b>'
                        f' <span class="tag">{pose}</span><p>{text}</p></div></div>'
                        for name, pose, text in GESTURES))
    with right:
        with ui.panel("tour"):
            ui.heading("Guided tour", "About one minute")
            ui.note("Six short stops, one on each main page.")
            if st.button("Replay the tour", type="primary", icon=":material/route:"):
                tour.start()
        with ui.panel("pages"):
            ui.heading("Where to find things")
            for key, text in PAGES:
                st.page_link(state.PAGES[key])
                ui.note(text)
        with ui.panel("private"):
            ui.heading("Privacy in short")
            ui.note("The camera only starts when you press Start. Video stays on this computer. "
                    "The event history has no names or pictures, and you can delete it at any time.")
    with ui.panel("terms"):
        ui.heading("Performance terms")
        ui.html('<dl class="terms">' + "".join(
            f"<div><dt>{word}</dt><dd>{text}</dd></div>" for word, text in WORDS) + "</dl>")
    for column, title, items in zip(st.columns(2, gap="small"), ("Questions", "Troubleshooting"),
                                    (QUESTIONS, PROBLEMS)):
        with column, ui.panel(title.lower()):
            ui.heading(title)
            for name, text in items:
                with st.expander(name):
                    ui.note(text)
