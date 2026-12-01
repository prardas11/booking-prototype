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

If `import pandas` fails on Windows with "An Application Control policy has blocked
this file" (Smart App Control), install pandas 2.2, whose files Windows accepts:

```text
python -m pip install "pandas>=2.2,<2.3"
```

## Run the app

```text
streamlit run src/booking_app/app.py
```

On first launch the application seeds synthetic departments, courses, resources and users (Student, Staff and Manager accounts). Log in by selecting a seeded user in the sidebar. This is a simulated login, and the seeded data contains no real student or staff identifiers.

## What the app does

- **Students** create, view, change and cancel their own bookings.
- **Staff** do the same for any booking, can book on behalf of a student, record attendance, and delete Cancelled bookings.
- **Learning Resources Managers** have read-only access to bookings, and are the only role that can open the Analytics and Reports pages and export CSV files. Exports contain no IDs or names, and groups under five bookings show “suppressed”.
- Some resources have timetabled session slots with a capacity. Slot-backed bookings take one seat each, and course bookings take a whole slot (see `docs/05_business_rules.md`, BR-31 to BR-36).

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

Log in as the Manager and open **Reports**. Pick a period, then download any
table as CSV, or all eight as one ZIP file. Exports never include names,
institutional IDs or internal keys: each is limited to an explicit column
allow-list (`EXPORT_COLUMNS` in `src/booking_app/services/analytics_service.py`),
and department or course groups with fewer than 5 bookings show “suppressed”.
See [CSV exports](docs/04_ethics_privacy_usability.md#csv-exports-t4-03) for
the full rules.

## Benchmark analytics (NFR-05)

```text
python -m booking_app.benchmark
```

The benchmark seeds exactly 3,000 synthetic bookings into a temporary database
and times the analytics report in two separate steps: **retrieval** (the SQL
reads) and **analysis** (every pandas table on the analytics page, including
small-group suppression). Pass `--db <path>` to keep the database file.

Measured on a team laptop (Windows) on 27 November 2026:

| Step | Time |
|---|---|
| Retrieval | 0.011 s |
| Analysis | 0.110 s |
| Total | 0.121 s |

NFR-05 requires under 2 seconds. The automated tests check that the benchmark
uses 3,000 bookings and reports both times, but deliberately set no time limit,
because timings vary between machines. Re-run the benchmark when analytics
functions change.

## Run the tests

```text
python -m pytest
```

Tests use an in-memory SQLite database. The application database is `data/bookings.db`, and Git ignores it.