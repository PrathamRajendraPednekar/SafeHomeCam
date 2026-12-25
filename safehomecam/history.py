"""Command line for the event history: list, review, export, delete and statistics."""
import json
from datetime import datetime
from pathlib import Path

from .analytics import summary
from .events import EVENT_TYPES
from .simulation import simulated_store
from .storage import MODES, REVIEWS, EventStore, from_text


def local_time(text):
    """Parse YYYY-MM-DD or YYYY-MM-DDTHH:MM as local time."""
    return datetime.fromisoformat(text).astimezone()


def add_commands(commands):
    events = commands.add_parser("events", help="search, review, export or delete events")
    actions = events.add_subparsers(dest="action", required=True)
    for name, text in (("list", "show matching events"), ("export", "save matching events as CSV")):
        action = actions.add_parser(name, help=text)
        if name == "export":
            action.add_argument("file", type=Path)
        else:
            action.add_argument("--limit", type=int, default=20)
        action.add_argument("--type", choices=EVENT_TYPES)
        action.add_argument("--review", choices=REVIEWS)
        action.add_argument("--mode", choices=MODES)
        action.add_argument("--since", type=local_time, help="YYYY-MM-DD, local time")
        action.add_argument("--until", type=local_time, help="YYYY-MM-DD, not included")
        action.add_argument("--min-confidence", type=float)
        action.add_argument("--search", help="words in the type, mode or review status")
        action.add_argument("--demo", action="store_true", help="use simulated events")
    review = actions.add_parser("review", help="mark an event as correct or a false alarm")
    review.add_argument("id", type=int)
    review.add_argument("status", choices=REVIEWS)
    delete = actions.add_parser("delete", help="permanently delete events")
    which = delete.add_mutually_exclusive_group(required=True)
    which.add_argument("--id", type=int, nargs="+")
    which.add_argument("--before", type=local_time)
    which.add_argument("--all", action="store_true")
    stats = commands.add_parser("stats", help="event and performance summary as JSON")
    stats.add_argument("--output", type=Path)
    stats.add_argument("--demo", action="store_true", help="use simulated events")


def _open(config, demo):
    return simulated_store() if demo else EventStore(config.database_path, config.retention_days)


def run_stats(config, args):
    with _open(config, args.demo) as store:
        text = json.dumps(summary(store, simulated=args.demo), indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
        print(f"Saved {args.output}")
    else:
        print(text)
    return 0


def run_events(config, args):
    if args.action in ("list", "export"):
        filters = {"event_type": args.type, "review": args.review, "mode": args.mode,
                   "since": args.since, "until": args.until, "search": args.search,
                   "min_confidence": args.min_confidence, "simulated": args.demo}
        with _open(config, args.demo) as store:
            if args.action == "export":
                print(f"Exported {store.export_csv(args.file, **filters)} event(s).")
                return 0
            for event in store.events(limit=args.limit, **filters):
                when = from_text(event["occurred_at"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")
                confidence = ("  -  " if event["confidence"] is None
                              else f"{event['confidence']:.3f}")
                print(f"{event['id']:>5}  {when}  {event['event_type']:<14} {confidence}  "
                      f"{event['mode']:<9} {event['review']}"
                      + ("  SIMULATED" if event["simulated"] else ""))
            print(f"{store.count(**filters)} matching event(s).")
        return 0

    with EventStore(config.database_path, config.retention_days) as store:
        if args.action == "review":
            found = store.review(args.id, args.status)
            print("Saved." if found else "No such event.")
            return 0 if found else 1
        if input("This cannot be undone. Type DELETE to continue: ").strip() != "DELETE":
            print("Cancelled.")
            return 1
        deleted = (store.delete_all() if args.all else store.delete(args.id) if args.id
                   else store.delete_before(args.before))
        print(f"Deleted {deleted} event(s).")
        return 0
