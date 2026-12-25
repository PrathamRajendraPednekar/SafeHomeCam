"""Analytics: patterns in the stored events."""
from datetime import datetime, time, timedelta

import plotly.graph_objects as go
import streamlit as st

from dashboard import state, ui
from safehomecam import analytics
from safehomecam.events import EVENT_TYPES
from safehomecam.storage import from_text

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def period():
    with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
        choice = st.segmented_control("Period", ["7 days", "14 days", "30 days", "Custom"],
                                      default="14 days", required=True, key="period")
        today = datetime.now().date()
        if choice == "Custom":
            dates = st.date_input("Dates", (today - timedelta(days=6), today), width=250)
            if len(dates) != 2:
                st.stop()
            first, last = dates
        else:
            first, last = today - timedelta(days=int(choice.split()[0]) - 1), today
    return first, last


def sentence(kind, what, value):
    if kind == "most_common":
        return "leaderboard", f"{ui.EVENT[what][0]} is the most common event", f"{value:.0%} of all events"
    if kind == "busiest_hours":
        return ("schedule", f"Busiest between {what[0]:02}:00 and {what[1]:02}:00",
                f"{value:.0%} of events in 3 hours")
    if kind == "false_alarms":
        return ("report", f"{ui.EVENT[what][0]} causes the most false alarms", f"{value} marked false")
    return "pending_actions", f"{what} events still need a review", f"{value:.0%} of this period"


def daily(events, first, last):
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    position = {day: i for i, day in enumerate(days)}
    figure = go.Figure()
    for review, color in (("correct", ui.SERIES), ("false_alarm", ui.CORAL),
                          ("unreviewed", ui.NEUTRAL)):
        counts = [0] * len(days)
        for event in events:
            if event["review"] == review:
                counts[position[from_text(event["occurred_at"]).astimezone().date()]] += 1
        figure.add_bar(x=days, y=counts, name=ui.REVIEW[review], marker_color=color,
                       marker_line=dict(width=1, color=ui.PANEL),
                       hovertemplate="%{y} " + ui.REVIEW[review].lower() + "<extra></extra>")
    ui.chart(figure, "daily", 290, barmode="stack", showlegend=True, hovermode="x unified",
             xaxis=dict(tickformat="%d %b", hoverformat="%a %d %b", nticks=8),
             yaxis=dict(tickformat="d", rangemode="tozero"))


def heatmap(events):
    grid = analytics.hourly_pattern(events)
    figure = go.Figure(go.Heatmap(
        z=grid, x=[f"{h:02}:00" for h in range(24)], y=DAYS, xgap=3, ygap=3, showscale=False,
        colorscale=[[0, "#1C262B"], [.01, "#1D4650"], [.5, "#1FA9BD"], [1, "#9BEAF4"]],
        hovertemplate="%{y} %{x}: %{z} events<extra></extra>"))
    ui.chart(figure, "hours", 250, yaxis=dict(autorange="reversed"), xaxis=dict(nticks=8))


def show():
    first, last = period()
    start, end = (datetime.combine(day, time()).astimezone() for day in (first, last))
    events = state.events(since=start, until=end + timedelta(days=1))
    if not events:
        with ui.panel("nothing"):
            ui.empty("bar_chart", "No events in this period", "Choose a longer period.")
        return

    wide, narrow = st.columns([1.75, 1], gap="small")
    with wide, ui.panel("daily", fill=True):
        ui.heading("Events per day", f"{len(events)} in this period")
        daily(events, first, last)
    with narrow, ui.panel("insights", fill=True):
        ui.heading("What stands out", "Simulated" if state.is_demo() else "")
        found = analytics.insights(events)
        if found:
            ui.html("<div>" + "".join(
                f'<div class="ev"><span class="ic">{ui.ms(icon)}</span><div>{title}'
                f"<small>{detail}</small></div></div>"
                for icon, title, detail in (sentence(*item) for item in found)) + "</div>")
        else:
            ui.empty("lightbulb", "Too few events", "At least 10 are needed to describe a pattern.")

    left, right = st.columns([1, 1.6], gap="small")
    with left, ui.panel("gestures", fill=True):
        ui.heading("Gestures used", "Includes refused switches")
        shares = sorted(analytics.gesture_distribution(events).items(), key=lambda i: i[1]["count"])
        ui.bar_chart([ui.GESTURE.get(k, k) for k, _ in shares], [v["count"] for _, v in shares],
                     "gestures", "%{y}: %{x}", horizontal=True, height=250,
                     xaxis=dict(visible=False))
    with right, ui.panel("hours", fill=True):
        ui.heading("When events happen", "Local time, brighter means more")
        heatmap(events)

    left, right = st.columns([1.6, 1], gap="small")
    with left, ui.panel("confidence", fill=True):
        ui.heading("Confidence when confirmed", "Groups of 5 points, 80% needed by default")
        bins = analytics.confidence_histogram(events)
        ui.bar_chart([f"{b['start']:.0%}" for b in bins],
                     [b["count"] for b in bins], "confidence", "From %{x}: %{y} events", height=240,
                     bargap=.08, xaxis=dict(type="category"), yaxis=dict(tickformat="d"))
        ui.note("High confidence does not mean correct. The model must always choose one of five "
                "gestures, so unfamiliar poses can also score high.")
    with right, ui.panel("reviews", fill=True):
        ui.heading("Reviewed alerts")
        reviews = analytics.review_summary(events)
        total = len(events)
        ui.bars([(ui.REVIEW[k], reviews[k] / total, str(reviews[k]))
                 for k in ("correct", "false_alarm", "unreviewed")])
        metric = reviews["precision_of_reviewed"]
        ui.rows([("target", "Correct among reviewed", "Unavailable" if metric["value"] is None
                  else f"{metric['value']:.0%}", "")])
        ui.note(metric["reason"] + "." if metric["reason"] else
                ("Simulated reviews, so this says nothing about real accuracy." if state.is_demo()
                 else "Counts only alerts that happened. Missed gestures are not included."))
    with st.expander("Show the numbers", icon=":material/table:"):
        counts = analytics.event_counts(events)
        st.dataframe([{"Event": ui.EVENT[k][0], "Count": counts[k]} for k in EVENT_TYPES],
                     hide_index=True, width=420)
