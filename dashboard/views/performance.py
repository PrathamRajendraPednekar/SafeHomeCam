"""AI performance: measured speed, evaluation on known data, and what is not known."""
import plotly.graph_objects as go
import streamlit as st

from dashboard import state, ui
from safehomecam.analytics import false_alarms_per_hour, performance_summary, review_summary


def versus(rows):
    """rows: (label, share, text, highlighted)."""
    return '<div class="versus">' + "".join(
        f'<span>{label}</span><span class="t {"b" if best else ""}">'
        f'<i style="transform:scaleX({share:.4f})"></i></span><span class="p">{text}</span>'
        for label, share, text, best in rows) + "</div>"


def speed(before, bench):
    loop, stages = bench["loop"], bench["stages_ms"]
    left, right = st.columns([1.35, 1], gap="small")
    with left, ui.panel("speed", fill=True):
        fps, first = loop["fps_mean"], before["before"]["fps"]
        ui.heading(f"{fps / first:.1f} times faster than the original", "Frames per second")
        ui.html(versus([("Original", first / 30, f"{first:.1f}", False),
                        ("Optimized", fps / 30, f"{fps:.1f}", True)]))
        ui.note("Full bar is 30 fps, the simulated camera's speed. The longest pause between frames "
                f"fell from {before['before']['longest_gap_ms']} to "
                f"{before['after']['longest_gap_ms']} ms, because face recognition moved to its own "
                "process.")
    with right, ui.panel("model", fill=True):
        keras, lite = stages["model_keras"]["median"], stages["model_tflite"]["median"]
        ui.heading("Gesture model", "Median per hand, lower is better")
        ui.html(versus([("Keras", 1, f"{keras:.1f} ms", False),
                        ("TFLite", lite / keras, f"{lite:.1f} ms", True)]))
        ui.note("TFLite is used by default, with Keras as the fallback. Both chose the same gesture "
                "on all 1,150 images compared.")
    ui.stats([
        ui.stat("Time to confirm", f"{loop['confirmation_latency_ms']['median'] / 1000:.2f}",
                "Median of 4 events, with 3 s hold", "s"),
        ui.stat("Detection per frame", f"{loop['latest_inference_median_ms']:.0f}",
                f"Median. 95% within {loop['latest_inference_p95_ms']:.0f} ms", "ms"),
        ui.stat("CPU", f"{loop['cpu_percent_mean']:.0f}", "Average, whole computer", "%"),
        ui.stat("Peak memory", f"{loop['ram_mb_peak']:.0f}", "Both processes", "MB"),
        ui.stat("Hand finding", f"{stages['hand_landmarks']['median']:.0f}",
                "The slowest step per frame", "ms"),
    ])
    ui.note(f"Benchmark: one {loop['seconds']} second run with a simulated camera, one laptop, CPU "
            "only. The dashboard was closed; live video in it lowers the speed. Your computer will differ.")


def evaluation(report):
    row = next(r for r in report["thresholds"] if r["threshold"] == report["default_threshold"])
    event, frame = row["event_level"], row["frame_level"]
    left, right = st.columns([1.35, 1], gap="small")
    with left, ui.panel("threshold", fill=True):
        ui.heading("Choosing a confidence threshold", "Training images, not real-world accuracy")
        x = [r["threshold"] for r in report["thresholds"]]
        figure = go.Figure()
        for name, color, key in (("Gestures recognised", ui.SERIES, "recall"),
                                 ("Other poses wrongly accepted", ui.CORAL, "other_acceptance_rate")):
            figure.add_scatter(x=x, y=[r["frame_level"][key] for r in report["thresholds"]],
                               name=name, mode="lines+markers", line=dict(width=2, color=color),
                               marker=dict(size=8), hovertemplate="%{y:.1%}")
        figure.add_vline(x=report["default_threshold"], line=dict(color=ui.FAINT, width=1, dash="dot"),
                         annotation=dict(text="Default", font=dict(color=ui.SOFT)), annotation_position="bottom right")
        ui.chart(figure, "threshold", 280, showlegend=True, hovermode="x unified",
                 yaxis=dict(tickformat=".0%", range=[0, 1.06]), xaxis=dict(tickformat=".0%"))
    with right, ui.panel("replay", fill=True):
        ui.heading("Replay of saved recordings", "Not real-world accuracy")
        ui.rows([
            ("check_circle", "Correct events", str(event["true_positives"]), ""),
            ("cancel", "Wrong events", str(event["false_positives"]), ""),
            ("visibility_off", "Missed events", str(event["missed"]), ""),
            ("functions", "Replay F1", f"{event['f1']:.2f}", ""),
            ("filter_alt", "Other poses accepted, per image",
             f"{frame['other_acceptance_rate']:.1%}", ""),
        ])
        ui.note("These images were used to train the model, so good scores are expected. Labels are "
                "used exactly as saved. Three recordings filed under Unknown look like thumbs up; "
                "the owner has not reviewed them yet. Counting them as thumbs up would lower the "
                "last figure to 15.6%.")


def unknowns():
    events = state.events()
    with state.store() as store:
        sessions = store.sessions(simulated=state.is_demo())
    reviews, rate = review_summary(events), false_alarms_per_hour(events, sessions)
    measured = performance_summary(events, sessions)
    left, right = st.columns([1.35, 1], gap="small")
    with left, ui.panel("live_metrics", fill=True):
        ui.heading("Results in real use", "Your recorded data" if not state.is_demo() else
                   "Unavailable in demo mode")

        def item(icon, label, metric, form):
            if state.is_demo():
                return icon, label, "Unavailable", ""
            return icon, label, "Unavailable" if metric["value"] is None else form(metric["value"]), ""

        ui.rows([
            item("target", "Precision of reviewed events", reviews["precision_of_reviewed"],
                 "{:.0%}".format),
            item("visibility_off", "Recall (gestures not missed)", reviews["recall"], str),
            item("alarm", "False alarms per monitored hour", rate, "{:.2f}".format),
            ("speed", "Average speed in your sessions", "Unavailable" if state.is_demo()
             or measured["fps_mean"] is None else f"{measured['fps_mean']:.1f} fps", ""),
        ])
        reasons = ["Simulated events cannot show how well detection works. Switch to Live after "
                   "using the camera."] if state.is_demo() else list(dict.fromkeys(
                       m["reason"] for m in (reviews["precision_of_reviewed"], rate,
                                             reviews["recall"]) if m["reason"]))
        ui.note(" ".join(reason.rstrip(".") + "." for reason in reasons))
    with right, ui.panel("limits", fill=True):
        ui.heading("Known limits")
        ui.html("<div>" + "".join(
            f'<div class="ev"><span class="ic">{ui.ms(icon)}</span><div>{title}<small>{text}</small>'
            "</div></div>" for icon, title, text in (
                ("back_hand", "No “no gesture” option", "Fists and V signs can be mistaken for a gesture."),
                ("group", "Trained on few recordings", "Other people, rooms and light are untested."),
                ("face", "A photo may fool face recognition", "There is no check that a face is live."),
            )) + "</div>")


def show():
    speed(state.results("optimization.json"), state.results("benchmark.json"))
    evaluation(state.results("evaluation-as-labelled.json"))
    unknowns()
