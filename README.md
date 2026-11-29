# BoilerFree

A web-based application which helps Purdue University students discover any upcoming campus events offering free food, merchandise, and/or other perks.

## The Problem

Purdue students frequently fail to take advantage of the available opportunities to enjoy free meals, freebies, and other benefits on campus since finding out about such events involves manually going through BoilerLink. While BoilerLink offers the necessary information on events and perk filters, there is no easy way for students to monitor any new postings without constantly visiting the website.

BoilerFree seeks to change that by gathering all necessary events in one place automatically.

## How It Works

BoilerFree will automatically retrieve upcoming Purdue University events from BoilerLink and identify those offering free food or merchandise.

My Minimum Viable Product (MVP) will include:

1. **Event Retrieval:** `Bash`, `curl`, and `jq` pull the approved upcoming events from the public BoilerLink API across multiple pages and store them in `data/events.json`.
2. **Event Processing:** A `Python` script filters for free food and/or merchandise, removes invalid and duplicate records, converts timestamps to Eastern Time, and sorts events chronologically. The output is saved to `data/processed_events.json`.
3. **Event Storage:** Events are stored in `data/events.db` via **SQLite**. Existing event IDs are simply updated rather than duplicated, and events which are no longer present in a later update are marked as *unlisted* rather than deleted.
4. **Web Interface:** `Flask`, `HTML`, and `CSS` display event names, dates, times, locations, perks, and links to the original BoilerLink listings. The site reads from the local database rather than hitting the API every time a page is loaded.
5. **Event Filtering:** You can filter events by free food, merchandise, or both. Events discovered in the last 24 hours will be marked as **'new'**.
6. **Automatic Updates:** A `Bash` script runs the retrieval, processing, and storage steps in sequence. It can be scheduled via `cron`. A `JavaScript` script polls the database for the update timestamp every 5 seconds and refreshes the website if that timestamp changes.

### System Architecture

![BoilerFree System Architecture](<docs/System Architecture - CS193 Project.drawio.png>)

The system consists of two main processes: automated event collection using Bash and Python, and a student-facing Flask web interface connected through a shared SQLite database.

## Tech Stack

1. **Main Programming Languages:** Python, Bash and Javascrip, with HTML and CSS for the interface.
2. **Bash Utilities:** `curl`, `jq`, and `cron`
3. **Python Libraries:** Flask, `sqlite3`, `json`, `datetime`, `zoneinfo`, `argparse`, `pathlib`, `math` and `re`. Additionally, the `tzdata` package is used when timezone data is not available on the host system.
4. **Data Storage:** SQLite and JSON
5. **External Data Source (API):** https://boilerlink.purdue.edu/api/discovery/event/search
6. **Frontend:** Flask, HTML, CSS and JavaScript. 
7. **Version Control:** Git and GitHub.

## Setup

Run the following commands from a terminal. The main setup uses macOS or Linux. On Windows, use WSL with the Linux dependencies installed, rather than running the Bash scripts directly in PowerShell.

**Prerequisites:**

- Python 3.10 or later, Git, Bash, `curl` and `jq`.
- An internet connection for installing dependencies and retrieving live event data.
- `cron` is only required if you want recurring automatic updates.

On macOS, if `jq` is missing and Homebrew is installed, run `brew install jq`. On Ubuntu/Debian (including WSL), missing dependencies can be installed with:

```bash
sudo apt update
sudo apt install python3 python3-venv git curl jq
```

### 1. Clone the repository

```bash
git clone https://github.com/saketsraje/BoilerFree.git
cd BoilerFree
```

### 2. Create and activate a Python virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Python dependencies

```bash
python3 -m pip install -r requirements.txt
```

### 4. Retrieve and store event data

```bash
chmod +x scripts/fetch_events.sh scripts/update_events.sh
./scripts/update_events.sh
```

This runs all three data collection steps and creates the local `data/` directory and SQLite database if they do not already exist. The generated data is not committed to GitHub, so this step is needed on a fresh clone.

### 5. Start the Flask website

```bash
python3 -m src.app
```

Open http://127.0.0.1:5050/ in your browser. Keep the terminal running while using the website. Press `Ctrl+C` to stop the server. 

## Usage

**Status: MVP Developed**

Students can open the BoilerFree application in their web browser and:

1. View upcoming campus events offering free food or merchandise.
2. Filter events by their preferred perk category.
3. See event dates, times, locations, and available perks.
4. Identify newly discovered events.
5. Open the original BoilerLink listings for additional information.
6. Find nearby events by selecting a campus building.

The application will retrieve updated event information periodically using a scheduled Bash script.


### Example input and output

To retrieve the latest events manually, run this command from a second terminal in the project directory:

```bash
./scripts/update_events.sh
```

Here is an abbreviated example from my successful update on November 28, 2026:

```text
Fetching BoilerLink events...
Page 1: 100 events
...
Page 7: 14 events
Processed 614 raw events
Found 108 matching events
Snapshot events: 108
Currently listed: 108
New events: 0
Unlisted events: 1
[2026-11-28 12:14:09 EST] BoilerFree update completed successfully
```

The number of events will vary depending on the current BoilerLink listings. An update does not have to find new events to be successful.

For example, selecting Both Perks on the website shows only events offering both free food and merchandise. Selecting Find nearby events, choosing WALC and applying a 500-metre radius further limits the results to mapped locations within that distance. The results are sorted from nearest to farthest.


### Nearby Events — Schedule Feature

This feature is optional and turned off by default. Click **Find nearby events**, select your current campus building and a maximum distance, then click **Apply**. The options are 250 metres, 500 metres, 1 kilometre or no distance limit. Choosing no distance limit still limits the results to mapped locations, but sorts them without a maximum radius.

`src/campus_buildings.json` contains 18 West Lafayette campus buildings with their codes, names, coordinates, aliases and source links. `src/nearby_events.py` matches event locations to those buildings and uses the Haversine formula to calculate approximate straight-line distances. This does not require GPS permissions or an external map API at runtime.

These distances are between building reference points, not actual walking routes. Outdoor events referencing a building use that building as an approximation. Unknown or ambiguous locations and events identified as Indianapolis events are excluded from nearby results, but can still appear in the normal list. Campus identification is based on the event's location and organization text.

The perk and location filters work together and are retained when the website automatically refreshes. Click **Turn off nearby events** to return to the chronological view while keeping your selected perk.

### Automatic Updates (Optional)

The application can be updated manually using `./scripts/update_events.sh`. The script also supports scheduling. On macOS or Linux with cron installed and running, generate a recurring cron entry:

```bash
./scripts/update_events.sh --cron-entry
crontab -e
```

Paste the generated line on its own line in the crontab, save and check the installed schedule:

```bash
crontab -l
tail -f data/update.log
```

The default schedule is 8 AM, 12 PM, 4 PM and 8 PM every day, based on the host's local clock. For a different daily time, use `./scripts/update_events.sh --cron-entry 09:30`, for example. Cron jobs are configured locally, so they are not transferred when someone clones the repository.

For a one-time demonstration, choose a time later today in 24-hour format:

```bash
./scripts/update_events.sh --at 15:30
```

Replace `15:30` with a future time. This runs in the foreground and can be cancelled with `Ctrl+C`. Keep the computer awake, connected to the internet, and the Flask server and browser open. On macOS, you can prefix the command with `caffeinate -i` to prevent idle sleep during the demonstration.

The website displays the last database update time and reloads its current URL when `/update-status` reports a new timestamp.

If cron cannot access a cloud-synced folder on macOS, such as OneDrive, clone the project into a regular local directory (for example `~/Projects/BoilerFree`) and regenerate the cron entry there. Check `mail` for cron errors if the log remains empty. Keep the computer awake for scheduled jobs; this project is a local website, not an always-online hosted service.

## Testing

From the project root with the virtual environment activated:

```bash
python3 -m unittest discover -s tests -v
```

The suite contains 77 tests covering event processing, SQLite storage, Flask pages, perk filters, the update pipeline, automatic refresh and nearby-event filtering. The tests use temporary databases and sample responses instead of depending on a live BoilerLink request. Bash and `jq` are required for the pipeline tests.

## Roadmap

### MVP — Do Quadrant

- [x] Set up the repository and Python environment.
- [x] Explore and test the BoilerLink API.
- [x] Retrieve approved upcoming events using Bash, curl and jq.
- [x] Filter and sort events offering free food or merchandise.
- [x] Store event IDs in SQLite to prevent duplicates and identify new events.
- [x] Build a basic Flask web interface to display event information.
- [x] Add event filters for free food, merchandise or both.
- [x] Schedule automatic updates, refresh the webpage and test the pipeline.

The following features are planned for future versions after the MVP is complete:

- [ ] Send automated email or desktop notifications for newly listed events.
- [x] Show nearby events using campus building locations or walking distance
- [ ] Accept student-submitted Instagram event links with verification.
- [ ] Detect changes to event times, locations, or cancellations.
- [ ] Improve the overall UI and simplicity of the website with personalised notifications and other future functionality.

I had initially tried exploring desktop notifications, but switched to nearby-event filtering because notifications heavily depend on operating system support and permissions. The nearby-events feature can be used directly in the website without additional dependencies.


 ## Demo

**Video walkthrough (3 minutes and 58 seconds):** [Watch the BoilerFree Demo](https://drive.google.com/file/d/1nn0Tf6Du3-P8T_j9g1xSOFBQicDviiwM/view?usp=drive_link)

*Note: The video was uploaded in 1080p. If the playback quality appears poor, please check your video quality settings or refresh the page. Alternatively, download the video for the best viewing experience.*

## AI Declaration and Data Sources

Within this project, I used ChatGPT to assist with understanding specific code segments, debugging, and developing edge-case tests. The majority of the code was written independently by me. AI tools and Google searches were primarily used as supplementary learning resources to develop a better understanding of concepts and tools such as `argparse`, `jq`, `Jinja2`, unit testing, mathematical expressions, and regular expressions, particularly to understand their functionality, underlying logic, and appropriate implementation within the project.

The `src/campus_buildings.json` dataset was compiled with AI assistance by identifying campus building locations from the processed BoilerLink event data and finding corresponding geographic coordinates from external sources. The individual source links are included in the JSON file. Most coordinates were sourced from Mapcarta, based on [OpenStreetMap contributors' data](https://www.openstreetmap.org/copyright) (Open Database License), and the Purdue Memorial Union reference was sourced from its Wikipedia article. The dataset is limited to selected buildings and is used for approximate proximity calculations.

BoilerFree is an independent student project. Event information comes from [Purdue BoilerLink](https://boilerlink.purdue.edu/Events), and the listed perks reflect the original event descriptions rather than a guarantee that they will be available.

## Author

**Saket Sachin Raje**

GitHub: https://github.com/saketsraje