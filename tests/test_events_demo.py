import subprocess
import sys

import pytest

from safehomecam.config import ROOT, load_config
from safehomecam.demo import run_demo
from safehomecam.events import UNCERTAIN, UNKNOWN, Event, EventEngine, FaceResult


class Spy:
    def __init__(self):
        self.sent, self.logged = [], []

    def sms(self, recipient, message):
        self.sent.append(("sms", recipient, message))

    def call(self, recipient, message):
        self.sent.append(("call", recipient, message))

    def record(self, event):
        self.logged.append(event)


@pytest.fixture
def spy():
    return Spy()


@pytest.fixture
def engine(spy):
    return EventEngine("Alex", spy, spy)


def hold(engine, gesture, faces, start, seconds=3.0):
    for step in range(int(seconds * 10) + 1):
        now = start + step / 10
        engine.update(gesture, FaceResult(tuple(faces), now), now)


def nobody(engine, now):
    engine.update(None, FaceResult((), now), now)


def test_gesture_must_be_held(engine, spy):
    hold(engine, "Help", ["Alex"], 0, 2.5)
    nobody(engine, 3.4)
    hold(engine, "Help", ["Alex"], 3.5, 2.5)
    assert spy.sent == []


def test_held_gesture_fires_once_then_cools_down(engine, spy):
    hold(engine, "Help", ["Alex"], 0, 10)
    assert len(spy.sent) == 1
    nobody(engine, 10.9)
    hold(engine, "Help", ["Alex"], 11, 4)
    assert len(spy.sent) == 2


def test_cooldown_delays_but_does_not_lose_a_repeat(engine, spy):
    engine.hold = 1.0
    hold(engine, "Call", [], 0, 1)
    nobody(engine, 1.9)
    hold(engine, "Call", [], 2, 3.5)  # fired at 1.0, so cooling down until 6.0
    assert [kind for kind, *_ in spy.sent] == ["call", "sms"]
    hold(engine, "Call", [], 5.6, 1)
    assert len(spy.sent) == 4


def test_hold_survives_brief_uncertainty_but_not_a_long_gap(engine, spy):
    hold(engine, "Help", [], 0, 1.5)
    engine.update(None, None, 1.8)
    hold(engine, "Help", [], 2.0, 1.0)
    assert len(spy.sent) == 1
    # No calls at all during the gap, as when the camera stalls.
    hold(engine, "Danger", [], 20, 1.5)
    hold(engine, "Danger", [], 24, 1.5)
    assert len(spy.sent) == 1


def test_few_frames_cannot_complete_a_hold(engine, spy):
    engine.GESTURE_GAP = 5
    for now in (0, 2, 4):
        engine.update("Help", None, now)
    assert spy.sent == []


def test_changing_gesture_restarts_the_hold(engine, spy):
    hold(engine, "Help", [], 0, 2)
    hold(engine, "Danger", [], 2.1, 2)
    assert spy.sent == []


def test_interrupt_discards_progress(engine, spy):
    hold(engine, "Help", ["Alex"], 0, 2.9)
    engine.interrupt()
    hold(engine, "Help", ["Alex"], 3.0, 0.5)
    assert spy.sent == [] and engine.current_faces(3.5).captured_at >= 3.0


def test_old_face_result_cannot_authorize(engine):
    old = FaceResult(("Alex",), 0.0)
    for step in range(100):
        engine.update("ThumbsUp", old, 1 + step / 10)
    assert not engine.armed and engine.status == "Access Denied"


def test_owner_seen_only_before_the_gesture_cannot_authorize(engine):
    hold(engine, None, ["Alex"], 0, 3)
    for step in range(80):
        engine.update("ThumbsUp", None, 3.1 + step / 10)
    assert not engine.armed


def test_one_result_is_not_enough(engine):
    for step in range(31):
        now = step / 10
        engine.update("ThumbsUp", FaceResult(("Alex",), 2.0) if now >= 2 else None, now)
    assert not engine.armed and engine.status == "Confirming owner..."
    engine.update("ThumbsUp", FaceResult(("Alex",), 3.1), 3.1)
    assert engine.armed


def test_recognition_off_still_allows_alerts_but_not_arming(engine, spy):
    for step in range(80):
        engine.update("ThumbsUp", None, step / 10)
    assert not engine.armed
    for step in range(40):
        engine.update("Help", None, 20 + step / 10)
    assert len(spy.sent) == 1 and spy.logged[-1].event_type == "Help"


def test_danger_reaches_owner_and_secondary(engine, spy):
    hold(engine, "Danger", [], 0)
    assert [s[:2] for s in spy.sent] == [("sms", "owner"), ("sms", "secondary"), ("call", "owner")]


@pytest.mark.parametrize("label", ["Person", "Unknown", None])
def test_other_labels_do_nothing(engine, spy, label):
    hold(engine, label, ["Alex"], 0, 5)
    assert not spy.sent and not spy.logged


@pytest.mark.parametrize("faces,armed", [
    (["Alex"], True), (["Alex", "Sam"], False), (["Sam"], False), (["Alex", "Alex"], False),
    ([UNKNOWN], False), (["Alex", UNKNOWN], False), ([UNCERTAIN], False), ([], False),
])
def test_who_can_arm(engine, faces, armed):
    hold(engine, "Thumbs Up", faces, 0, 7)
    assert engine.armed is armed


@pytest.mark.parametrize("faces", [[], [""], [UNKNOWN]])
def test_nobody_can_arm_without_configured_owner(spy, faces):
    engine = EventEngine("", spy, spy)
    hold(engine, "ThumbsUp", faces, 0)
    assert not engine.armed


def test_intruder_alerts_once_per_visit(spy):
    recorded = []
    engine = EventEngine("Alex", spy, spy, record=lambda now: recorded.append(now) or True)
    hold(engine, None, [UNKNOWN], 0, 5)
    assert not spy.sent  # not armed
    engine.armed = True
    hold(engine, None, [UNKNOWN], 10, 10)
    assert len(recorded) == 1 and len(spy.sent) == 3
    nobody(engine, 21)
    hold(engine, None, [UNKNOWN], 26, 4)
    assert len(recorded) == 2


def test_flickering_unknown_face_alerts_once(engine, spy):
    engine.armed = True
    for step in range(200):
        faces = (UNKNOWN,) if step % 10 < 5 else ()
        engine.update(None, FaceResult(faces, step / 10), step / 10)
    assert len(spy.sent) == 3


@pytest.mark.parametrize("faces", [[UNCERTAIN], ["Sam"], []])
def test_other_faces_are_not_intruders(engine, spy, faces):
    engine.armed = True
    hold(engine, None, faces, 0, 6)
    assert spy.sent == []


def test_single_unknown_result_does_not_alert(spy):
    engine = EventEngine("Alex", spy, spy, hold=1.0)
    engine.armed = True
    for step in range(40):
        engine.update(None, FaceResult((UNKNOWN,), 0.0), step / 10)
    assert spy.sent == []


def test_alert_only_mentions_images_when_recording(engine, spy):
    engine.armed = True
    hold(engine, None, [UNKNOWN], 0)
    assert spy.sent and not any("Images" in message for *_, message in spy.sent)


def test_events_describe_what_happened_without_names(spy):
    engine = EventEngine("Alex", spy, spy)
    for step in range(31):
        now = 10 + step / 10
        engine.update("ThumbsUp", FaceResult(("Alex",), now), now, confidence=0.9, onset=9.8)
    hold(engine, None, [UNKNOWN], 20)
    armed, unknown = spy.logged
    assert armed == Event("ModeOn", 13.0, 9.8, 0.9, True)
    assert (unknown.event_type, unknown.onset, unknown.confidence) == ("UnknownPerson", 20.0, None)
    assert "Alex" not in repr(spy.logged)


def test_demo_covers_every_alert(capsys):
    engine, notifier, store = run_demo(load_config({}))
    assert store.count() == store.count(simulated=True) == 7
    assert "Demo Owner" not in repr(store.events())
    assert not engine.armed
    assert len(notifier.sent) == 9
    output = capsys.readouterr().out
    assert "ModeOnDenied" in output and "Unknown person detected" in output


def test_default_command_never_loads_camera_ml_or_twilio():
    code = ("import sys; from safehomecam.app import main; assert main([]) == 0; "
            "bad = {'cv2', 'tensorflow', 'mediapipe', 'face_recognition', 'twilio'} & set(sys.modules); "
            "assert not bad, bad")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
