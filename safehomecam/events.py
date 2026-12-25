"""Event rules. No camera, network or ML imports, so this is testable alone."""
from collections import deque
from dataclasses import dataclass
from typing import Optional

UNKNOWN = "Unknown"
UNCERTAIN = "Uncertain"  # too close between enrolled people: neither trusted nor an intruder
GESTURES = {name.lower(): name for name in ("Help", "Call", "Danger", "ThumbsUp", "ThumbsDown")}
EVENT_TYPES = ("Help", "Call", "Danger", "ModeOn", "ModeOff", "ModeOnDenied", "ModeOffDenied",
               "UnknownPerson")
GESTURE_OF = {"Help": "Help", "Call": "Call", "Danger": "Danger",
              "ModeOn": "ThumbsUp", "ModeOnDenied": "ThumbsUp",
              "ModeOff": "ThumbsDown", "ModeOffDenied": "ThumbsDown"}


@dataclass(frozen=True)
class FaceResult:
    """Everyone recognised in one frame, and when that frame was captured."""

    names: tuple
    captured_at: float
    boxes: tuple = ()


@dataclass(frozen=True)
class Event:
    """What gets stored. Deliberately has no field for who was seen."""

    event_type: str
    captured_at: float
    onset: Optional[float]  # when the gesture or person was first seen
    confidence: Optional[float]
    armed: bool


class EventEngine:
    """All times are frame capture times in seconds from one monotonic clock."""

    GESTURE_GAP = 0.8  # a hold survives uncertain frames for this long
    MIN_FRAMES = 5  # confirmed frames needed in a hold, however long it lasts
    CONFIRMATIONS = 2  # separate face results needed to change SafeHouse Mode
    CONFIRM_WAIT = 3.0  # extra time allowed for them to arrive
    UNKNOWN_GAP = 2.0  # an unknown person may be missed for this long

    def __init__(self, owner_name, notifier, log, play=lambda name: None,
                 record=lambda now: False, hold=3.0, cooldown=5.0, face_max_age=2.0):
        self.owner = owner_name
        self.notifier = notifier
        self.log = log
        self.play = play
        self.record = record  # returns True when image capture actually started
        self.hold = hold
        self.cooldown = cooldown
        self.face_max_age = face_max_age
        self.armed = False
        self._confidence = None
        self.status = ""
        self.status_until = 0.0
        self._gesture = None
        self._since = self._seen = self._onset = 0.0
        self._frames = 0
        self._fired = False
        self._last_fired = {}
        self._results = deque(maxlen=self.CONFIRMATIONS)
        self._reset_unknown()

    def update(self, gesture, faces, now, confidence=None, onset=None):
        """Feed one frame: a stable gesture label or None, and a FaceResult or None.

        confidence and onset (when the gesture was first seen) are only recorded.
        """
        self._confidence = confidence
        self._frame_onset = now if onset is None else onset
        if faces is not None and (not self._results
                                  or faces.captured_at > self._results[-1].captured_at):
            self._results.append(faces)
        self._update_gesture(GESTURES.get((gesture or "").replace(" ", "").lower()), now)
        self._update_unknown(now)

    def interrupt(self):
        """The camera dropped out: nothing seen before may count towards an event."""
        self._gesture = None
        self._results.clear()
        self._unknown_since = None

    def current_faces(self, now):
        """The newest FaceResult if it is recent enough to act on, else None."""
        if self._results and 0 <= now - self._results[-1].captured_at <= self.face_max_age:
            return self._results[-1]
        return None

    def hold_progress(self, now):
        if self._gesture is None or self._fired:
            return 0.0
        return min(1.0, (now - self._since) / self.hold)

    def set_status(self, text, now, seconds=5):
        self.status, self.status_until = text, now + seconds

    # ---- gestures ----

    def _update_gesture(self, gesture, now):
        lapsed = now - self._seen > self.GESTURE_GAP
        if gesture is None:
            if lapsed:
                self._gesture = None
            return
        if gesture != self._gesture or lapsed:
            self._gesture, self._since = gesture, now
            self._onset = self._frame_onset
            self._frames, self._fired = 0, False
        self._seen = now
        self._frames += 1
        if self._fired or now - self._since < self.hold or self._frames < self.MIN_FRAMES:
            return
        # Still held during the cooldown: wait, so a repeated call for help is not lost.
        if now - self._last_fired.get(gesture, float("-inf")) < self.cooldown:
            self.set_status(f"{gesture} (cooldown)", now, 1)
            return
        if gesture in ("ThumbsUp", "ThumbsDown"):
            allowed = self._owner_confirmed(now)
            if allowed is None:
                self.set_status("Confirming owner...", now, 1)
                return
            self._switch_mode(gesture, allowed, now)
        else:
            self._alert(gesture, now)
        self._fired = True
        self._last_fired[gesture] = now

    def _owner_confirmed(self, now):
        """True or False once decided, None while face results are still needed.

        Only results captured during this hold count, and the owner must be the
        only person visible, because a hand cannot be matched to a face.
        """
        if not self.owner:
            return False
        during = [r.names for r in self._results if r.captured_at >= self._since]
        if self.current_faces(now) and during and during[-1] not in ((), (self.owner,)):
            return False
        if (self.current_faces(now) and len(during) == self.CONFIRMATIONS
                and all(names == (self.owner,) for names in during)):
            return True
        return False if now - self._since >= self.hold + self.CONFIRM_WAIT else None

    def _switch_mode(self, gesture, allowed, now):
        if allowed:
            self.armed = gesture == "ThumbsUp"
            self._reset_unknown()
            message = f"SafeHouse Mode turned {'ON' if self.armed else 'OFF'}"
        else:
            message = "Access Denied"
        self.set_status(message, now)
        kind = "ModeOn" if gesture == "ThumbsUp" else "ModeOff"
        self.log.record(Event(kind if allowed else kind + "Denied", now, self._onset,
                              self._confidence, self.armed))

    def _alert(self, gesture, now):
        self.set_status(f"{gesture.upper()} triggered", now)
        if gesture == "Help":
            self.play("Danger.wav")
            self.notifier.sms("owner", "HELP detected! Immediate assistance may be required.")
        elif gesture == "Call":
            self.notifier.call("owner", "Emergency call request received. Please check immediately.")
            self.notifier.sms("owner", "CALL gesture detected. Call initiated.")
        elif gesture == "Danger":
            self.play("Danger.wav")
            self.notifier.sms("owner", "DANGER ALERT! Something unusual detected.")
            self.notifier.sms("secondary", "Possible threat detected by SafeHomeCam.")
            self.notifier.call("owner", "Danger alert triggered! Please check immediately.")
        self.log.record(Event(gesture, now, self._onset, self._confidence, self.armed))

    # ---- unknown people while armed ----

    def _reset_unknown(self):
        self._unknown_since = None
        self._unknown_seen = float("-inf")
        self._unknown_results = set()
        self._unknown_alerted = False

    def _update_unknown(self, now):
        faces = self.current_faces(now)
        if not self.armed or faces is None or UNKNOWN not in faces.names:
            return
        gone_for = now - self._unknown_seen
        if self._unknown_alerted and gone_for > max(self.cooldown, self.UNKNOWN_GAP):
            self._unknown_alerted = False  # a new visit
        if self._unknown_since is None or gone_for > self.UNKNOWN_GAP:
            self._unknown_since, self._unknown_results = now, set()
            self._unknown_onset = faces.captured_at
        self._unknown_seen = now
        if self._unknown_alerted:
            return
        self._unknown_results.add(faces.captured_at)
        if now - self._unknown_since < self.hold or len(self._unknown_results) < 2:
            return
        self._unknown_alerted = True
        self._alert_unknown(now)
        self.log.record(Event("UnknownPerson", now, self._unknown_onset, None, self.armed))

    def _alert_unknown(self, now):
        self.set_status("UNKNOWN detected during SafeHouse Mode!", now, 6)
        self.play("siren.mp3")
        saved = " Images are being saved locally." if self.record(now) else ""
        message = "Unknown person detected during SafeHouse Mode."
        self.notifier.sms("owner", message + saved)
        self.notifier.sms("secondary", "Possible intrusion detected by SafeHomeCam.")
        self.notifier.call("owner", message)
