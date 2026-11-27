# Unit tests for the process_events module
# Makes use of the same logic as Unit Testing from Jupiter for JAVA.
# Concept Learnt and adapted using AI. Code is, however, written by myself. 

import unittest
from datetime import datetime, timezone
from src.process_events import matches_perk, parse_datetime, process_events

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc)


def raw_event(event_id, perks, start="2026-11-28T18:00:00Z",
              end="2026-11-28T19:00:00Z", status="Approved"):
    return {
        "id": event_id,
        "name": f"Event {event_id}",
        "startsOn": start,
        "endsOn": end,
        "benefitNames": perks,
        "status": status,
        "location": "WALC",
        "organizationName": "Example Organization"
    }


class EventProcessorTests(unittest.TestCase):

    def setUp(self):
        self.records = [
            raw_event(10, ["Free Food"]),
            raw_event(11, ["Free Stuff"]),
            raw_event(12, ["Free Food", "Free Stuff"]),
            raw_event(13, []),
            raw_event(14, ["Free Food"],
                      "2026-11-25T18:00:00Z",
                      "2026-11-25T19:00:00Z"),
            raw_event(15, ["Free Food"], status="Cancelled")
        ]

    # Tests for perk filtering

    def test_food(self):
        events = process_events(self.records, "food", NOW)
        ids = [event["id"] for event in events]

        self.assertEqual(ids, ["10", "12"])

    def test_stuff(self):
        events = process_events(self.records, "stuff", NOW)
        ids = [event["id"] for event in events]

        self.assertEqual(ids, ["11", "12"])

    def test_all(self):
        events = process_events(self.records, "all", NOW)

        self.assertEqual(len(events), 3)

    def test_both(self):
        events = process_events(self.records, "both", NOW)

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["id"], "12")

    # Tests for event validation

    def test_past_event(self):
        events = process_events([self.records[4]], "all", NOW)

        self.assertEqual(len(events), 0)

    def test_cancelled_event(self):
        events = process_events([self.records[5]], "all", NOW)

        self.assertEqual(len(events), 0)

    def test_ongoing_event(self):
        event = raw_event(20, ["Free Food"],
                          "2026-11-27T17:00:00Z",
                          "2026-11-27T19:00:00Z")

        events = process_events([event], "all", NOW)

        self.assertEqual(len(events), 1)

    def test_timezone(self):
        events = process_events([self.records[0]], "all", NOW)

        self.assertEqual(
            events[0]["starts_at_local"],
            "2026-11-28T13:00:00-05:00"
        )

    def test_url(self):
        events = process_events([self.records[0]], "all", NOW)

        self.assertEqual(
            events[0]["url"],
            "https://boilerlink.purdue.edu/event/10"
        )

    def test_duplicates(self):
        records = [self.records[0], self.records[0]]
        events = process_events(records, "all", NOW)

        self.assertEqual(len(events), 1)

    def test_sorting(self):
        early = raw_event(30, ["Free Food"],
                          "2026-11-28T15:00:00Z",
                          "2026-11-28T16:00:00Z")

        events = process_events([self.records[0], early], "all", NOW)

        self.assertEqual(events[0]["id"], "30")
        self.assertEqual(events[1]["id"], "10")

    def test_invalid_events(self):
        records = [
            raw_event("../../unsafe", ["Free Food"]),
            raw_event(21, ["Free Food"], start="not a date"),
            raw_event(22, ["Free Food"], start="2026-11-28T18:00:00"),
            raw_event(23, ["Free Food"],
                      "2026-11-28T18:00:00Z",
                      "2026-11-28T17:00:00Z")
        ]

        events = process_events(records, "all", NOW)

        self.assertEqual(events, [])

    def test_parse_datetime(self):
        self.assertIsNone(parse_datetime(None))

    def test_matches_perk(self):
        self.assertTrue(matches_perk(["Free Food"], "all"))


if __name__ == "__main__":
    unittest.main()