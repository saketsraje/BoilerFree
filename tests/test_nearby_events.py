import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.nearby_events import BUILDINGS, distance_metres, find_building, nearby_events


def record(event_id, name, location, perks=None, organization="Example Club"):
    return {
        "id": str(event_id),
        "name": name,
        "organization": organization,
        "location": location,
        "perks": perks or ["Free Food"],
        "starts_at_utc": "2026-11-30T18:00:00+00:00",
        "ends_at_utc": "2026-11-30T19:00:00+00:00"
    }


class NearbyTests(unittest.TestCase):
    def test_code_and_room(self):
        self.assertEqual(find_building("walc B093"), "WALC")
        self.assertEqual(find_building("Hail Purdue Stage-PMU"), "PMU")

    def test_full_name(self):
        self.assertEqual(find_building("Thomas S. and Harvey D. Wilmeth Active Learning Center - Room 2127"), "WALC")
        self.assertEqual(find_building("Beering Hall Lobby"), "BRNG")

    def test_outdoor_location(self):
        self.assertEqual(find_building("Centennial Mall North- Outside WALC"), "WALC")

    def test_unknown_location(self):
        for location in ("Purdue University", "ET 103", "WALCother", "", "WALC or PMU"):
            self.assertIsNone(find_building(location))

    def test_indianapolis(self):
        self.assertIsNone(find_building("WALC", "Club (Indianapolis)"))
        self.assertIsNone(find_building("WALC, Indianapolis"))
        self.assertIsNone(find_building("Campus Center", "USB Indy"))

    def test_distance(self):
        self.assertEqual(distance_metres(BUILDINGS["WALC"], BUILDINGS["WALC"]), 0)
        distance = distance_metres(BUILDINGS["WALC"], BUILDINGS["PMU"])
        self.assertGreater(distance, 250)
        self.assertLess(distance, 500)
        self.assertAlmostEqual(distance, distance_metres(BUILDINGS["PMU"], BUILDINGS["WALC"]))

    def test_radius_and_sorting(self):
        events = [record(1, "Far", "LYLE 1024"), record(2, "Near", "PMU"),
                  record(3, "Here", "WALC"), record(4, "Unknown", "Campus")]
        results, unknown = nearby_events(events, "WALC", "500")
        self.assertEqual([event["name"] for event in results], ["Here", "Near"])
        self.assertEqual(unknown, 1)
        self.assertEqual(results[0]["distance_m"], 0)
        self.assertNotIn("distance_m", events[2])

    def test_any_distance(self):
        events = [record(1, "Far", "LYLE 1024"), record(2, "Here", "WALC")]
        results, unknown = nearby_events(events, "WALC", "all")
        self.assertEqual([event["name"] for event in results], ["Here", "Far"])
        self.assertEqual(unknown, 0)

    def test_equal_distances_keep_time_order(self):
        events = [record(2, "First", "WALC"), record(1, "Second", "WALC B093")]
        results, _ = nearby_events(events, "WALC", "250")
        self.assertEqual([event["id"] for event in results], ["2", "1"])


class NearbyAppTests(unittest.TestCase):
    def setUp(self):
        from src.app import create_app
        from src.store_events import initialize_database, sync_events

        # Keep the test records out of the real event database.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "events.db"
        self.now = datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc)
        events = [record(1, "Union Event", "PMU", ["Free Food", "Free Stuff"]),
                  record(2, "WALC Event", "WALC B093"),
                  record(3, "Far Event", "LYLE 1024"),
                  record(4, "Unmapped Event", "Purdue University"),
                  record(5, "Indy Event", "WALC", organization="Club (Indianapolis)")]
        db = sqlite3.connect(self.path)
        try:
            initialize_database(db)
            sync_events(db, events, self.now)
        finally:
            db.close()
        app = create_app(self.path)
        app.config["TESTING"] = True
        app.config["NOW_PROVIDER"] = lambda: self.now
        self.client = app.test_client()

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_default_view(self):
        page = self.page("/")
        self.assertIn("<strong>5</strong>", page)
        self.assertIn("Unmapped Event", page)
        self.assertIn("Indy Event", page)
        self.assertIn("Monday, November 30", page)
        self.assertNotIn("Nearest events first", page)
        self.assertNotIn('name="radius"', page)
        self.assertNotIn('class="event-distance"', page)
        self.assertIn('href="/?perk=all&amp;nearby=1"', page)

    def test_enable_without_building(self):
        page = self.page("/?nearby=1")
        self.assertIn("<strong>5</strong>", page)
        self.assertIn('name="radius"', page)
        self.assertIn('name="building"', page)
        self.assertNotIn("Nearest events first", page)
        self.assertIn("Unmapped Event", page)

    def test_off_ignores_location_parameters(self):
        self.assertEqual(self.page("/?building=WALC&radius=250"), self.page("/"))
        self.assertEqual(self.page("/?nearby=0&building=WALC&radius=250"), self.page("/"))

    def test_turn_off_preserves_perk(self):
        page = self.page("/?perk=both&nearby=1&building=WALC&radius=500")
        self.assertIn('href="/?perk=both">Turn off nearby events', page)
        page = self.page("/?perk=both")
        self.assertIn("Union Event", page)
        self.assertNotIn("WALC Event", page)
        self.assertNotIn('name="radius"', page)
        self.assertNotIn("Nearest events first", page)

    def test_nearby_view(self):
        page = self.page("/?nearby=1&building=WALC&radius=500")
        self.assertIn("<strong>2</strong>", page)
        self.assertLess(page.index("WALC Event"), page.index("Union Event"))
        self.assertIn("At or near WALC", page)
        self.assertIn("Nearest events first", page)
        self.assertNotIn("Far Event", page)
        self.assertNotIn("Unmapped Event", page)
        self.assertNotIn("Indy Event", page)
        self.assertIn("2 event(s) excluded", page)

    def test_combined_filters(self):
        page = self.page("/?perk=both&nearby=1&building=WALC&radius=500")
        self.assertIn("Union Event", page)
        self.assertNotIn("WALC Event", page)
        self.assertIn('href="/?perk=food&amp;nearby=1&amp;building=WALC&amp;radius=500"', page)
        self.assertIn('name="perk" value="both"', page)
        self.assertIn('value="WALC" selected', page)
        self.assertIn('value="500" selected', page)

    def test_change_building(self):
        page = self.page("/?nearby=1&building=PMU&radius=250")
        self.assertIn("Union Event", page)
        self.assertNotIn("WALC Event", page)

    def test_invalid_filters(self):
        self.assertIn("<strong>5</strong>", self.page("/?nearby=1&building=INVALID&radius=0"))
        self.assertIn("<strong>2</strong>", self.page("/?nearby=1&building=WALC&radius=invalid"))

    def test_read_only(self):
        before = self.path.read_bytes()
        self.page("/?nearby=1&building=WALC&radius=all")
        self.assertEqual(before, self.path.read_bytes())

    def test_update_status_preserved(self):
        page = self.page("/?nearby=1&building=WALC&radius=250")
        response = self.client.get("/update-status")
        self.assertEqual(response.status_code, 200)
        self.assertIn(response.get_json()["latest"], page)
        self.assertIn("/update-status", page)


if __name__ == "__main__":
    unittest.main()