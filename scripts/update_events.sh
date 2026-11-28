#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="$PROJECT_ROOT/data"

# Cron does not use the same PATH as the terminal for MAC devices.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

mkdir -p "$DATA_DIR"

valid_time() {
    [[ "$1" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]]
}

if [ "${1:-}" = "--cron-entry" ]; then
    if [ "$#" -eq 1 ]; then
        schedule="0 8,12,16,20 * * *"
    elif [ "$#" -eq 2 ] && valid_time "$2"; then
        hour=${2%:*}
        minute=${2#*:}
        schedule="$((10#$minute)) $((10#$hour)) * * *"
    else
        echo "Invalid cron time. Expected HH:MM." >&2
        exit 2
    fi
    echo "$schedule /bin/bash \"$PROJECT_ROOT/scripts/update_events.sh\" >> \"$DATA_DIR/update.log\" 2>&1"
    exit 0
fi

if [ -n "${BOILERFREE_PYTHON:-}" ]; then
    PYTHON="$BOILERFREE_PYTHON"
elif [ -x "$PROJECT_ROOT/.venv/bin/python3" ]; then
    PYTHON="$PROJECT_ROOT/.venv/bin/python3"
else
    PYTHON=python3
fi

if ! command -v "$PYTHON" >/dev/null || ! command -v jq >/dev/null; then
    echo "Python or jq is missing." >&2
    exit 1
fi

if [ "$#" -ne 0 ]; then
    if [ "$#" -ne 2 ] || [ "$1" != "--at" ] || ! valid_time "$2"; then
        echo "Invalid arguments. Expected --at HH:MM or --cron-entry [HH:MM]." >&2
        exit 2
    fi

    # Schedule the update for the specified time today.
    # Allowing for running this script at a specific time without using cron.
    "$PYTHON" - "$2" <<'PY'

import sys
import time
from datetime import datetime

hour, minute = map(int, sys.argv[1].split(":"))
now = datetime.now()
target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
delay = target.timestamp() - now.timestamp()

if delay <= 0:
    sys.exit("Choose a time later today.")

print(f"Update scheduled for {target:%I:%M %p}", flush=True)
time.sleep(delay)
PY
fi

# A second update could overwrite files while the first one is using them.
LOCK_DIR="$DATA_DIR/.boilerfree-update.lock"
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
    echo "BoilerFree update already running (or stale lock)." >&2
    exit 1
fi
trap 'rmdir "$LOCK_DIR"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

cd "$PROJECT_ROOT"
echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] BoilerFree update started"

./scripts/fetch_events.sh

# An empty response might be an API problem over just having no events.
if ! jq -e '(.value | type) == "array" and (.value | length) > 0' data/events.json >/dev/null; then
    echo "Update aborted: empty or invalid raw data. Existing database untouched." >&2
    exit 1
fi

# Process only upcoming events to avoid showing past events.
"$PYTHON" src/process_events.py --perk all

if ! jq -e '.perk_filter == "all" and (.events | type) == "array" and (.events | length) > 0 and .count == (.events | length)' data/processed_events.json >/dev/null; then
    echo "Update aborted: processed snapshot is empty or incomplete. Existing database untouched." >&2
    exit 1
fi

"$PYTHON" src/store_events.py
echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] BoilerFree update completed successfully"