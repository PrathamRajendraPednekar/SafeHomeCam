import sqlite3
import sys
import threading
from types import SimpleNamespace

import pytest

from safehomecam.config import ROOT, ConfigError, load_config
from safehomecam.notifications import LocalNotifier, build_notifier
from safehomecam.storage import EventStore
from safehomecam.twilio_notifier import TwilioNotifier

FAKE = {
    "ENABLE_NOTIFICATIONS": "true", "TWILIO_ACCOUNT_SID": "fake-sid",
    "TWILIO_AUTH_TOKEN": "fake-token", "TWILIO_FROM_NUMBER": "+10000000006",
    "OWNER_NUMBER": "+10000000001",
}


def test_private_by_default():
    config = load_config({})
    assert not config.enable_notifications and not config.enable_recording
    assert config.owner_name == ""
    assert isinstance(build_notifier(config, EventStore()), LocalNotifier)


def test_env_example_is_safe():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    env = dict(line.split("=", 1) for line in lines if line and line[0] != "#")
    config = load_config(env)
    assert not config.enable_notifications and not config.enable_recording
    assert not any(env[k] for k in env if k.startswith("TWILIO") or k.endswith("NUMBER"))


def test_bad_values_are_rejected():
    for env in ({"ENABLE_RECORDING": "maybe"}, {"CAMERA_INDEX": "x"},
                {"GESTURE_CONFIDENCE": "80"}, {"GESTURE_CONFIDENCE": "nan"},
                {"GESTURE_FRAMES": "0"}, {"GESTURE_BACKEND": "gpu"}):
        with pytest.raises(ConfigError):
            load_config(env)


def test_relative_paths_use_project_root():
    assert load_config({"DATABASE_PATH": "logs/a.db"}).database_path == ROOT / "logs" / "a.db"


def test_enabled_notifications_need_complete_settings():
    with pytest.raises(ConfigError, match="OWNER_NUMBER"):
        TwilioNotifier(load_config({**FAKE, "OWNER_NUMBER": ""}))


@pytest.mark.parametrize("number", ["911", "112", "+112", "100"])
def test_emergency_short_codes_are_rejected(number):
    with pytest.raises(ConfigError, match="SECONDARY_NUMBER") as error:
        TwilioNotifier(load_config({**FAKE, "SECONDARY_NUMBER": number}))
    assert number not in str(error.value)


def test_repr_hides_secrets():
    shown = repr(load_config(FAKE))
    assert "fake-token" not in shown and "+1000" not in shown


def test_nothing_is_sent_even_when_enabled_with_credentials(capsys):
    store = EventStore()
    notifier = build_notifier(load_config(FAKE), store)
    assert isinstance(notifier, LocalNotifier)
    assert notifier.sms("owner", "hi") == notifier.call("secondary", "hi") == "simulated"
    assert {row["status"] for row in store.notifications()} == {"simulated"}
    assert "never sends" in capsys.readouterr().out


def test_real_client_cannot_be_created():
    with pytest.raises(RuntimeError, match="disabled"):
        TwilioNotifier(load_config(FAKE))
    assert "twilio" not in sys.modules


def test_database_cannot_hold_a_sent_message():
    with pytest.raises(sqlite3.IntegrityError):
        EventStore()._db.execute("INSERT INTO notifications (occurred_at, channel, recipient, "
                                 "message, status) VALUES ('x', 'sms', 'owner', 'hi', 'sent')")


def test_twilio_routing_and_quiet_errors(capsys):
    calls = []

    def fail(**kwargs):
        raise RuntimeError("secret +10000000001")

    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: calls.append(k)),
                             calls=SimpleNamespace(create=fail))
    notifier = TwilioNotifier(load_config(FAKE), client=client)
    before = set(threading.enumerate())
    assert notifier.sms("owner", "hi") == "queued"
    assert notifier.sms("secondary", "hi") == "not configured"
    assert notifier.call("owner", "a & b") == "queued"
    for thread in set(threading.enumerate()) - before:
        thread.join(5)
    assert calls == [{"body": "hi", "to": "+10000000001", "from_": "+10000000006"}]
    output = capsys.readouterr().out
    assert "RuntimeError" in output and "+1000" not in output
