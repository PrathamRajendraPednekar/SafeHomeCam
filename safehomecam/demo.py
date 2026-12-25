"""Scripted walkthrough: no camera, no ML, no network, nothing written to disk.

Nobody is identified: the names below are fixed text.
"""
from .events import UNKNOWN, EventEngine, FaceResult
from .notifications import SimulatedNotifier
from .storage import EventRecorder, EventStore

OWNER = "Demo Owner"
SCENES = [
    ("Owner shows Help", "Help", [OWNER]),
    ("Owner shows Call", "Call", [OWNER]),
    ("Owner shows Danger", "Danger", [OWNER]),
    ("Stranger tries to arm SafeHouse Mode", "ThumbsUp", [UNKNOWN]),
    ("Owner arms SafeHouse Mode", "ThumbsUp", [OWNER]),
    ("Unknown person appears", None, [UNKNOWN]),
    ("Owner disarms SafeHouse Mode", "ThumbsDown", [OWNER]),
]


class ConsoleLog(EventRecorder):
    """Prints each event and keeps it, marked simulated, in a temporary in-memory store."""

    def record(self, event):
        super().record(event)
        print(f"  [SIMULATED EVENT] {event.event_type} | SafeHouse {'ON' if event.armed else 'OFF'}")


def run_demo(config):
    print("SafeHomeCam DEMO: simulated events; the camera is off and nothing is sent.\n")
    notifier = SimulatedNotifier()
    now = 0.0
    store = EventStore()
    engine = EventEngine(OWNER, notifier, ConsoleLog(store, simulated=True, clock=lambda: now),
                         play=lambda name: print(f"  [SIMULATED SOUND] {name}"))
    for title, gesture, faces in SCENES:
        print(title)
        for _ in range(8):  # four simulated seconds
            engine.update(gesture, FaceResult(tuple(faces), now), now)
            now += 0.5
        engine.update(None, FaceResult((), now), now)
        now += 6
        print()
    print(f"{store.count(simulated=True)} simulated events. Nothing was saved. "
          "For a sample history, run: python Main.py stats --demo")
    return engine, notifier, store
