import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

PURDUE_TZ = ZoneInfo("America/Indiana/Indianapolis")
FOOD = "Free Food"
STUFF = "Free Stuff"
PERK_CHOICES = ("all", "food", "stuff", "both")


def parse_datetime(value):
    if not isinstance(value, str):
        return None

    try:
        date = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None

    if date.tzinfo is None or date.utcoffset() is None:
        return None

    return date


def matches_perk(perks, preference):
    if preference == "food":
        return FOOD in perks
    elif preference == "stuff":
        return STUFF in perks
    elif preference == "both":
        return FOOD in perks and STUFF in perks
    else:
        return FOOD in perks or STUFF in perks


def process_events(raw_events, preference="all", now=None):
    if preference not in PERK_CHOICES:
        raise ValueError("Invalid perk preference")

    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Missing timezone")

    processed = {}

    for raw in raw_events:
        if not isinstance(raw, dict):
            continue

        event_id = str(raw.get("id", ""))

        if not event_id.isascii() or not event_id.isdecimal():
            continue

        if raw.get("status") not in (None, "Approved"):
            continue

        # Filter events based on free food and free stuff
        perks = raw.get("benefitNames") or []

        if not isinstance(perks, list):
            continue

        perks = [perk for perk in perks if perk in (FOOD, STUFF)]

        if not matches_perk(perks, preference):
            continue

        start = parse_datetime(raw.get("startsOn"))
        end = parse_datetime(raw.get("endsOn"))

        if start is None or end is None:
            continue

        if end < start or end <= now:
            continue

        title = raw.get("name")
        location = raw.get("location")
        organization = raw.get("organizationName")

        if not isinstance(title, str) or not title.strip():
            continue

        if not isinstance(location, str):
            location = ""

        if not isinstance(organization, str):
            organization = ""

        event = {
            "id": event_id,
            "name": title.strip(),
            "organization": organization.strip(),
            "location": location.strip(),
            "perks": sorted(set(perks)),
            "starts_at_utc": start.astimezone(timezone.utc).isoformat(),
            "ends_at_utc": end.astimezone(timezone.utc).isoformat(),
            "starts_at_local": start.astimezone(PURDUE_TZ).isoformat(),
            "ends_at_local": end.astimezone(PURDUE_TZ).isoformat(),
            "url": f"https://boilerlink.purdue.edu/event/{event_id}",
        }

        # Using the event ID prevents duplicate events
        processed[event_id] = event

    events = list(processed.values())
    events.sort(key=lambda event: (event["starts_at_utc"], event["id"]))

    return events


def main():
    parser = argparse.ArgumentParser(
        description="Filter BoilerLink events with free perks"
    )

    parser.add_argument(
        "--input", type=Path, default=Path("data/events.json")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed_events.json")
    )
    parser.add_argument(
        "--perk", choices=PERK_CHOICES, default="all"
    )

    args = parser.parse_args()

    try:
        with open(args.input, "r", encoding="utf-8") as file:
            payload = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        parser.exit(1, f"Error reading input file: {error}\n")

    if not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
        parser.exit(1, "Invalid event data\n")

    now = datetime.now(timezone.utc)
    raw_events = payload["value"]
    events = process_events(raw_events, args.perk, now)

    result = {
        "generated_at_utc": now.isoformat(),
        "timezone": "America/Indiana/Indianapolis",
        "perk_filter": args.perk,
        "count": len(events),
        "events": events,
    }

    # Save the processed events
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = args.output.with_name(args.output.name + ".tmp")

    try:
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(result, file, indent=2, ensure_ascii=False)
            file.write("\n")

        temp_path.replace(args.output)

    except OSError as error:
        temp_path.unlink(missing_ok=True)
        parser.exit(1, f"Error saving events: {error}\n")

    print(f"Processed {len(raw_events)} raw events")
    print(f"Found {len(events)} matching events")
    print(f"Perk filter: {args.perk}")
    print(f"Saved to: {args.output}")

    for event in events[:5]:
        local = datetime.fromisoformat(event["starts_at_local"])
        perks = ", ".join(event["perks"])
        print(f"{local:%a %b %d, %I:%M %p} | {perks} | {event['name']}")


if __name__ == "__main__":
    main()