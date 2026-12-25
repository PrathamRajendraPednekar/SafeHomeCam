"""Command center: is the camera on, is anything wrong, what happened."""
from datetime import datetime, timedelta

import streamlit as st

from dashboard import state, tour, ui
from safehomecam.analytics import event_counts, performance_summary, review_summary
from safehomecam.detection import tflite_is_current
from safehomecam.storage import from_text


@st.cache_data(ttl=60)
def model_ready():
    config = state.config()
    if not (config.model_path.is_file() and config.labels_path.is_file()):
        return None
    return "TFLite" if tflite_is_current(config.model_path) else "Keras"


def welcome():
    if state.is_demo():
        seen = st.session_state.get("welcomed")
    else:
        with state.store() as store:
            seen = store.setting("welcomed")
    if seen or st.session_state.get("tour") is not None:
        return
    with st.container(key="welcome"):
        ui.heading("Welcome to SafeHomeCam")
        ui.note("Hold a hand gesture for three seconds and SafeHomeCam raises an alert on this "
                "computer. Video is never uploaded. You are looking at simulated data, so explore "
                "freely: no camera will start and no message will be sent."
                if state.is_demo() else
                "This is your own local history. The camera stays off until you start it on the "
                "Live monitor page, and nothing is sent outside this computer.")
        with st.container(horizontal=True, gap="small"):
            begin = st.button("Take the tour", type="primary", icon=":material/route:")
            if st.button("Dismiss") or begin:
                if state.is_demo():
                    st.session_state.welcomed = True
                else:
                    with state.store() as store:
                        store.set_setting("welcomed", 1)
                if begin:
                    tour.start()
                st.rerun()


def system_state(recent):
    worker = state.running_service()
    armed = state.armed()
    if armed:
        icon, title, text = ("shield", "SafeHouse mode is on",
                             "Anyone who is not enrolled will raise an alert.")
    elif worker and not state.is_demo():
        icon, title, text = ("visibility", "Watching for gestures",
                             "The camera is on. SafeHouse mode is off.")
    elif state.is_demo():
        icon, title, text = ("home", "All quiet in the demo home",
                             "SafeHouse mode is off. Everything shown here is simulated.")
    else:
        icon, title, text = ("home", "Not monitoring",
                             "The camera is off, so no gestures are being detected.")
    ui.html(f'<div class="state {"armed" if armed else ""}"><div class="badge">{ui.ms(icon)}</div>'
            f'<div><h2>{title}</h2><p class="sub">{text}</p></div></div>')

    start = (datetime.now().astimezone() - timedelta(hours=23)).replace(
        minute=0, second=0, microsecond=0)
    counts = [0] * 24
    for event in recent:
        hour = int((from_text(event["occurred_at"]) - start).total_seconds() // 3600)
        if 0 <= hour < 24:
            counts[hour] += 1
    top = max(counts) or 1
    marks = "".join(
        f'<i class="{"" if n else "z"}" style="height:{max(4, n / top * 100):.0f}%" '
        f'title="{(start + timedelta(hours=i)):%H:%M}: {n} event{"" if n == 1 else "s"}"></i>'
        for i, n in enumerate(counts))
    ui.heading("Activity, last 24 hours", f"{len(recent)} events")
    ui.html(f'<div class="strip" role="img" aria-label="{len(recent)} events in 24 hours">{marks}</div>'
            f'<div class="axis"><span>{start:%H:%M}</span><span>{start + timedelta(hours=12):%H:%M}'
            f'</span><span>Now</span></div>')


def health():
    worker = state.running_service()
    model = model_ready()
    config = state.config()
    cpu, ram = state.resources()
    camera = {"active": ("On", "live"), "lost": ("Reconnecting", "warn"),
              "starting": ("Starting", "warn"), "stopping": ("Stopping", "warn"),
              "error": ("Error", "bad")}.get(worker.state if worker else "off", ("Off", ""))
    mask = {"off": "Off", "surroundings": "Surroundings hidden",
            "landmarks": "Hand outline only"}[st.session_state.get("mask", "surroundings")]
    ui.heading("System health")
    ui.rows([
        ("videocam", "Camera", "Not used in demo" if state.is_demo() else camera[0],
         "" if state.is_demo() else camera[1]),
        ("neurology", "Gesture model", f"{model} ready" if model else "Missing",
         "ok" if model else "bad"),
        ("database", "Event storage", "In memory" if state.is_demo() else "On this computer", "ok"),
        ("blur_on", "Video privacy", mask, "ok" if mask != "Off" else "warn"),
        ("notifications_off", "External notifications", "Disabled", ""),
        ("photo_camera", "Saving images", "On" if config.enable_recording else "Off",
         "warn" if config.enable_recording else "ok"),
    ])
    ui.bars([("CPU, now", cpu / 100, f"{cpu:.0f}%"), ("Memory", ram / 2048, f"{ram:.0f} MB")])


def show():
    welcome()
    events = state.events()
    recent = state.last_day(events)
    left, right = st.columns([1.75, 1], gap="small")
    with left, ui.panel("state", fill=True):
        system_state(recent)
        with st.container(horizontal=True, gap="small"):
            if st.button("Try a gesture" if state.is_demo() else "Open live monitor",
                         type="primary", icon=":material/videocam:"):
                st.switch_page(state.PAGES["live"])
            waiting = sum(e["review"] == "unreviewed" for e in events)
            if st.button(f"Review {waiting} event{'' if waiting == 1 else 's'}" if waiting
                         else "Event history", icon=":material/fact_check:"):
                st.switch_page(state.PAGES["history"])
            if st.button("Privacy", icon=":material/shield_lock:"):
                st.switch_page(state.PAGES["settings"])
    with right, ui.panel("health", fill=True):
        health()

    with state.store() as store:
        sessions = store.sessions(simulated=state.is_demo())
        messages = store.notifications(limit=4)
    measured = performance_summary(events, sessions)
    reviews = review_summary(events)
    source = "Simulated" if state.is_demo() else "Your sessions"
    confirm = measured["confirmation_latency_ms"]["median"]
    benchmark = state.results("benchmark.json")["loop"]
    ui.stats([
        ui.stat("Events, 24 h", len(recent), f"{len(events)} in the whole history"),
        ui.stat("Waiting for review", reviews["unreviewed"], "Reviews improve the statistics"),
        ui.stat("False alarms", reviews["false_alarm"],
                f"of {reviews['correct'] + reviews['false_alarm']} reviewed events"),
        ui.stat("Time to confirm", None if confirm is None else f"{confirm / 1000:.2f}",
                f"{source}, median with 3 s hold" if confirm else "No events yet", "s"),
        ui.stat("Processing speed", f"{benchmark['fps_mean']:.1f}",
                "Benchmark, simulated camera", "fps"),
    ])

    one, two, three = st.columns([1.1, 1, 1.25], gap="small")
    with one, ui.panel("recent", fill=True):
        ui.heading("Recent events")
        ui.event_list(events[:5])
    with two, ui.panel("mix", fill=True):
        ui.heading("What was detected", "Whole history")
        counts = {k: n for k, n in event_counts(events).items() if n}
        if counts:
            ranked = sorted(counts.items(), key=lambda item: -item[1])
            ui.bars([(ui.EVENT[k][0], n / ranked[0][1], str(n)) for k, n in ranked],
                    top=ui.EVENT[ranked[0][0]][0])
        else:
            ui.empty("bar_chart", "Nothing to compare yet", "Event types will appear here.")
    with three, ui.panel("messages", fill=True):
        ui.heading("Notifications", "None leave this computer")
        ui.notification_list(messages)
