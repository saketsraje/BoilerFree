#!/usr/bin/env bash
# BoilerFree milestone 3: Fetch upcoming approved events from BoilerLink

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_URL="${BOILERLINK_API_URL:-https://boilerlink.purdue.edu/api/discovery/event/search}"
DATA_DIR="${BOILERFREE_DATA_DIR:-$PROJECT_ROOT/data}"
PAGE_SIZE="${BOILERLINK_PAGE_SIZE:-100}"

mkdir -p "$DATA_DIR"

TEMP_DIR=$(mktemp -d "$DATA_DIR/.fetch.XXXXXX")
trap 'rm -rf "$TEMP_DIR"' EXIT

CURRENT_TIME=$(date -u +%Y-%m-%dT%H:%M:%SZ)

skip=0
page=0
total=""

echo "Fetching BoilerLink events..."

# Get events one page at a time
while [ "$page" -lt 100 ]; do

    file="$TEMP_DIR/page-$(printf '%03d' "$page").json"

    if ! curl -fsSL --get "$API_URL" \
        --data-urlencode "take=$PAGE_SIZE" \
        --data-urlencode "skip=$skip" \
        --data-urlencode "endsAfter=$CURRENT_TIME" \
        --data-urlencode "status=Approved" \
        --data-urlencode "orderByField=endsOn" \
        --data-urlencode "orderByDirection=ascending" \
        -o "$file"; then

        echo "Failed to fetch events."
        exit 1
    fi

    count=$(jq '.value | length' "$file")

    if [ "$page" -eq 0 ]; then
        total=$(jq -r '."@odata.count" // empty' "$file")
    fi

    skip=$((skip + count))
    page=$((page + 1))

    echo "Page $page: $count events"

    # Stop when all events have been fetched
    if [ -n "$total" ] && [ "$skip" -ge "$total" ]; then
        break
    fi

    if [ "$count" -eq 0 ]; then
        if [ -n "$total" ] && [ "$skip" -lt "$total" ]; then
            echo "Not all events were fetched."
            exit 1
        fi
        break
    fi

done

if [ "$page" -eq 100 ] && [ "$count" -ne 0 ]; then
    if [ -z "$total" ] || [ "$skip" -lt "$total" ]; then
        echo "Too many pages."
        exit 1
    fi
fi

# Combine all pages into one JSON file
jq -s --arg time "$CURRENT_TIME" \
    '{fetchedAt: $time, value: [.[].value[]]}' \
    "$TEMP_DIR"/page-*.json > "$TEMP_DIR/events.json"

mv "$TEMP_DIR/events.json" "$DATA_DIR/events.json"

echo "Saved $skip events to $DATA_DIR/events.json"