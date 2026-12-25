"""Event history: find, inspect, review, export and delete."""
from datetime import datetime, time, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data_controls, state, ui
from safehomecam.events import EVENT_TYPES
from safehomecam.storage import REVIEWS, from_text


def filters():
    with st.container(horizontal=True, vertical_alignment="bottom", gap="small", key="filters"):
        search = st.text_input("Search", placeholder="Type, mode or review", width=230,
                               icon=":material/search:")
        kind = st.selectbox("Event", [None, *EVENT_TYPES], width=190,
                            format_func=lambda k: ui.EVENT[k][0] if k else "All events")
        review = st.selectbox("Review", [None, *REVIEWS], width=160,
                              format_func=lambda r: ui.REVIEW[r] if r else "Any")
        today = datetime.now().date()
        dates = st.date_input("Dates", (today - timedelta(days=29), today), width=250)
    chosen = {"search": search or None, "event_type": kind, "review": review}
    if len(dates) == 2:  # while a range is being picked there is only one date
        start, end = (datetime.combine(day, time()).astimezone() for day in dates)
        chosen |= {"since": start, "until": end + timedelta(days=1)}
    return chosen


def timeline(events):
    figure = go.Figure()
    colors = {"unreviewed": ui.NEUTRAL, "correct": ui.SERIES, "false_alarm": ui.CORAL}
    for review, color in colors.items():
        rows = [e for e in events if e["review"] == review]
        figure.add_scatter(
            x=[from_text(e["occurred_at"]).astimezone().replace(tzinfo=None) for e in rows],
            y=[ui.EVENT[e["event_type"]][0] for e in rows], mode="markers", name=ui.REVIEW[review],
            marker=dict(size=11, color=color, line=dict(width=2, color=ui.PANEL)),
            hovertemplate="%{y}<br>%{x|%d %b, %H:%M}<extra>" + ui.REVIEW[review] + "</extra>")
    names = [ui.EVENT[k][0] for k in EVENT_TYPES if any(e["event_type"] == k for e in events)]
    ui.chart(figure, "history_timeline", max(170, 100 + 28 * len(names)), showlegend=True,
             yaxis=dict(categoryorder="array", categoryarray=names[::-1]))


def details(event):
    label, icon, _, meaning = ui.EVENT[event["event_type"]]
    ui.heading(label, f"Event {event['id']}")
    ui.note(meaning)

    def value(name, form):
        return "Not recorded" if event[name] is None else form(event[name])

    ui.rows([
        ("schedule", "When", from_text(event["occurred_at"]).astimezone().strftime(
            "%d %b %Y, %H:%M:%S"), ""),
        ("neurology", "Confidence", value("confidence", "{:.1%}".format), ""),
        ("timer", "Processing latency", value("latency_ms", "{:.0f} ms".format), ""),
        ("hourglass", "First seen to confirmed", value(
            "confirmation_ms", lambda ms: f"{ms / 1000:.2f} s"), ""),
        ("shield", "SafeHouse mode", "On" if event["mode"] == "safehouse" else "Off", ""),
        ("fact_check", "Review", ui.REVIEW[event["review"]], ""),
    ])

    def review(status):
        with state.store() as store:
            store.review(event["id"], status)

    with st.container(horizontal=True, gap="small"):
        st.button("Correct", key="mark_correct", icon=":material/check:", on_click=review,
                  args=("correct",), disabled=event["review"] == "correct")
        st.button("False alarm", key="mark_false", icon=":material/close:", on_click=review,
                  args=("false_alarm",), disabled=event["review"] == "false_alarm")
        if event["review"] != "unreviewed":
            st.button("Clear", key="mark_clear", on_click=review, args=("unreviewed",))
    with st.popover("Delete event", icon=":material/delete:"):
        ui.note("This cannot be undone.")
        if st.button("Delete it", key="delete_one"):
            with state.store() as store:
                store.delete([event["id"]])
            st.rerun()


def show():
    chosen = filters()
    events = state.events(**chosen)
    if not events:
        with ui.panel("nothing"):
            ui.empty("search_off", "No matching events", "Try fewer filters or a longer period."
                     if state.is_demo() else
                     "Try fewer filters, or start the camera to record new events.")
    else:
        with ui.panel("timeline"):
            ui.heading("Timeline", f"{len(events)} events")
            timeline(events)
        table, side = st.columns([1.9, 1], gap="small")
        with table:
            frame = pd.DataFrame({
                "Time": [from_text(e["occurred_at"]).astimezone().replace(tzinfo=None)
                         for e in events],
                "Event": [ui.EVENT[e["event_type"]][0] for e in events],
                "Confidence": [None if e["confidence"] is None else e["confidence"] * 100
                               for e in events],
                "Latency": [e["latency_ms"] for e in events],
                "SafeHouse": ["On" if e["mode"] == "safehouse" else "Off" for e in events],
                "Review": [ui.REVIEW[e["review"]] for e in events],
            })
            # The key follows the filters, so a selection never points at another event.
            picked = st.dataframe(
                frame, hide_index=True, height=430, on_select="rerun",
                selection_mode="single-row", key=f"table_{hash(str(chosen))}",
                column_config={
                    "Time": st.column_config.DatetimeColumn(format="D MMM, HH:mm:ss"),
                    "Confidence": st.column_config.ProgressColumn(
                        format="%.0f%%", min_value=0, max_value=100),
                    "Latency": st.column_config.NumberColumn(format="%.0f ms"),
                }).selection.rows
            with state.store() as store:
                text, count = store.csv_text(simulated=state.is_demo(), **chosen)
            st.download_button(
                f"Export {count} events as CSV", text, icon=":material/download:", mime="text/csv",
                file_name="safehomecam-simulated.csv" if state.is_demo() else "safehomecam-events.csv")
        with side, ui.panel("details"):
            if picked and picked[0] < len(events):
                details(events[picked[0]])
            else:
                details(events[0])
                st.caption("Showing the newest event. Select a row to see another.")
    with st.expander("Retention and deletion", icon=":material/auto_delete:"):
        data_controls.retention("history")
        data_controls.delete_all("history")
