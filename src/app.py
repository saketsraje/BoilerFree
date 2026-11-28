# Main Flask file to run app
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from flask import Flask, render_template, request, jsonify
from .store_events import PURDUE_TZ, PERK_CHOICES, get_upcoming_events

from .nearby_events import BUILDINGS, DISTANCE_CHOICES, nearby_events

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE = PROJECT_ROOT / "data" / "events.db"


def format_event(event):
    start = datetime.fromisoformat(event["starts_at_local"])
    start = start.astimezone(PURDUE_TZ)

    return {
        "name": event["name"],
        "organization": event["organization"] or "Student organization",
        "location": event["location"] or "See event details",
        "perks": event["perks"],
        "url": event["url"],
        "is_new": event["is_new"],
        "day_key": start.date().isoformat(),
        "day_heading": f"{start:%A, %B} {start.day}",
        "starts_at_local": start.isoformat(),
        "time": start.strftime("%I:%M %p").lstrip("0"),
        "distance_m": event.get("distance_m"),
        "building_code": event.get("building_code")
    }


def group_events(events):
    groups = {}

    for event in events:
        card = format_event(event)
        day = card["day_key"]

        if day not in groups:
            groups[day] = {
                "date": day,
                "heading": card["day_heading"],
                "events": []
            }

        groups[day]["events"].append(card)

    return list(groups.values())


def create_app(db_path=None):
    app = Flask(__name__)
    if db_path is None:
        db_path = DEFAULT_DATABASE

    # A separate database and clock keep the tests independent of live data.
    app.config["DATABASE_PATH"] = str(Path(db_path).resolve())
    app.config["NOW_PROVIDER"] = lambda: datetime.now(timezone.utc)

    @app.route("/")
    def index():
        now = app.config["NOW_PROVIDER"]()
        perk = request.args.get("perk", "all").strip().lower()

        # If the perk filter is not valid, default to "all".
        # Prevents website from crashing.
        if perk not in PERK_CHOICES:
            perk = "all"

        # Proximity is an opt-in feature. Event browsing stays chronological.
        nearby_enabled = request.args.get("nearby") == "1"
        building = request.args.get("building", "").strip().upper() if nearby_enabled else ""
        if building not in BUILDINGS:
            building = ""
        radius = request.args.get("radius", "500") if nearby_enabled else "500"
        if radius not in DISTANCE_CHOICES:
            radius = "500"

        unknown_locations = 0

        path = Path(app.config["DATABASE_PATH"])
        groups = []
        total = 0
        last_checked = None

        latest = None

        error = None

        if not path.is_file():
            error = "The event database is not ready yet."
        else:
            try:
                # The website should never change or create the database.
                db_uri = path.as_uri() + "?mode=ro"
                connection = sqlite3.connect(db_uri, uri=True)
                try:
                    # Read the events and update time from the same snapshot.
                    connection.execute("BEGIN")

                    events = get_upcoming_events(connection, perk=perk, now=now)
                    latest = connection.execute(
                        "SELECT MAX(last_seen_utc) FROM events"
                    ).fetchone()[0]
                finally:
                    connection.close()

                # Some BoilerLink events have end dates months after they start.
                upcoming = []
                for event in events:
                    start = datetime.fromisoformat(event["starts_at_utc"])
                    if start >= now:
                        upcoming.append(event)

                if building:
                    upcoming, unknown_locations = nearby_events(upcoming, building, radius)
                    if upcoming:
                        # Keep distance order across dates in the nearby view.
                        groups = [{
                            "heading": "Nearest events first",
                            "events": [format_event(event) for event in upcoming]
                        }]
                else:
                    groups = group_events(upcoming)

                total = len(upcoming)

                if latest:
                    synced = datetime.fromisoformat(latest).astimezone(PURDUE_TZ)
                    last_checked = f"{synced:%b} {synced.day}, {synced:%I:%M:%S %p}"

            except (sqlite3.Error, ValueError, KeyError, TypeError) as exc:
                app.logger.warning("Could not read event database: %s", exc)
                error = "Could not load the saved events."
                groups = []
                total = 0
                last_checked = None
                latest = None

        page = render_template(
            "index.html", groups=groups, total=total,
            last_checked=last_checked, error=error, perk_filter=perk, latest=latest,
            buildings=BUILDINGS, building=building, radius=radius,
            nearby_enabled=nearby_enabled,
            distance_choices=DISTANCE_CHOICES, unknown_locations=unknown_locations
        )

        if error:
            return page, 503
        return page

    @app.route("/update-status")
    def update_status():
        path = Path(app.config["DATABASE_PATH"])

        try:
            connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
            try:
                latest = connection.execute(
                    "SELECT MAX(last_seen_utc) FROM events"
                ).fetchone()[0]
            finally:
                connection.close()
        except sqlite3.Error:
            return jsonify({"latest": None}), 503

        return jsonify({"latest": latest})

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5050, debug=False)