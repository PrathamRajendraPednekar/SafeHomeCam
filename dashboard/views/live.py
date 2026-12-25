"""Live monitor. The demo stage and the camera preview are separate code paths."""
import streamlit as st

from dashboard import state, ui
from dashboard.hands import POINTS, hand

MASKS = {"surroundings": "Hide surroundings", "landmarks": "Hand outline only", "off": "Full video"}
ICONS = {"Help": "front_hand", "Call": "call", "Danger": "warning", "ThumbsUp": "thumb_up",
         "ThumbsDown": "thumb_down"}
LABELS = ("Help", "Call", "Danger", "ThumbsUp", "ThumbsDown")


def show():
    demo_page() if state.is_demo() else live_page()


def confidence(values, label=None):
    ui.bars([(ui.GESTURE.get(name, name), values.get(name, 0), f"{values.get(name, 0):.0%}")
             for name in LABELS], top=ui.GESTURE.get(label, label))


# ---- demo ----

def outcome(last):
    """One plain sentence about what the event rules decided."""
    event, gesture = last["event"], last["gesture"]
    if event:
        return ui.EVENT[event][3]
    if gesture is None:
        return ("Someone not enrolled is in view. Nothing happens, because SafeHouse mode is off. "
                "Switch it on first: choose Owner, then Thumbs up.")
    return "Nothing was confirmed."


def demo_page():
    monitor = state.demo_monitor()
    stage, side = st.columns([1.9, 1], gap="small")
    with stage:
        view = st.session_state.get("demo_view", "Owner")
        with st.container(key="controls_demo"):
            st.segmented_control("Who is in view?", ["Owner", "Visitor", "Nobody"],
                                 default="Owner", key="demo_view", required=True)
        # The stage is drawn after the buttons are read, but shown above them.
        place = st.container()
        with st.container(horizontal=True, gap="small", key="gestures"):
            for name in LABELS:
                if st.button(ui.GESTURE.get(name, name), key=f"play_{name}",
                             icon=f":material/{ICONS[name]}:"):
                    announce(monitor.play(name, view))
            if st.button("Unknown person", key="play_visitor",
                         icon=":material/person_alert:"):
                announce(monitor.play(None, "Visitor"))
        with place:
            draw_stage(monitor)
    with side:
        with ui.panel("reading"):
            ui.heading("Gesture confidence", "Simulated")
            last = monitor.last or {}
            value, gesture = last.get("confidence", 0), last.get("gesture")
            confidence({name: value if name == gesture else (1 - value) / 4 if gesture else 0
                        for name in LABELS}, gesture)
        with ui.panel("demo_events"):
            ui.heading("Recent events", "Simulated")
            newest = st.session_state.get("demo_seen", None)
            events = state.events(limit=4)
            ui.event_list(events, newest)
            st.session_state.demo_seen = events[0]["id"] if events else 0
            if st.button("Reset demo", icon=":material/restart_alt:"):
                state.reset_demo()
                st.rerun()


def announce(event):
    if event:
        label, icon, _, meaning = ui.EVENT[event]
        st.toast(f"**{label}** (simulated)  \n{meaning}", icon=f":material/{icon}:")


def draw_stage(monitor):
    last = monitor.last
    armed = monitor.engine.armed
    mode = ui.chip("SafeHouse on" if armed else "SafeHouse off", "shield")
    top = f'<div class="hud tl">{ui.chip("Simulation, no camera", "science", "demo")}{mode}</div>'
    if last is None:
        body = (f'<div class="off">{ui.ms("waving_hand")}<b>Choose a gesture below</b>'
                "It is held for three seconds, sped up here, and then goes through the same rules "
                "as a real one.</div>")
        bottom = ""
    else:
        if last["gesture"]:
            ring = ('<circle class="ring" cx="50" cy="50" r="66" stroke="#28343B"/>'
                    '<circle class="ring go" cx="50" cy="50" r="66" pathLength="100" '
                    'transform="rotate(-90 50 50)"/>')
            body = hand(last["gesture"], ring=ring)
        else:
            body = f'<div class="off">{ui.ms("person_alert")}<b>Unknown person in view</b></div>'
        who = {"Owner": "Owner in view", "Visitor": "Unknown person in view",
               "Nobody": "No face in view"}[last["view"]]
        top = top.replace("</div>", ui.chip(who, "person") + "</div>")
        bottom = f'<div class="hud bl verdict"><span class="chip" style="height:auto;padding:8px 12px;white-space:normal;color:var(--text)">{outcome(last)}</span></div>'
    # A new key per play restarts the hold animation; ordinary reruns keep the old one.
    with st.container(key=f"stage_{monitor.count}"):
        ui.html(f'<div class="stage sim">{body}{top}{bottom}</div>')


# ---- live ----

def live_page():
    worker = state.service()
    status = worker.status()
    busy = status["state"] not in ("off", "error")
    stage, side = st.columns([1.9, 1], gap="small")
    with stage:
        with st.container(horizontal=True, vertical_alignment="bottom", gap="small", key="controls"):
            if busy:
                if st.button("Stop camera", key="stop_camera", icon=":material/videocam_off:",
                             disabled=status["state"] == "stopping"):
                    worker.stop()
                    st.rerun()
            elif st.button("Start camera", key="start_camera", type="primary",
                           icon=":material/videocam:"):
                worker.start(state.config(), st.session_state.get("mask", "surroundings"))
                st.rerun()
            mask = st.segmented_control(
                "Video privacy", list(MASKS), format_func=MASKS.get, required=True,
                default=st.session_state.get("mask", "surroundings"), key="mask_choice")
            st.session_state.mask = mask
            worker.set_mask(mask)
        picture(worker, status)
        ui.note("Video is processed on this computer and shown only here. Hiding applies to the "
                "preview and to any saved images. If a hand is in front of a face, that part of "
                "the face stays visible unless you choose Hand outline only.")
    with side:
        readings(worker, status["state"])


def picture(worker, status):
    url = worker.video_url
    if url:
        body = f'<img src="{url}" alt="Live camera preview">'
        chip = ui.chip("Live camera", kind="on", dot="live")
    else:
        icon, title, text = {
            "starting": ("hourglass_top", "Starting", "Loading the detection model. The first start "
                         "takes a few seconds."),
            "stopping": ("hourglass_bottom", "Stopping", "Releasing the camera."),
            "lost": ("videocam_alert", "Camera connection lost", "Trying to reconnect."),
            "error": ("error", "The camera could not start", status["message"]),
        }.get(status["state"], ("videocam_off", "Camera is off", status["message"] or
                                "Press Start camera when you are ready."))
        body = f'<div class="off">{ui.ms(icon)}<b>{title}</b>{text}</div>'
        chip = ui.chip("Camera off" if status["state"] in ("off", "error") else title, "videocam_off")
    ui.html(f'<div class="stage">{body}<div class="hud tl">{chip}</div></div>')


@st.fragment(run_every=1)
def readings(worker, shown):
    status = worker.status()
    if status["state"] != shown:
        st.rerun()
    worker.touch()
    with ui.panel("reading"):
        label = status.get("label")
        ui.heading("Gesture confidence", "Show one hand" if status.get("ambiguous") else
                   ui.GESTURE.get(label, label) or
                   ("Not certain yet" if status.get("hands") else "No hand in view"))
        confidence(status.get("probabilities", {}), label)
        hold = status.get("hold", 0)
        ui.bars([("Hold", hold, f"{hold:.0%}")])
    with ui.panel("signal"):
        fps, latency = status.get("fps"), status.get("latency_ms")
        ui.rows([
            ("speed", "Frames per second", f"{fps:.1f}" if fps else "Not running", ""),
            ("timer", "Latency", f"{latency:.0f} ms" if latency else "Not running", ""),
            ("shield", "SafeHouse mode", "On" if status.get("armed") else "Off",
             "ok" if status.get("armed") else ""),
            ("face", "Face recognition", "On" if status.get("recognition") else "Off", ""),
        ])
    with ui.panel("live_events"):
        ui.heading("Recent events")
        events = state.events(limit=4)
        ui.event_list(events, st.session_state.get("live_seen"))
        st.session_state.live_seen = events[0]["id"] if events else 0
