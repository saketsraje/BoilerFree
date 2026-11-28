import argparse
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_INPUT = Path("data/processed_events.json")
DEFAULT_DB = Path("data/events.db")
PURDUE_TZ = ZoneInfo("America/Indiana/Indianapolis")
FOOD = "Free Food"
STUFF = "Free Stuff"
PERK_CHOICES = ("all", "food", "stuff", "both")


def initialize_database(connection):
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS events (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            organization TEXT NOT NULL,
            location TEXT NOT NULL,
            perks_json TEXT NOT NULL,
            has_food INTEGER NOT NULL CHECK (has_food IN (0, 1)),
            has_stuff INTEGER NOT NULL CHECK (has_stuff IN (0, 1)),
            starts_at_utc TEXT NOT NULL,
            ends_at_utc TEXT NOT NULL,
            starts_at_local TEXT NOT NULL,
            ends_at_local TEXT NOT NULL,
            url TEXT NOT NULL,
            first_seen_utc TEXT NOT NULL,
            last_seen_utc TEXT NOT NULL,
            is_listed INTEGER NOT NULL DEFAULT 1 CHECK (is_listed IN (0, 1))
        );
        CREATE INDEX IF NOT EXISTS idx_events_listed_start
            ON events(is_listed, starts_at_utc);
        CREATE INDEX IF NOT EXISTS idx_events_first_seen
            ON events(first_seen_utc);
    """)


def utc_datetime(value):
    if not isinstance(value, str):
        raise ValueError("Invalid timestamp")

    date = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if date.tzinfo is None or date.utcoffset() is None:
        raise ValueError("Missing timezone")

    return date.astimezone(timezone.utc)


def as_utc_string(date):
    if date.tzinfo is None or date.utcoffset() is None:
        raise ValueError("Missing timezone")

    return date.astimezone(timezone.utc).isoformat(timespec="microseconds")


def load_snapshot(path):
    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise ValueError("Invalid event data")

    if data.get("perk_filter") != "all":
        raise ValueError("perk_filter must be all")

    return data["events"]

# Test if the event has valid ID, name, perks, and timestamps before syncing
def normalize_event(record):
    if not isinstance(record, dict):
        raise ValueError("Invalid event")

    event_id = str(record.get("id", ""))
    if not event_id.isascii() or not event_id.isdecimal():
        raise ValueError("Invalid event ID")

    name = record.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing event name")

    raw_perks = record.get("perks")
    if not isinstance(raw_perks, list):
        raise ValueError("Invalid perks")

    perks = []
    for perk in raw_perks:
        if not isinstance(perk, str):
            raise ValueError("Invalid perk")
        if perk in (FOOD, STUFF) and perk not in perks:
            perks.append(perk)

    if not perks:
        raise ValueError("No free perks")
    perks.sort()

    start = utc_datetime(record.get("starts_at_utc"))
    end = utc_datetime(record.get("ends_at_utc"))
    if end < start:
        raise ValueError("Invalid event duration")

    organization = record.get("organization", "")
    location = record.get("location", "")
    if not isinstance(organization, str) or not isinstance(location, str):
        raise ValueError("Invalid organization or location")

    return {
        "id": event_id,
        "name": name.strip(),
        "organization": organization.strip(),
        "location": location.strip(),
        "perks_json": json.dumps(perks, ensure_ascii=False),
        "has_food": int(FOOD in perks),
        "has_stuff": int(STUFF in perks),
        "starts_at_utc": as_utc_string(start),
        "ends_at_utc": as_utc_string(end),
        "starts_at_local": start.astimezone(PURDUE_TZ).isoformat(),
        "ends_at_local": end.astimezone(PURDUE_TZ).isoformat(),
        "url": f"https://boilerlink.purdue.edu/event/{event_id}"
    }

# Sync events to the database, marking missing events as unlisted and adding new events if necessary.
def sync_events(connection, events, now=None):
    if now is None:
        now = datetime.now(timezone.utc)
    timestamp = as_utc_string(now)

    # Check the whole snapshot before changing the database.
    normalized = []
    current_ids = set()

    for record in events:
        event = normalize_event(record)
        if event["id"] in current_ids:
            raise ValueError("Duplicate event ID")
        current_ids.add(event["id"])
        normalized.append(event)

    old_ids = set()
    listed_ids = set()
    new_events = []

    for event_id, is_listed in connection.execute("SELECT id, is_listed FROM events"):
        old_ids.add(event_id)
        if is_listed == 1:
            listed_ids.add(event_id)

    unlisted = len(listed_ids - current_ids)

    # Missing events stay in the database but are no longer listed.
    with connection:
        connection.execute("UPDATE events SET is_listed = 0 WHERE is_listed = 1")

        for event in normalized:
            if event["id"] not in old_ids:
                new_events.append(event)

            values = event.copy()
            values["seen_at"] = timestamp

            connection.execute("""
                INSERT INTO events (
                    id, name, organization, location, perks_json,
                    has_food, has_stuff, starts_at_utc, ends_at_utc,
                    starts_at_local, ends_at_local, url,
                    first_seen_utc, last_seen_utc, is_listed
                ) VALUES (
                    :id, :name, :organization, :location, :perks_json,
                    :has_food, :has_stuff, :starts_at_utc, :ends_at_utc,
                    :starts_at_local, :ends_at_local, :url,
                    :seen_at, :seen_at, 1
                )
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    organization = excluded.organization,
                    location = excluded.location,
                    perks_json = excluded.perks_json,
                    has_food = excluded.has_food,
                    has_stuff = excluded.has_stuff,
                    starts_at_utc = excluded.starts_at_utc,
                    ends_at_utc = excluded.ends_at_utc,
                    starts_at_local = excluded.starts_at_local,
                    ends_at_local = excluded.ends_at_local,
                    url = excluded.url,
                    last_seen_utc = excluded.last_seen_utc,
                    is_listed = 1
            """, values)

    return new_events, unlisted


def get_upcoming_events(connection, perk="all", now=None, newly_seen_within_hours=24):
    if now is None:
        now = datetime.now(timezone.utc)

    if perk == "food":
        condition = "has_food = 1"
    elif perk == "stuff":
        condition = "has_stuff = 1"
    elif perk == "both":
        condition = "(has_food = 1 AND has_stuff = 1)"
    elif perk == "all":
        condition = "(has_food = 1 OR has_stuff = 1)"
    else:
        raise ValueError("Invalid perk filter")

    query = f"""
        SELECT * FROM events
        WHERE is_listed = 1 AND ends_at_utc > ? AND {condition}
        ORDER BY starts_at_utc, id
    """
    cursor = connection.cursor()
    cursor.row_factory = sqlite3.Row
    cursor.execute(query, (as_utc_string(now),))
    cutoff = as_utc_string(now - timedelta(hours=newly_seen_within_hours))

    events = []
    for row in cursor:
        event = dict(row)
        event["perks"] = json.loads(event.pop("perks_json"))
        event["is_new"] = event["first_seen_utc"] >= cutoff
        events.append(event)
    cursor.close()

    return events


def main():
    parser = argparse.ArgumentParser(description="Store BoilerFree events")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()

    try:
        events = load_snapshot(args.input)
        args.db.parent.mkdir(parents=True, exist_ok=True)

        connection = sqlite3.connect(args.db)
        try:
            # Initialize the database and synchronize events with the snapshot
            # Only load events from snapshot that are upcoming or currently listed.

            initialize_database(connection)
            new_events, unlisted = sync_events(connection, events)
            total = connection.execute(
                "SELECT COUNT(*) FROM events WHERE is_listed = 1"
            ).fetchone()[0]
        finally:
            connection.close()

    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Error storing events: {error}\n")

    print(f"Snapshot events: {len(events)}")
    print(f"Currently listed: {total}")
    print(f"New events: {len(new_events)}")
    print(f"Unlisted events: {unlisted}")
    print(f"Saved to: {args.db}")

    new_events.sort(key=lambda event: event["starts_at_utc"])
    for event in new_events[:5]:
        date = datetime.fromisoformat(event["starts_at_local"])
        print(f"NEW | {date:%Y-%m-%d %I:%M %p} | {event['name']}")


if __name__ == "__main__":
    main()