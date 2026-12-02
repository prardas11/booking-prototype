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

From the repository root, with the project environment activated:

```text
PYTHONPATH=src streamlit run src/frontend/app.py
```

On Windows PowerShell, set the source path before starting Streamlit:

```powershell
$env:PYTHONPATH = "src"
streamlit run src/frontend/app.py
```

The app uses a Warwick-inspired purple theme configured in `.streamlit/config.toml`.

On first launch the application seeds synthetic departments, courses, resources and demo users, migrates the database to schema version 6, and loads the Warwick directory. Active Students, Staff and Managers can create accounts only when their seven-digit university ID and `@warwick.ac.uk` email match a directory record. The role is assigned from that trusted record, never selected by the registrant. Users set a new password of at least 12 characters; passwords are stored as salted `hashlib.scrypt` hashes. Five failed sign-ins for an ID trigger a five-minute lockout.

The **Demo accounts** expander keeps the synthetic Student, Staff and Manager accounts available for demonstrations. These are explicitly demo accounts: seeded role-prefixed IDs are not Warwick IDs and do not authenticate with passwords.

The default directory is `data/warwick_people.csv`, generated deterministically with seed 42. It contains 5,000 fabricated records and fake `@warwick.ac.uk` addresses for development only; it is not a Warwick University dataset. The CSV is gitignored, and [data/warwick_people.SYNTHETIC.txt](data/warwick_people.SYNTHETIC.txt) documents its synthetic status. To load an approved directory, set `WARWICK_DATASET_PATH` to a CSV with the required columns:

```text
institutional_id,email,first_name,last_name,role,department_code,course_code,active
```

Roles must be exactly `Student`, `Staff` or `Manager`; `active` must be `true`/`false` (or `1`/`0`). Students must have a mapped course; staff and managers may leave `course_code` blank. The seven-digit ID rule and department/course mappings are centralized in `src/config.py`. The real Warwick directory and approved code mappings still need to be provided before real account verification; do not use the synthetic fixture for that purpose.

After signing in, use the sidebar to open the role-appropriate screens. Booking search, creation and management have separate views; Students see their own bookings, Staff can manage bookings, and Managers have read-only booking details plus Analytics and privacy-safe Reports.

Authentication and booking screens use an MVVM flow: Streamlit pages are Views, the `viewmodels/` package coordinates high-level screen operations, and existing services/auth rules, typed records, and repositories remain the business/domain and data layers. Analytics and report screens retain their existing service integration.

Manage and Find bookings group records into Active, Cancelled, and Past tabs. Active rows open the selected booking; cancellation requires confirmation. Choose a 12-hour or 24-hour time display in the sidebar. Dates display as `DD/MMM/YYYY`, and booking lists can be sorted by the scheduled booking date or the date the booking was created. Streamlit's calendar inputs use its supported numeric `DD/MM/YYYY` format; the selected date is also shown in the abbreviated-month format.

## What the app does

- **Students** create, view, change and cancel their own bookings.
- **Staff** do the same for any booking, can book on behalf of a student, record attendance, and delete Cancelled bookings.
- **Learning Resources Managers** have read-only access to bookings, and are the only role that can open the Analytics and Reports pages and export CSV files. Exports contain no IDs or names, and groups under five bookings show “suppressed”. Analytics also shows the no-show rate of student bookings by resource type, department and course, to show where booked resources go unused without naming anyone, and, for special-access resources, how many students can book each one and how much they use it.
- Some resources have timetabled session slots with a capacity. Slot-backed bookings take one seat each, and course bookings take a whole slot (see `docs/05_business_rules.md`, BR-31 to BR-36).
- **Unavailable resources (T2-05):** Staff use **Resource availability** to close a resource for a day (with a reason) or take it out of service. Anyone with an upcoming booking on it gets a pop-up and a dashboard notice; the booking is greyed out with **Modify** and up to three free suggestions they are allowed to book (same type at the same time, then a similar space, then the same type at the nearest free time; special-access resources only for listed students), and **Switch to …** moves it in one click. For the demo, every app start makes sure two demo students have advance bookings on Study Room 1 for a day about ten days ahead that is closed for maintenance.
- **New booking** offers *Place in a timetabled session*: pick a session, see its places left, and book a seat. The session's resource, date and times are read-only. Every app start adds upcoming weekday sessions for the next four weeks (09:00 and 13:00 with 50 places, and a 16:00 small-group session with 3 places) on each Academic Support Session resource, so there is always something to book; the 2025 semester data is unchanged.

## Rules set in config

- Opening hours: 08:00 to 20:00, in 30-minute slots.
- Booking statuses: Booked, Cancelled, Attended, No-show.
- Booked, Attended and No-show are active and block a slot. Cancelled does not.
- Underused threshold: 20% utilisation.

These values are set in `src/config.py`.

## Generate synthetic semester data

```text
python -m repositories.seeder --db data/bookings.db --reset
```

The generator uses seed `42` by default; pass `--seed <integer>` to select another repeatable dataset. It creates a fixed 12-week semester (1 September–23 November 2025) with 3,000 bookings and 300 cancellations. Synthetic user labels avoid real personal data, peak bookings are concentrated Tuesday–Thursday from 13:00 to 17:00, and two resources are allocated few active bookings to model underuse. `--reset` replaces the selected database file.

## Export reports (Learning Resources Manager)

Log in as the Manager and open **Reports**. Pick a period, then download any
table as CSV, or all nine as one ZIP file. Exports never include names,
institutional IDs or internal keys: each is limited to an explicit column
allow-list (`EXPORT_COLUMNS` in `src/features/analytics/analytics_service.py`),
and department or course groups with fewer than 5 bookings show “suppressed”.
See [CSV exports](docs/04_ethics_privacy_usability.md#csv-exports-t4-03) for
the full rules.

## Benchmark analytics (NFR-05)

```text
python -m features.analytics.benchmark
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