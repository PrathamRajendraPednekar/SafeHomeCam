"""Privacy and settings."""
import streamlit as st

from dashboard import data_controls, state, ui
from dashboard.views.live import MASKS


def show():
    config = state.config()
    left, right = st.columns(2, gap="small")
    with left:
        with ui.panel("video"):
            ui.heading("Camera and video")
            ui.rows([
                ("memory", "Video processing", "On this computer", "ok"),
                ("videocam", "Camera starts by itself", "Never", "ok"),
                ("photo_camera", "Saving images of unknown people",
                 "On" if config.enable_recording else "Off",
                 "warn" if config.enable_recording else "ok"),
            ])
            mask = st.radio("Video privacy", list(MASKS), format_func=MASKS.get, key="mask_setting",
                            index=list(MASKS).index(st.session_state.get("mask", "surroundings")),
                            captions=["Only the hand is sharp. Everything else is blurred away.",
                                      "No video at all, just the detected hand points.",
                                      "Nothing is hidden."])
            if mask != st.session_state.get("mask", "surroundings"):
                st.session_state.mask = mask
                st.session_state.pop("mask_choice", None)
                worker = state.running_service()
                if worker and not state.is_demo():
                    worker.set_mask(mask)
            ui.note("Windows also controls camera access: Settings, Privacy and security, Camera, "
                    "then allow desktop apps. The camera stops two minutes after the last dashboard "
                    "tab closes.")
        with ui.panel("notifications"):
            ui.heading("External notifications", "Disabled")
            ui.note("This version has no way to send SMS or make calls, whatever is configured. "
                    "Messages that would be sent are kept in a local list and marked as simulated. "
                    "An optional Twilio module exists for a future version; SECURITY.md explains "
                    "what must happen first.")
    with right:
        with ui.panel("stored"):
            ui.heading("What is stored", "In memory, demo only" if state.is_demo()
                       else config.database_path.name)
            ui.rows([
                ("event", "Event type, time, confidence, latency", "Stored", ""),
                ("sms", "Text of simulated notifications", "Stored", ""),
                ("speed", "Session speed and resource use", "Stored", ""),
                ("badge", "Names and phone numbers", "Never", "ok"),
                ("movie", "Video", "Never", "ok"),
                ("face", "Face photos of enrolled people", "Only if you enroll", ""),
            ])
            ui.note("Files are not encrypted. Anyone who can use this computer account can read them.")
        with ui.panel("data"):
            ui.heading("Your data")
            data_controls.retention("settings")
            data_controls.delete_all("settings")
        with ui.panel("faces"):
            ui.heading("Face recognition", "On" if config.enable_face_recognition and
                       config.owner_name else "Off")
            ui.note("It is optional and only used to let the owner switch SafeHouse mode. People "
                    "are enrolled from the command line after typing their consent, and can be "
                    "erased the same way. It cannot tell a face from a photo of that face, so do "
                    "not rely on it as a lock.")
            st.code('python Main.py enroll --name "Alex"\npython Main.py forget --name "Alex"',
                    language="bash")
