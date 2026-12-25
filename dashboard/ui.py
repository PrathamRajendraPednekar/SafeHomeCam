"""Shared look: HTML pieces, labels and chart styling."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from safehomecam.storage import from_text

TEXT, SOFT, FAINT, LINE, PANEL = "#E4ECEF", "#A3B2B9", "#82929A", "#28343B", "#151C20"
CYAN, SERIES, CORAL, NEUTRAL = "#34CCDE", "#1FA9BD", "#D9604F", "#5A6C75"

EVENT = {  # type -> (label, icon, tone, what it means)
    "Help": ("Help", "front_hand", "alert", "Open palm held. The owner would be asked to assist."),
    "Call": ("Call", "call", "alert", "Call sign held. The owner would be phoned."),
    "Danger": ("Danger", "warning", "bad", "Fist held. The owner and second contact would be told."),
    "ModeOn": ("SafeHouse on", "shield", "mode", "The owner switched SafeHouse mode on."),
    "ModeOff": ("SafeHouse off", "shield_moon", "mode", "The owner switched SafeHouse mode off."),
    "ModeOnDenied": ("Switch on refused", "shield_lock", "",
                     "Thumbs up seen, but the owner was not confirmed as the only person in view."),
    "ModeOffDenied": ("Switch off refused", "shield_lock", "",
                      "Thumbs down seen, but the owner was not confirmed as the only person in view."),
    "UnknownPerson": ("Unknown person", "person_alert", "bad",
                      "Someone not enrolled was in view while SafeHouse mode was on."),
}
REVIEW = {"unreviewed": "Not reviewed", "correct": "Correct", "false_alarm": "False alarm"}
GESTURE = {"ThumbsUp": "Thumbs up", "ThumbsDown": "Thumbs down"}


@st.cache_data
def _css():
    return (Path(__file__).parent / "theme.css").read_text(encoding="utf-8")


def load_css():
    st.html(f"<style>{_css()}</style>")


def html(content):
    """React keeps unchanged nodes, so CSS transitions run between reruns and entrances do not."""
    st.markdown("".join(line.strip() for line in content.splitlines()), unsafe_allow_html=True)


def ms(name):
    return f'<span class="ms" aria-hidden="true">{name}</span>'


def chip(text, icon="", kind="", dot=""):
    lead = f'<span class="dot {dot}"></span>' if dot else ms(icon) if icon else ""
    return f'<span class="chip {kind}">{lead}{escape(text)}</span>'


def panel(name, fill=False):
    """fill: grow to the height of the neighbouring column."""
    return st.container(key=f"panel_{name}", height="stretch" if fill else "content")


def heading(title, aside=""):
    html(f'<div class="ph"><b>{escape(title)}</b><span>{escape(aside)}</span></div>')


def note(text):
    html(f'<p class="note">{escape(text)}</p>')


def empty(icon, title, text):
    html(f'<div class="empty">{ms(icon)}<b>{escape(title)}</b>{escape(text)}</div>')


def count(value):
    """An integer that counts to its new value. The real text stays available to screen readers."""
    return f'<span class="cnt" style="--n:{int(value)}"><span>{int(value)}</span></span>'


def stat(label, value, foot="", unit=""):
    """value: int (animated), text, or None when unavailable."""
    if value is None:
        number = '<div class="num na">Unavailable</div>'
    else:
        shown = count(value) if isinstance(value, int) else escape(str(value))
        number = f'<div class="num">{shown}<small>{escape(unit)}</small></div>'
    return (f'<div class="stat"><div class="l">{escape(label)}</div>{number}'
            f'<div class="f">{escape(foot)}</div></div>')


def stats(items):
    html(f'<div class="stats" style="--c:{len(items)}">{"".join(items)}</div>')


def rows(items):
    """items: (icon, label, value, dot) with dot one of '', ok, warn, bad."""
    html('<div class="rows">' + "".join(
        f'<div class="row">{ms(icon)}<span class="k">{escape(label)}</span><span class="v">'
        f'{escape(value)}' + (f'<span class="dot {dot}"></span>' if dot else "") + "</span></div>"
        for icon, label, value, dot in items) + "</div>")


def bars(items, top=None):
    """items: (label, share from 0 to 1, text)."""
    width = max(64, max(len(label) for label, _, _ in items) * 8.2)
    html(f'<div style="--label:{width:.0f}px">' + "".join(
        f'<div class="bar {"top" if label == top else ""}"><span class="n">{escape(label)}</span>'
        f'<span class="t"><i style="transform:scaleX({max(0, min(1, share)):.3f})"></i></span>'
        f'<span class="p">{escape(text)}</span></div>' for label, share, text in items) + "</div>")


def ago(text):
    seconds = (datetime.now(timezone.utc) - from_text(text)).total_seconds()
    for size, name in ((86400, "d"), (3600, "h"), (60, "min")):
        if seconds >= size:
            return f"{int(seconds // size)} {name} ago"
    return "just now"


def event_list(events, new_after=None):
    if not events:
        return empty("history", "No events yet", "Confirmed gestures and alerts will be listed here.")
    items = []
    for event in events:
        label, icon, tone, _ = EVENT[event["event_type"]]
        detail = ("" if event["confidence"] is None
                  else f'{event["confidence"]:.0%} confidence, ') + REVIEW[event["review"]].lower()
        new = "new" if new_after is not None and event["id"] > new_after else ""
        items.append(f'<div class="ev {tone} {new}"><span class="ic">{ms(icon)}</span>'
                     f'<div>{escape(label)}<small>{escape(detail)}</small></div>'
                     f'<time>{ago(event["occurred_at"])}</time></div>')
    html(f'<div>{"".join(items)}</div>')


def notification_list(notifications):
    if not notifications:
        return empty("notifications", "No notifications", "Simulated messages will be listed here.")
    html("<div>" + "".join(
        f'<div class="ev"><span class="ic">{ms("sms" if n["channel"] == "sms" else "call")}</span>'
        f'<div>{escape(n["message"])}<small>{"SMS" if n["channel"] == "sms" else "Call"} to '
        f'{"owner" if n["recipient"] == "owner" else "second contact"} '
        f'<span class="tag sim">Simulated, not sent</span></small></div>'
        f'<time>{ago(n["occurred_at"])}</time></div>' for n in notifications) + "</div>")


# ---- charts ----

def chart(figure, key, height=260, **layout):
    figure.update_layout(**{
        "height": height, "margin": dict(l=0, r=8, t=8, b=0), "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)", "showlegend": False, "bargap": 0.28,
        "font": dict(family="Geist, Segoe UI, sans-serif", size=12.5, color=SOFT),
        "hoverlabel": dict(bgcolor="#1C252A", bordercolor="#3A4A52", font=dict(color=TEXT, size=13)),
        "legend": dict(orientation="h", y=1.02, yanchor="bottom", x=0, font=dict(color=SOFT)),
        "uirevision": key, "dragmode": False, "barcornerradius": 4, **layout})
    figure.update_xaxes(showgrid=False, zeroline=False, linecolor=LINE, tickcolor=LINE,
                        automargin=True, fixedrange=True)
    figure.update_yaxes(gridcolor="#1F292E", zeroline=False, automargin=True, fixedrange=True)
    st.plotly_chart(figure, key=key, width="stretch", theme=None,
                    config={"displayModeBar": False, "responsive": True})


def bar_chart(x, y, key, hover, horizontal=False, color=SERIES, **options):
    figure = go.Figure(go.Bar(x=y if horizontal else x, y=x if horizontal else y,
                              orientation="h" if horizontal else "v", marker_color=color,
                              hovertemplate=hover + "<extra></extra>",
                              text=y if horizontal else None, textposition="outside",
                              textfont=dict(color=TEXT), cliponaxis=False))
    chart(figure, key, **options)
