import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.app import create_app
from src.store_events import initialize_database, sync_events

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc)


def make_event(event_id, name, perks, start="2026-11-30T18:00:00+00:00",
               end="2026-11-30T19:00:00+00:00"):
    return {
        "id": str(event_id),
        "name": name,
        "organization": "Purdue Example Club",
        "location": "WALC",
        "perks": perks,
        "starts_at_utc": start,
        "ends_at_utc": end
    }


class FilterTests(unittest.TestCase):
    def setUp(self):
        # Use a separate database so the tests don't change saved events.
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db_path = Path(self.folder.name) / "events.db"
        connection = sqlite3.connect(self.db_path)

        records = [
            make_event(111, "Food Only Event", ["Free Food"]),
            make_event(222, "Stuff Only Event", ["Free Stuff"]),
            make_event(333, "Both Perks Event", ["Free Food", "Free Stuff"]),
            make_event(444, "Past Event With Long End", ["Free Food"],
                       "2026-09-01T18:00:00+00:00", "2027-04-01T18:00:00+00:00")
        ]
        try:
            initialize_database(connection)
            sync_events(connection, records, NOW)
        finally:
            connection.close()

        self.app = create_app(self.db_path)
        self.app.config["TESTING"] = True
        self.app.config["NOW_PROVIDER"] = lambda: NOW
        self.client = self.app.test_client()

    def get_page(self, url="/"):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_all(self):
        page = self.get_page()
        self.assertIn("Food Only Event", page)
        self.assertIn("Stuff Only Event", page)
        self.assertIn("Both Perks Event", page)
        self.assertNotIn("Past Event With Long End", page)
        self.assertIn("<strong>3</strong>", page)
        self.assertEqual(page, self.get_page("/?perk=all"))

    def test_food(self):
        page = self.get_page("/?perk=food")
        self.assertIn("Food Only Event", page)
        self.assertIn("Both Perks Event", page)
        self.assertNotIn("Stuff Only Event", page)
        self.assertIn("<strong>2</strong>", page)

    def test_stuff(self):
        page = self.get_page("/?perk=stuff")
        self.assertIn("Stuff Only Event", page)
        self.assertIn("Both Perks Event", page)
        self.assertNotIn("Food Only Event", page)
        self.assertIn("<strong>2</strong>", page)

    def test_both(self):
        page = self.get_page("/?perk=both")
        self.assertIn("Both Perks Event", page)
        self.assertNotIn("Food Only Event", page)
        self.assertNotIn("Stuff Only Event", page)
        self.assertIn("<strong>1</strong>", page)

    def test_navigation(self):
        page = self.get_page("/?perk=food")
        self.assertIn('href="/?perk=all"', page)
        self.assertIn('href="/?perk=food" aria-current="page"', page)
        self.assertIn('href="/?perk=stuff"', page)
        self.assertIn('href="/?perk=both"', page)
        self.assertIn('aria-label="Filter events by perk"', page)
        self.assertIn('class="filter-tab active"', page)

    def test_invalid_filter(self):
        page = self.get_page("/?perk=unexpected")
        self.assertIn("Food Only Event", page)
        self.assertIn("Stuff Only Event", page)
        self.assertIn("Both Perks Event", page)
        self.assertIn('href="/?perk=all" aria-current="page"', page)

    def test_read_only(self):
        before = self.db_path.read_bytes()
        self.get_page("/?perk=both")
        self.assertEqual(self.db_path.read_bytes(), before)

    def test_css(self):
        response = self.client.get("/static/styles.css")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertIn(".filter-tab.active", response.get_data(as_text=True))
        finally:
            response.close()


if __name__ == "__main__":
    unittest.main()