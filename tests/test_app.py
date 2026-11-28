import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

from src.app import create_app
from src.store_events import initialize_database, sync_events

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc)


def event(event_id, name="Pizza Night", start="2026-11-28T18:00:00+00:00",
          end="2026-11-28T19:00:00+00:00", perks=None):
    if perks is None:
        perks = ["Free Food"]

    return {
        "id": str(event_id),
        "name": name,
        "organization": "Example Club",
        "location": "WALC",
        "perks": perks,
        "starts_at_utc": start,
        "ends_at_utc": end
    }


class AppTests(unittest.TestCase):
    def setUp(self):
        # Flask needs a database file, but tests should not touch events.db.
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

    def test_homepage(self):
        sync_events(self.db, [event(1)], NOW)
        response = self.client.get("/")
        page = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("Pizza Night", page)
        self.assertIn("Example Club", page)
        self.assertIn("WALC", page)
        self.assertIn("Free Food", page)
        self.assertIn("1:00 PM ET", page)
        self.assertIn("https://boilerlink.purdue.edu/event/1", page)
        self.assertIn("Database last updated", page)
        self.assertIn("<strong>1</strong>", page)

    def test_empty_database(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("No upcoming events", response.get_data(as_text=True))

    def test_missing_database(self):
        path = Path(self.folder.name) / "missing.db"
        app = create_app(path)
        response = app.test_client().get("/")

        self.assertEqual(response.status_code, 503)
        self.assertFalse(path.exists())

    def test_past_start(self):
        old = event(1, "Old Club Meeting", "2026-09-08T23:00:00+00:00",
                    "2027-04-25T00:00:00+00:00")
        sync_events(self.db, [old, event(2)], NOW)
        page = self.client.get("/").get_data(as_text=True)

        self.assertNotIn("Old Club Meeting", page)
        self.assertIn("Pizza Night", page)

    def test_unlisted_event(self):
        sync_events(self.db, [event(1)], NOW)
        sync_events(self.db, [], NOW)
        page = self.client.get("/").get_data(as_text=True)

        self.assertNotIn("Pizza Night", page)
        self.assertIn("No upcoming events", page)

    def test_grouping_and_order(self):
        late = event(1, "Later Event", "2026-11-29T18:00:00+00:00",
                     "2026-11-29T19:00:00+00:00")
        early = event(2, "Early Event")
        sync_events(self.db, [late, early], NOW)
        page = self.client.get("/").get_data(as_text=True)

        self.assertIn("Saturday, November 28", page)
        self.assertIn("Sunday, November 29", page)
        self.assertLess(page.index("Early Event"), page.index("Later Event"))

    def test_new_tag(self):
        record = event(1, start="2026-11-29T18:00:00+00:00",
                       end="2026-11-29T19:00:00+00:00")
        sync_events(self.db, [record], NOW)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('class="new-tag"', page)

        self.app.config["NOW_PROVIDER"] = lambda: NOW + timedelta(hours=25)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Pizza Night", page)
        self.assertNotIn('class="new-tag"', page)

    def test_both_perks(self):
        record = event(1, perks=["Free Food", "Free Stuff"])
        sync_events(self.db, [record], NOW)
        page = self.client.get("/").get_data(as_text=True)

        self.assertIn('class="perk-tag food"', page)
        self.assertIn('class="perk-tag stuff"', page)

    def test_read_only(self):
        sync_events(self.db, [event(1)], NOW)
        before = self.path.read_bytes()
        self.client.get("/")
        self.assertEqual(self.path.read_bytes(), before)

    def test_css(self):
        response = self.client.get("/static/styles.css")
        self.assertEqual(response.status_code, 200)
        self.assertIn(".event-card", response.get_data(as_text=True))
        response.close()


if __name__ == "__main__":
    unittest.main()