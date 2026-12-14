# NetPulse -- Telecom Network Operations Centre (NOC)

**Handover Reference:** `NOC-5149`\
**Project Type:** Network Telemetry Analytics and Incident Investigation
Platform

## Overview

NetPulse is a web-based Telecom Network Operations Centre (NOC)
dashboard designed to monitor network performance, identify service
disruptions, and analyze cell-level network health.

The platform processes a 48-hour, 5-minute network telemetry dataset and
provides a centralized interface for monitoring network traffic,
incidents, cell availability, sleeping-cell suspects, and network
inventory.

NetPulse features a modern telecom-inspired interface with a dark navy
theme, interactive network topology visualization, network status
indicators, alarm monitoring panels, KPI analytics, and detailed
incident investigation capabilities.

The project aims to demonstrate how network operators can monitor
network health, identify abnormal cell behavior, investigate outages,
and analyze network performance through a unified dashboard.

## Key Features

### 1. Network Overview Dashboard

-   Network health and availability summary.
-   Total network traffic analytics.
-   Average PRB utilization.
-   Active incident and sleeping-cell summaries.
-   Vendor footprint visualization.
-   Hourly network traffic charts.

### 2. Network Topology Visualization

-   Interactive schematic network topology.
-   Visual representation of network sites and cells.
-   Connected network nodes and links.
-   Color-coded network status indicators.
-   Filters for All, Faults, Sites, and Cells.
-   Search and selection of network elements.
-   Site and cell information through interactive elements.

*Note: The topology is a logical visualization based on available
project data, not a live geographical representation of physical telecom
infrastructure.*

### 3. Incident Management

-   Automatic network incident detection.
-   Site-level outage identification.
-   Planned and unplanned incident classification.
-   Incident investigation and timeline visualization.
-   Identification of affected cells.

### 4. Alarm and Fault Monitoring

-   Network fault visibility.
-   Incident severity-oriented status indicators.
-   Network status monitoring.
-   Fault filtering and investigation.

### 5. Cell Availability Heatmap

-   Cell-level availability monitoring.
-   Visual representation of network downtime.
-   Identification of missing readings and unavailable intervals.

### 6. Sleeping Cell Detection

-   Detection of suspicious zero-traffic cells.
-   Previous-day traffic comparison.
-   Consecutive interval analysis.
-   Identification of potential sleeping cells for investigation.

### 7. Cell Inventory Management

-   Cell-level inventory information.
-   Vendor-based filtering.
-   Cell ID search.
-   Cell status and traffic information.

### 8. Data Pipeline Monitoring

-   CSV ingestion and processing.
-   Parallel normalization workers.
-   Duplicate reading detection.
-   ETL execution statistics.
-   Late-arriving telemetry processing.
-   SQLite database storage.

## Technology Stack

  Component                 Technology
  ------------------------- -------------------------
  Programming Language      Python
  Backend Framework         Flask
  Data Processing           Pandas
  Database                  SQLite
  Frontend                  HTML5, CSS3, JavaScript
  Data Visualization        Browser Canvas API
  Development Environment   Visual Studio Code
  Browser                   Google Chrome

## Project Structure

``` text
netpulse_noc/
│
├── app.py
├── apply_late.py
├── requirements.txt
├── README.md
├── run_netpulse.bat
├── pipeline_status.json
├── .gitignore
│
├── data/
│   ├── cells.csv
│   ├── maintenance.csv
│   ├── kpi_5min.csv
│   └── kpi_late.csv
│
├── templates/
│   └── index.html
│
└── static/
    ├── app.js
    └── style.css
```

The SQLite database (`netpulse.db`) is generated locally and is not
included in the Git repository.

## Installation and Setup

### Prerequisites

-   Python 3.10 or later
-   pip
-   Git
-   Google Chrome or another modern browser

### Step 1: Clone the Repository

``` bash
git clone https://github.com/Nishigandha-14/DigiPlusIT_Assignment.git
```

Navigate to the project folder:

``` bash
cd DigiPlusIT_Assignment/netpulse_noc
```

If NetPulse is stored directly in the repository root, use the
repository root instead.

### Step 2: Create a Virtual Environment

``` bash
py -m venv .venv
```

Activate it on Windows:

``` powershell
.venv\Scripts\Activate.ps1
```

### Step 3: Install Dependencies

``` bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Step 4: Process Network Telemetry Data

Run the main ETL pipeline:

``` bash
py app.py --process --workers 4
```

This processes the supplied CSV files, normalizes telemetry records,
removes duplicates, calculates traffic metrics, and initializes the
SQLite database.

### Step 5: Apply Late-Arriving Data

After the main ETL execution, run:

``` bash
py apply_late.py
```

This processes late-arriving telemetry records from `data/kpi_late.csv`,
applies the deduplication rules, and recalculates affected cell traffic
and monitoring results.

### Step 6: Start the Flask Application

``` bash
py app.py
```

### Step 7: Open the Dashboard

Open Google Chrome and navigate to:

``` text
http://127.0.0.1:5000
```

The NetPulse dashboard will be accessible locally.

Press `Ctrl + C` in the terminal to stop the Flask server.

## Running with the Batch File

On Windows, the project also provides:

``` text
run_netpulse.bat
```

This can be used as a quick-start option for setting up and running the
application. Follow the manual setup instructions if you need to process
late-arriving records separately.

## Data Processing Rules

The application implements the following processing rules:

-   **R1 -- Duplicate Handling:** Each `(cell_id, ts)` combination is
    unique. A record replaces an existing record only when its
    `ingest_seq` is higher.
-   **R2 -- Late-Arriving Data:** Deduplicated readings are processed
    chronologically before traffic calculations.
-   **R3 -- Traffic Calculation:** The first reading for a cell has zero
    interval traffic. Otherwise, traffic is calculated using the
    difference between consecutive chronological counters. If the
    counter decreases, the current counter is treated as traffic after a
    restart.
-   **R4 -- Network Downtime:** Only `avail_sec == 0` is classified as
    down. Missing readings are not automatically considered downtime.
-   **R5 -- Incident Detection:** A cell outage requires at least three
    consecutive 5-minute down readings. Missing timestamps or available
    readings break the consecutive-down sequence. Overlapping outage
    spans at the same site are merged while retaining affected cell IDs.
-   **R6 -- Maintenance Classification:** Maintenance timestamps are
    interpreted as IST and converted to UTC. An incident is planned only
    when its entire merged time span is contained within one maintenance
    window for that site.
-   **R7 -- PRB Utilization:** `prb_util` is treated as a percentage on
    a 0--100 scale. Null values are excluded from average calculations.

## Sleeping Cell Detection Logic

The sleeping-cell detector examines the latest date available in the
telemetry dataset and compares each interval with the matching UTC
interval from the previous day.

A cell is identified as a potential sleeping-cell suspect when it
satisfies the following conditions:

-   At least 12 consecutive 5-minute intervals.
-   Positive network availability.
-   Zero calculated traffic.
-   At least 10 MB of traffic during the corresponding previous-day
    interval.
-   The cell is not decommissioned.

The detection mechanism is a heuristic intended to identify suspicious
network behavior for further investigation. It does not confirm an
actual network fault.

## API Endpoints

The Flask backend provides the following API endpoints:

  -----------------------------------------------------------------------
  Endpoint                            Description
  ----------------------------------- -----------------------------------
  `GET /api/summary`                  Dashboard KPIs, vendor counts, and
                                      hourly traffic

  `GET /api/incidents`                Retrieves the incident list

  `GET /api/incidents/<id>`           Retrieves incident investigation
                                      details and timeline

  `GET /api/sleeping`                 Retrieves sleeping-cell suspects

  `GET /api/cells?q=&vendor=`         Retrieves cell inventory with
                                      optional filters

  `GET /api/heatmap`                  Retrieves cell availability
                                      information

  `GET /api/pipeline`                 Retrieves ETL and pipeline
                                      execution statistics
  -----------------------------------------------------------------------

All API responses include the handover reference `NOC-5149`.

## Database Management

NetPulse uses SQLite for storing processed network telemetry and
analytical results.

The database is generated locally through the ETL process.

The database file is excluded from GitHub to avoid uploading large
generated files. Users should execute the processing commands to create
their own local database.

**Important:** Running the main ETL command rebuilds the local database.
If late-arriving records need to be incorporated, execute
`py apply_late.py` after the main ETL process.

## Project Scope and Limitations

-   NetPulse is a local network monitoring and analytics prototype, not
    a carrier-grade production NOC platform.
-   The application processes the supplied historical telemetry dataset.
-   The network topology is a schematic representation based on
    available network inventory information.
-   No live telecom network equipment integration is currently
    configured.
-   Real-time monitoring would require integration with external
    telemetry sources such as SNMP, gNMI, or network-element APIs.
-   Authentication, role-based access control, audit logging, and
    production-grade alert delivery are not included.
-   Sleeping-cell detection provides potential suspects for human
    investigation rather than confirmed incidents.

## Future Enhancements

-   Integration with live network telemetry sources.
-   Geographical network topology using actual site coordinates.
-   Real-time alarm notifications.
-   Advanced network fault prediction using machine learning.
-   Role-based authentication and operator management.
-   Historical network performance comparison.
-   Advanced root-cause analysis.
-   Automated incident acknowledgement and resolution workflows.

## Running the Project Locally

``` bash
pip install -r requirements.txt
py app.py --process --workers 4
py apply_late.py
py app.py
```

Open:

``` text
http://127.0.0.1:5000
```

## Author

**Nandini Salunkhe**

GitHub: [Nishigandha-14](https://github.com/Nishigandha-14)

## License

This project is intended for academic and demonstration purposes. A
formal open-source license should be added separately if permissions for
reuse and redistribution are intended to be granted.
