# Learning-Resource Booking Prototype

A small Python 3.11+ Streamlit web prototype using SQLite, pandas, matplotlib and pytest.

## Set up (macOS / Linux)

```text
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Set up (Windows, PowerShell)

```text
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Run the app

```text
streamlit run src/booking_app/app.py
```

On first launch the application seeds synthetic departments, courses, resources and users (Student, Staff and Manager accounts). Log in by selecting a seeded user in the sidebar. This is a simulated login, and the seeded data contains no real student or staff identifiers.

## Rules set in config

- Opening hours: 08:00 to 20:00, in 30-minute slots.
- Booking statuses: Booked, Cancelled, Attended, No-show.
- Booked, Attended and No-show are active and block a slot. Cancelled does not.
- Underused threshold: 20% utilisation.

These values are set in `src/booking_app/config.py`.

## Generate synthetic semester data

```text
python -m booking_app.seed --db data/bookings.db --reset
```

The generator uses seed `42` by default; pass `--seed <integer>` to select another repeatable dataset. It creates a fixed 12-week semester (1 September–23 November 2025) with 3,000 bookings and 300 cancellations. Synthetic user labels avoid real personal data, peak bookings are concentrated Tuesday–Thursday from 13:00 to 17:00, and two resources are allocated few active bookings to model underuse. `--reset` replaces the selected database file.

## Export reports (Learning Resources Manager)

CSV exports are produced by `export_csv()` in
`src/booking_app/services/analytics_service.py`:

```python
from datetime import date
from booking_app.services.analytics_service import export_csv

csv_text = export_csv(manager, connection, "booking_summary", date(2025, 10, 1), date(2025, 10, 31))
```

Here `manager` is the logged-in Manager user and `connection` comes from
`get_connection()`. Available exports are `booking_summary` and `course_session_demand`. Only a
Manager account can export. Exports never include names, institutional IDs or
internal keys, and groups with fewer than 5 bookings show “suppressed”. See
[CSV exports](docs/04_ethics_privacy_usability.md#csv-exports-t4-03) for the
full rules.

## Benchmark analytics (NFR-05)

```text
python -m booking_app.benchmark
```

The benchmark seeds exactly 3,000 synthetic bookings into a temporary database
and times two steps separately for every export: **retrieval** (the SQL
queries) and **analysis** (the column allow-list, small-group suppression and
CSV rendering). Pass `--db <path>` to keep the database file.

Measured on a team laptop on 27 November 2026:

| Step | Time |
|---|---|
| Retrieval | 0.023 s |
| Analysis | 0.008 s |
| Total | 0.031 s |

NFR-05 requires under 2 seconds. The automated tests check that the benchmark
uses 3,000 bookings and reports both times, but deliberately set no time limit,
because timings vary between machines. Re-run the benchmark when new analytics
functions are added.

## Run the tests

```text
python -m pytest
```

Tests use an in-memory SQLite database. The application database is `booking.sqlite3` in the project folder, and Git ignores it.