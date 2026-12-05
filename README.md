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

### Database (SQLite through st.connection)

The app opens its SQLite database with `st.connection("app_db", type="sql")`. By default that is `data/bookings.db`; set `[connections.app_db] url` in `.streamlit/secrets.toml` to use another file (template: [.streamlit/secrets.toml.example](.streamlit/secrets.toml.example)). No secrets are needed to run it locally.

- **Start-up:** `init_db` runs once per server process. It creates any missing tables, triggers and lookup rows (`CREATE ... IF NOT EXISTS`), and when the database has no data (new or purged) it seeds the demo semester and the directory.
- **Consistency:** every page run opens its own SQLAlchemy session, writes commit immediately (`session.commit()`), and reads are never cached (`conn.query()` calls use `ttl=0`), so everyone using the same app sees each other's changes on their next interaction.
- **Purge (dev only):** with `ENV = "dev"` in secrets, the sidebar shows **Purge Database**. After you type `PURGE` to confirm, it deletes every row from every app table, clears `st.cache_data`, and re-seeds the demo data. It is not shown, and refuses to run, in any other environment.
- **Streamlit Community Cloud:** deploy from the repo with main file `src/frontend/app.py`. The SQLite file lives on the app's server, so everyone using the hosted app shares it, but Streamlit Cloud's disk is not permanent: the database is reset to fresh demo data whenever the app redeploys (every push), restarts or wakes from sleep. Paste `ENV = "prod"`, the SMTP settings and the `[auth]` sections into the app's **Settings → Secrets**.

Command-line tools (`python -m repositories.seeder`, the retention job) and the test suite take a SQLite file path directly.

The app uses a Warwick-purple design system: theme in `.streamlit/config.toml`, styles and shared components in `src/frontend/ui.py` (`Ui.inject_styles`).

On first launch the application seeds synthetic departments, courses, resources and demo users, migrates the database to schema version 9, and loads the Warwick directory. Active Students, Staff and Managers can create accounts only when their seven-digit university ID and `@warwick.ac.uk` email match a directory record. The role is assigned from that trusted record, never selected by the registrant. Users set a new password of at least 12 characters; passwords are stored as salted `hashlib.scrypt` hashes. Five failed sign-ins for an ID trigger a five-minute lockout. Design and mapping notes: [docs/09_auth_oidc_email_otp_plan.md](docs/09_auth_oidc_email_otp_plan.md).

### Signing in

Every sign-in runs a **mock directory check** against `warwick_people`: the person must be listed, active, and have the same role (Student, Staff or Manager) as their account. A role or active change in the directory takes effect at the next sign-in and ends an open session on its next page load.

1. **Continue with Google or Microsoft** (Streamlit native OIDC). The identity is matched to the directory by email and linked by the provider's subject ID. A directory person with no account gets one with the directory's role. An email the directory has never seen is enrolled with a **mock role**:
   - emails listed in `MOCK_MANAGER_EMAILS` / `MOCK_STAFF_EMAILS` (comma-separated) get that role;
   - otherwise an email name starting `manager`/`mgr` gives Manager, and `staff` gives Staff;
   - everyone else is a Student.

   New IDs come from the role's range (Students 1xxxxxx, Staff 2xxxxxx, Managers 3xxxxxx). Turn enrolment off with `AUTH_AUTO_ENROL=0`.
2. **University ID and password, then an email code (2FA).** After the password and the directory check, a 6-digit code and a one-time link are emailed. Either finishes sign-in. They expire after 10 minutes, allow 5 wrong codes, and can be resent after 60 seconds. Five wrong passwords lock the ID for five minutes.

**Registration adds new people.** Enter a name, an email, a password and a **new** seven-digit ID. The first digit gives the role: `1…` Student, `2…` Staff, `3…` Manager. The person is added to the registry (`warwick_people`) as active, the account is created, and a verification code and link are emailed. An ID already in the registry, or an email used by a registry person or any account, is refused. The password must be at least 12 characters (salted `hashlib.scrypt`). Google/Microsoft sign-in also adds new people (see above).

**Mock login (prototype).** The **Demo accounts** panel is back: pick a seeded Student, Staff or Manager account and sign in without a password. The same panel has **Sign in with a specific ID**: enter any registry ID (for example `3000001` or `2000001`) or a demo ID (`STU000001`). A registry ID is mapped to that person, the account is created on first use, and the active and role checks still apply. Turn both off with `MOCK_LOGIN_ENABLED=0`. To list IDs you can use:

```bash
sqlite3 data/bookings.db "SELECT institutional_id, role, email FROM warwick_people WHERE active=1 AND role IN ('Manager','Staff') LIMIT 5;"
```

**Email delivery.** Settings are environment variables; copy [.env.example](.env.example) to `.env` (gitignored), fill it in, and run `set -a; source .env; set +a` before starting the app. Without `SMTP_HOST`, each email (with its code and link) is printed in the terminal running Streamlit. For real email set `SMTP_HOST`, `SMTP_PORT` (default 587, STARTTLS), `SMTP_USERNAME`, `SMTP_PASSWORD` and `SMTP_FROM`. Set `APP_BASE_URL` for the links and `AUTH_OTP_PEPPER` to a long random secret so pending codes survive restarts.

**Google / Microsoft setup.** Copy [.streamlit/secrets.toml.example](.streamlit/secrets.toml.example) to `.streamlit/secrets.toml` (gitignored), fill in the client IDs and secrets, and register `http://localhost:8501/oauth2callback` as the redirect URI. A provider button only appears when its section exists.

The default directory is `data/warwick_people.csv`, generated deterministically with seed 42. It contains 5,000 fabricated records and fake `@warwick.ac.uk` addresses for development only (directory emails may use any domain); it is not a Warwick University dataset. The CSV is gitignored, and [data/warwick_people.SYNTHETIC.txt](data/warwick_people.SYNTHETIC.txt) documents its synthetic status. To load an approved directory, set `WARWICK_DATASET_PATH` to a CSV with the required columns:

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

## Retention

Bookings older than 12 months are reviewed (BR-40 to BR-44). Run one pass with:

```text
cd src && python -m features.retention.retention_service --db ../data/bookings.db
```

It deletes or masks every notice that has been answered or has gone 30 days without a reply, also deletes audit rows with no booking that are over 12 months old, then notifies anyone newly due. Users answer on the Home page, and the Learning Resources Manager can watch progress (counts only) on the **Data retention** page. It never runs automatically, and on the seeded 2025 data it would eventually delete every booking, so point it at a copy.

## Run the tests

```text
python -m pytest
```

Tests use an in-memory SQLite database. The application database is `data/bookings.db`, and Git ignores it.

## Check line-by-line test coverage

To see which lines in the Streamlit entry point run during tests, generate
terminal, HTML, and LCOV reports:

```text
python -m pytest --cov=frontend.app --cov-report=term-missing --cov-report=html --cov-report=lcov:coverage.lcov
```

Open `htmlcov/index.html` and select `frontend/app.py` for line-by-line
highlights and missed lines. Branch coverage is enabled as well, so the report
also identifies untested conditional paths. The `coverage.lcov` file can be
used by a VS Code coverage gutter extension to show the results beside the
source. Coverage indicates what the tests execute; it does not guarantee that
the behavior is correct.

## Sanity checks before merging

**Functional smoke tests.** `tests/smoke/test_end_to_end.py` seeds a real database exactly as the app does on first start, then runs real journeys through the same `Endpoints` facade the UI uses:
- booking and clash rejection, including two sessions racing for one slot
- staff and manager permissions
- password and email-code sign-in
- privacy of the analytics exports
- the retention command
- the 2-second analytics target (NFR-05)
- the whole Streamlit app booting and signing a demo user in

They take a few seconds:

```text
python -m pytest -m smoke
```

**Before each commit (local).** `.pre-commit-config.yaml` scans staged changes for secrets, lints for real errors, and runs the smoke tests. Set it up once per clone, with the virtual environment active:

```text
python -m pip install pre-commit
pre-commit install
```

**On every pull request (GitHub Actions).** `.github/workflows/ci.yml` runs four checks on every push and pull request:
- the smoke tests
- the full suite on Python 3.11, 3.12 (with coverage) and 3.13
- lint plus `pip-audit`
- a gitleaks secret scan

To block merging until they pass, add a branch rule for `main` (Settings → Branches) that requires those checks.
