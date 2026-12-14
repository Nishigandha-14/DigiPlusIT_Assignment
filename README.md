# NetPulse — Network Operations Centre

**Handover reference:** `NOC-5149`  
**Project type:** Network telemetry analytics and incident investigation prototype

NetPulse processes a 48-hour, 5-minute network telemetry dataset for the supplied cell inventory. It provides a browser-based NOC dashboard for network traffic, incidents, cell availability, sleeping-cell suspects, cell inventory, and ETL execution details.

## Features

- Chunked CSV ingestion with parallel normalization workers.
- SQLite storage and deduplication by `(cell_id, ts)`; the highest `ingest_seq` is retained.
- Chronological traffic-volume reconstruction, including counter-reset handling.
- Site-level incident detection and maintenance-window classification.
- Explainable sleeping-cell heuristic.
- Dashboard with overview KPIs, traffic chart, vendor footprint, incident log, incident investigation, availability heatmap, sleeping-cell list, cell inventory, and pipeline summary.
- Search and vendor filtering in the cell inventory.
- Responsive layout for desktop and smaller screens.

## Project structure

```text
netpulse_noc/
├── app.py
├── requirements.txt
├── README.md
├── run_netpulse.bat
├── data/
│   ├── cells.csv
│   ├── maintenance.csv
│   └── kpi_5min.csv
├── templates/
│   └── index.html
└── static/
    ├── app.js
    └── style.css
```

## Run on Windows

### Quick start

1. Extract the ZIP.
2. Open the extracted `netpulse_noc` folder.
3. Double-click `run_netpulse.bat`.
4. Wait for the ETL to finish, then open **http://127.0.0.1:5000** in your browser.

The first run creates a virtual environment, installs dependencies, processes the CSV files, and starts the local Flask server. Keep the command window open while using the dashboard.

### Manual setup (PowerShell)

```powershell
cd netpulse_noc
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

# Run ETL once (rebuilds the local SQLite database)
py app.py --process --workers 4

# Start the dashboard
py app.py
```

Open http://127.0.0.1:5000. Stop the server with `Ctrl+C`.

### Reprocess updated CSV files

Replace the files in `data/`, then run:

```powershell
py app.py --process --workers 4
```

**Important:** ETL initializes a fresh database each time. Back up any local database before reprocessing if you need to retain it.

## Processing rules implemented

- **R1 — Duplicates:** `(cell_id, ts)` is unique. A row replaces the stored row only when its `ingest_seq` is higher.
- **R2 — Late rows:** Deduplicated readings are queried chronologically before counter calculations; processing does not rely on arrival order.
- **R3 — Traffic:** The first reading for a cell has zero interval traffic. Otherwise, traffic is the current counter minus the previous chronological counter. If the counter decreases, the current counter is treated as traffic after a restart. GB uses decimal 1,000,000,000 bytes.
- **R4 — Down:** Only `avail_sec == 0` is down. A missing reading is not classified as down.
- **R5 — Incidents:** A cell outage requires at least three consecutive 5-minute down readings. A missing timestamp or available reading breaks the run. Overlapping outage spans at the same site are merged, retaining the affected cell IDs.
- **R6 — Planned:** Maintenance timestamps are interpreted as IST and converted to UTC. An incident is planned only when its entire merged time span is contained in one maintenance window for that site.
- **R7 — PRB:** `prb_util` is treated as a percentage on a 0–100 scale. Null values are excluded from the average.

## Sleeping-cell heuristic

The detector examines the latest date represented in the telemetry and compares each interval with the matching UTC time on the previous day. A suspect must have at least 12 consecutive 5-minute intervals with positive availability, zero calculated traffic, and at least 10 MB of traffic in the matching previous-day interval. Decommissioned cells are excluded.

This is a **heuristic for investigation**, not proof of a fault. The baseline comparison assumes the dataset contains matching 5-minute intervals on the previous day.

## API endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/summary` | Dashboard KPIs, vendor counts, hourly traffic |
| `GET /api/incidents` | Incident list |
| `GET /api/incidents/<id>` | Incident investigation details and timeline |
| `GET /api/sleeping` | Sleeping-cell suspects |
| `GET /api/cells?q=&vendor=` | Cell inventory with optional filters |
| `GET /api/heatmap` | Cell-by-interval availability matrix |
| `GET /api/pipeline` | Pipeline execution statistics |

All API responses include the handover reference `NOC-5149`.

## Data dictionary note

The supplied project data includes the three CSV inputs but no separate data dictionary. Therefore, the implementation follows the explicit R1–R7 rules above rather than guessing at a disputed dictionary entry. In particular, `prb_util` is interpreted according to R7. If an authoritative data dictionary becomes available, verify the disputed field against it.

## Technical stack

- Python, Flask, Pandas
- SQLite
- HTML, CSS, JavaScript
- Browser Canvas API for the traffic chart and heatmap

## Prototype scope and limitations

- This is a local demonstration application, not a carrier-grade production NOC platform.
- The Flask server binds to `127.0.0.1` and is not configured for public deployment.
- Authentication, role-based access, audit logging, alert delivery, and production database operations are not included.
- The supplied telemetry is treated as the source of truth; no external network device integration is configured.
- Sleeping-cell flags are candidates for human review and should not be treated as confirmed incidents.
- The first interval per cell has zero derived traffic because no prior counter is available.

## Submission checklist

- [ ] Extract the ZIP into a writable folder.
- [ ] Run `run_netpulse.bat` or follow the manual setup.
- [ ] Confirm the dashboard opens at `http://127.0.0.1:5000`.
- [ ] Review Overview, Incident log, Cell heatmap, Sleeping cells, Cell inventory, and Data pipeline.
- [ ] Keep the source CSV files with the project when submitting.

## Late rows
After the main ETL, run `py apply_late.py` (reads `data/kpi_late.csv`). It upserts by R1 and recalculates traffic only for affected cells.
A fresh `--process` rebuild drops late rows, so run `apply_late.py` again afterwards.
