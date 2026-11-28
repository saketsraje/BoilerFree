import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.store_events import (
    get_upcoming_events,
    initialize_database,
    load_snapshot,
    normalize_event,
    sync_events
)

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc)


def event(event_id, perks=None, name=None,
          starts="2026-11-28T18:00:00Z", ends="2026-11-28T19:00:00Z"):
    if perks is None:
        perks = ["Free Food"]
    if name is None:
        name = f"Event {event_id}"

    # Temporary helper dictionary for testing. Locations and times are fixed for simplicity.
    return {
        "id": str(event_id),
        "name": name,
        "organization": "Example Org",
        "location": "WALC",
        "perks": list(perks),
        "starts_at_utc": starts,
        "ends_at_utc": ends,
        "starts_at_local": "2026-11-28T13:00:00-05:00",
        "ends_at_local": "2026-11-28T14:00:00-05:00",
        "url": f"https://boilerlink.purdue.edu/event/{event_id}"
    }


class StoreEventsTests(unittest.TestCase):
    def setUp(self):
        # For testing purposes, made use of an in-memory SQLite database
        # mimics a real database for testing purposes
        self.db = sqlite3.connect(":memory:")
        initialize_database(self.db)

    def tearDown(self):
        self.db.close()

    def test_first_import(self):
        added, removed = sync_events(self.db, [event(1), event(2)], NOW)
        events = get_upcoming_events(self.db, now=NOW)

        self.assertEqual(len(added), 2)
        self.assertEqual(removed, 0)
        self.assertEqual(len(events), 2)

    def test_update_event(self):
        sync_events(self.db, [event(1)], NOW)
        before = get_upcoming_events(self.db, now=NOW)[0]

        later = NOW + timedelta(hours=1)
        added, removed = sync_events(self.db, [event(1, name="Renamed")], later)
        after = get_upcoming_events(self.db, now=later)[0]

        self.assertEqual(len(added), 0)
        self.assertEqual(removed, 0)
        self.assertEqual(after["name"], "Renamed")
        self.assertEqual(after["first_seen_utc"], before["first_seen_utc"])
        self.assertNotEqual(after["last_seen_utc"], before["last_seen_utc"])

    def test_new_event(self):
        sync_events(self.db, [event(1)], NOW)
        added, removed = sync_events(self.db, [event(1), event(3)], NOW)

        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["id"], "3")
        self.assertEqual(removed, 0)

    def test_missing_event(self):
        sync_events(self.db, [event(1), event(2)], NOW)
        added, removed = sync_events(self.db, [event(2)], NOW)
        events = get_upcoming_events(self.db, now=NOW)
        row = self.db.execute("SELECT is_listed FROM events WHERE id = ?", ("1",)).fetchone()

        self.assertEqual(removed, 1)
        self.assertEqual(len(events), 1)
        self.assertEqual(row[0], 0)

    def test_filters(self):
        records = [
            event(1),
            event(2, ["Free Stuff"]),
            event(3, ["Free Food", "Free Stuff"])
        ]
        sync_events(self.db, records, NOW)

        food = get_upcoming_events(self.db, "food", NOW)
        stuff = get_upcoming_events(self.db, "stuff", NOW)
        both = get_upcoming_events(self.db, "both", NOW)

        self.assertEqual(len(food), 2)
        self.assertEqual(len(stuff), 2)
        self.assertEqual(len(both), 1)
        self.assertEqual(both[0]["id"], "3")

    def test_new_flag(self):
        sync_events(self.db, [event(1)], NOW)
        events = get_upcoming_events(self.db, now=NOW)
        self.assertTrue(events[0]["is_new"])

        later = NOW + timedelta(hours=24, minutes=30)
        events = get_upcoming_events(self.db, now=later)
        self.assertFalse(events[0]["is_new"])

    def test_ended_event(self):
        old = event(1, starts="2026-11-26T17:00:00Z",
                    ends="2026-11-26T18:00:00Z")
        sync_events(self.db, [old], NOW)
        events = get_upcoming_events(self.db, now=NOW)

        self.assertEqual(events, [])

    def test_invalid_event(self):
        sync_events(self.db, [event(1)], NOW)
        bad = event(2, starts="not a date")

        with self.assertRaises(ValueError):
            sync_events(self.db, [event(3), bad], NOW)

        count = self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        self.assertEqual(count, 1)
        self.assertEqual(len(get_upcoming_events(self.db, now=NOW)), 1)

    def test_duplicate_ids(self):
        with self.assertRaises(ValueError):
            sync_events(self.db, [event(1), event(1)], NOW)

    def test_snapshot_filter(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot.json"
            data = {"perk_filter": "stuff", "events": [event(1)]}
            path.write_text(json.dumps(data), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "perk_filter"):
                load_snapshot(path)

            data["perk_filter"] = "all"
            path.write_text(json.dumps(data), encoding="utf-8")
            events = load_snapshot(path)
            self.assertEqual(len(events), 1)

    def test_normalization(self):
        record = event(5)
        record["starts_at_utc"] = "2026-11-28T13:00:00-05:00"
        record["starts_at_local"] = "incorrect time"
        record["url"] = "incorrect URL"
        result = normalize_event(record)

        self.assertEqual(result["starts_at_utc"], "2026-11-28T18:00:00.000000+00:00")
        self.assertEqual(result["starts_at_local"], "2026-11-28T13:00:00-05:00")
        self.assertEqual(result["url"], "https://boilerlink.purdue.edu/event/5")

    def test_returning_event(self):
        sync_events(self.db, [event(1)], NOW)
        sync_events(self.db, [], NOW)
        added, removed = sync_events(self.db, [event(1)], NOW)
        events = get_upcoming_events(self.db, now=NOW)

        self.assertEqual(len(added), 0)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["is_listed"], 1)


if __name__ == "__main__":
    unittest.main()