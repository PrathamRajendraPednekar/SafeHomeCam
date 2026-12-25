"""Local alerts. This version cannot send anything outside this computer."""
import sqlite3
import threading

from .config import ROOT


class LocalNotifier:
    """Keeps a local history of the messages that would have been sent."""

    def __init__(self, store):
        self._store = store

    def _simulate(self, channel, recipient, message):
        try:
            self._store.add_notification(channel, recipient, message)
        except sqlite3.Error as error:
            print(f"[HISTORY] could not save notification: {type(error).__name__}")
        return "simulated"

    def sms(self, recipient, message):
        return self._simulate("sms", recipient, message)

    def call(self, recipient, message):
        return self._simulate("call", recipient, message)


class SimulatedNotifier:
    """Command line demo: prints what would have been sent."""

    def __init__(self):
        self.sent = []

    def _simulate(self, kind, recipient, message):
        self.sent.append((kind, recipient, message))
        print(f"  [SIMULATED {kind} -> {recipient}] {message}")
        return "simulated"

    def sms(self, recipient, message):
        return self._simulate("SMS", recipient, message)

    def call(self, recipient, message):
        return self._simulate("CALL", recipient, message)


def build_notifier(config, store):
    """Always local, whatever the settings say."""
    if config.enable_notifications:
        print("ENABLE_NOTIFICATIONS is ignored: this version never sends SMS or calls.")
    return LocalNotifier(store)


def play_sound(name):
    """Play a bundled sound without blocking the camera loop."""
    def job():
        try:
            from playsound3 import playsound

            playsound(ROOT / name)
        except Exception as error:
            print(f"[SOUND] could not play {name}: {type(error).__name__}")

    threading.Thread(target=job, daemon=True).start()
