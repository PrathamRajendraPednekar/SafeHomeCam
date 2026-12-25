"""Configuration, read from environment variables (and a local .env file)."""
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Full international numbers only. This also rejects short emergency codes.
E164 = re.compile(r"\+[1-9]\d{7,14}")
TRUE, FALSE = {"1", "true", "yes", "on"}, {"0", "false", "no", "off", ""}


class ConfigError(ValueError):
    """Invalid or incomplete configuration. Messages never include values."""


@dataclass(frozen=True)
class Config:
    owner_name: str = ""
    camera_index: int = 0
    enable_notifications: bool = False
    enable_recording: bool = False
    enable_sound: bool = True
    enable_face_recognition: bool = True
    debug_windows: bool = False
    gesture_backend: str = "auto"
    gesture_confidence: float = 0.8
    gesture_frames: int = 5
    gesture_hold: float = 3.0
    event_cooldown: float = 5.0
    face_max_age: float = 2.0
    model_path: Path = ROOT / "Model" / "keras_model.h5"
    labels_path: Path = ROOT / "Model" / "labels.txt"
    faces_dir: Path = ROOT / "Data" / "faces"
    captures_dir: Path = ROOT / "Captured_Frames"
    database_path: Path = ROOT / "safehomecam.db"
    retention_days: int = 30
    demo_only: bool = False
    # repr=False keeps credentials and phone numbers out of logs and tracebacks.
    twilio_account_sid: str = field(default="", repr=False)
    twilio_auth_token: str = field(default="", repr=False)
    twilio_from_number: str = field(default="", repr=False)
    owner_number: str = field(default="", repr=False)
    secondary_number: str = field(default="", repr=False)

    def validate_notifications(self):
        required = {
            "TWILIO_ACCOUNT_SID": self.twilio_account_sid,
            "TWILIO_AUTH_TOKEN": self.twilio_auth_token,
            "TWILIO_FROM_NUMBER": self.twilio_from_number,
            "OWNER_NUMBER": self.owner_number,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise ConfigError("Notifications are enabled but not set: " + ", ".join(missing))
        numbers = {
            "TWILIO_FROM_NUMBER": self.twilio_from_number,
            "OWNER_NUMBER": self.owner_number,
            "SECONDARY_NUMBER": self.secondary_number,
        }
        bad = [name for name, value in numbers.items() if value and not E164.fullmatch(value)]
        if bad:
            raise ConfigError("Use full international format (+<country><number>): " + ", ".join(bad))


def load_config(env=None):
    """Build a Config. Pass a mapping to ignore the real environment and .env."""
    if env is None:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
        env = os.environ

    def text(name):
        return env.get(name, "").strip()

    def flag(name, default):
        value = env.get(name)
        if value is None:
            return default
        value = value.strip().lower()
        if value not in TRUE | FALSE:
            raise ConfigError(f"{name} must be true or false")
        return value in TRUE

    def path(name, default):
        value = text(name)
        # Relative paths are resolved from the project folder, not the shell's.
        return ROOT / Path(value).expanduser() if value else default

    def number(name, default, low, high):
        try:
            value = type(default)(text(name) or default)
        except ValueError:
            value = None
        if value is None or not low <= value <= high:
            kind = "whole number" if isinstance(default, int) else "number"
            raise ConfigError(f"{name} must be a {kind} from {low} to {high}")
        return value

    backend = text("GESTURE_BACKEND").lower() or "auto"
    if backend not in ("auto", "tflite", "keras"):
        raise ConfigError("GESTURE_BACKEND must be auto, tflite or keras")

    return Config(
        owner_name=text("OWNER_NAME"),
        camera_index=number("CAMERA_INDEX", 0, 0, 99),
        enable_notifications=flag("ENABLE_NOTIFICATIONS", False),
        enable_recording=flag("ENABLE_RECORDING", False),
        enable_sound=flag("ENABLE_SOUND", True),
        enable_face_recognition=flag("ENABLE_FACE_RECOGNITION", True),
        gesture_backend=backend,
        gesture_confidence=number("GESTURE_CONFIDENCE", 0.8, 0.5, 1.0),
        gesture_frames=number("GESTURE_FRAMES", 5, 1, 30),
        gesture_hold=number("GESTURE_HOLD_SECONDS", 3.0, 1.0, 30.0),
        event_cooldown=number("EVENT_COOLDOWN_SECONDS", 5.0, 0.0, 600.0),
        face_max_age=number("FACE_MAX_AGE_SECONDS", 2.0, 0.5, 10.0),
        debug_windows=flag("DEBUG_WINDOWS", False),
        model_path=path("MODEL_PATH", Config.model_path),
        labels_path=path("LABELS_PATH", Config.labels_path),
        faces_dir=path("FACES_DIR", Config.faces_dir),
        captures_dir=path("CAPTURES_DIR", Config.captures_dir),
        database_path=path("DATABASE_PATH", Config.database_path),
        demo_only=flag("DEMO_ONLY", False),
        retention_days=number("EVENT_RETENTION_DAYS", 30, 0, 3650),
        twilio_account_sid=text("TWILIO_ACCOUNT_SID"),
        twilio_auth_token=text("TWILIO_AUTH_TOKEN"),
        twilio_from_number=text("TWILIO_FROM_NUMBER"),
        owner_number=text("OWNER_NUMBER"),
        secondary_number=text("SECONDARY_NUMBER"),
    )
