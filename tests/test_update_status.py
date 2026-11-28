import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.app import create_app
from src.store_events import initialize_database, sync_events

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc)


class UpdateStatusTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "events.db"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        initialize_database(self.db)
        self.app = create_app(self.path)
        self.app.config["TESTING"] = True
        self.app.config["NOW_PROVIDER"] = lambda: NOW
        self.client = self.app.test_client()
        self.event = {
            "id": "1",
            "name": "Pizza Night",
            "organization": "Sample Club",
            "location": "WALC",
            "perks": ["Free Food"],
            "starts_at_utc": "2026-11-30T18:00:00+00:00",
            "ends_at_utc": "2026-11-30T19:00:00+00:00"
        }

    def test_timestamp_changes(self):
        sync_events(self.db, [self.event], NOW)
        before = self.client.get("/update-status").get_json()["latest"]
        sync_events(self.db, [self.event], NOW + timedelta(minutes=1))
        after = self.client.get("/update-status").get_json()["latest"]
        self.assertEqual(datetime.fromisoformat(before), NOW)
        self.assertEqual(datetime.fromisoformat(after), NOW + timedelta(minutes=1))

    def test_status_read_only(self):
        sync_events(self.db, [self.event], NOW)
        before = self.path.read_bytes()
        response = self.client.get("/update-status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(before, self.path.read_bytes())

    def test_missing_database(self):
        path = Path(self.folder.name) / "missing.db"
        response = create_app(path).test_client().get("/update-status")
        self.assertEqual(response.status_code, 503)
        self.assertFalse(path.exists())

    def test_page_uses_timestamp(self):
        sync_events(self.db, [self.event], NOW)
        latest = self.client.get("/update-status").get_json()["latest"]
        page = self.client.get("/?perk=food").get_data(as_text=True)
        self.assertIn(latest, page)
        self.assertIn("/update-status", page)
        self.assertIn('href="/?perk=food" aria-current="page"', page)


if __name__ == "__main__":
    unittest.main()