import json
import math
import re
from pathlib import Path

# Keep static building data with the source so cron never overwrites it.
with Path(__file__).with_name("campus_buildings.json").open(encoding="utf-8") as file:
    BUILDINGS = json.load(file)

DISTANCE_CHOICES = {
    "250": "250 metres",
    "500": "500 metres",
    "1000": "1 kilometre",
    "all": "No distance limit"
}


def find_building(location, organization=""):
    text = " ".join(re.findall(r"[a-z0-9]+", location.lower()))
    campus_text = text + " " + organization.lower()
    if re.search(r"\b(indianapolis|indy|iupui)\b", campus_text):
        return None

    matches = []
    for code, building in BUILDINGS.items():
        for alias in [code] + building["aliases"]:
            alias = " ".join(re.findall(r"[a-z0-9]+", alias.lower()))
            # Match complete words rather than parts of unrelated location names.
            if re.search(r"\b" + re.escape(alias) + r"\b", text):
                matches.append(code)
                break

    # A location referring to two different buildings is ambiguous.
    if len(matches) == 1:
        return matches[0]
    return None


def distance_metres(first, second):
    # Haversine measures straight-line distance on Earth's surface.
    # Credits: https://earthscience.stackexchange.com/questions/7485/what-is-the-shortest-path-between-two-points-on-earths-surface
    lat1 = math.radians(first["latitude"])
    lat2 = math.radians(second["latitude"])
    delta_lat = lat2 - lat1
    delta_lon = math.radians(second["longitude"] - first["longitude"])
    a = math.sin(delta_lat / 2) ** 2
    a += math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(min(1, a)))


def nearby_events(events, origin, radius):
    limit = None if radius == "all" else int(radius)
    results = []
    unknown = 0

    for event in events:
        code = find_building(event["location"], event["organization"])
        if code is None:
            unknown += 1
            continue

        distance = distance_metres(BUILDINGS[origin], BUILDINGS[code])
        if limit is not None and distance > limit:
            continue

        # Created so as to avoid modifying the original event data or the database.
        card = event.copy()
        card["building_code"] = code
        card["distance_m"] = round(distance)
        results.append((distance, card))

    # The original events are chronological, so equal distances retain time order.
    results.sort(key=lambda item: item[0])
    return [card for distance, card in results], unknown