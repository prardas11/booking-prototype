# Prototype Architecture

The prototype uses four layers with one-way dependencies: Presentation calls
Service and Analytics; Service and Analytics use Data access; Data does not
depend on the other layers. Each layer has a small interface so its behavior
can be tested without running the full Streamlit app.

## 1. Data layer

**Responsibilities**

- Own SQLite connections, schema creation/migrations, synthetic seed data, and
  transaction/savepoint control for writes.
- Store bookings and seeded users, resources, departments, and courses.
- Expose repository functions for parameterised SQL reads and writes, including
  aggregate queries used by analytics.

**Must NOT**

- Enforce role permissions or decide whether a booking is valid; those are
  service rules.
- Contain Streamlit code, pandas presentation logic, or interpolate user input
  into SQL. All SQL values use `?` placeholders.

Only `db.py`, `repositories.py`, and `seed.py` import `sqlite3`. Other layers
use repository functions and do not depend on the database driver.

**Main signatures** (`repositories.py`, `db.py`, `seed.py`)

```python
def get_connection(db_path: Path) -> sqlite3.Connection: ...
def initialize_database(connection: sqlite3.Connection) -> None: ...
def seed_database(db_path, seed=42, reset=False) -> dict[str, int]: ...  # or: python -m booking_app.seed

def fetch_booking(connection, booking_id: int) -> Booking | None: ...
def fetch_bookings(
    connection, filters: BookingFilters, *, owner_id: int | None = None
) -> list[Booking]: ...
def find_conflicts(connection, resource_id, booking_date, start_time, end_time, ...) -> list[Booking]: ...
def insert_booking(connection, *, user_id, resource_id, booking_date, ...) -> int: ...
def update_booking_fields(connection, booking_id: int, **fields) -> None: ...
def apply_booking_schedule(connection, booking_id: int, ...) -> None: ...
def delete_booking(connection, booking_id: int) -> None: ...
def insert_audit(connection, actor_user_id, action, booking_id, summary) -> None: ...
def fetch_analytics_rows(connection, period: DateRange) -> list[dict]: ...
```

The repository owns SQL. Writes go through `write_transaction`, and database
triggers in `schema.sql` back up the service checks for overlaps, closed
resources, status transitions, session capacity and deletion rules. Analytics
receives one ID-free row per booking in the period and does the grouping in
pandas.

## 2. Service layer

**Responsibilities**

- Apply the agreed booking rules: resource types, statuses, configurable
  08:00–20:00 opening hours, 30-minute slots, and same-resource/date conflict
  checks. A conflict is `new_start < existing_end AND new_end > existing_start`;
  Cancelled bookings do not conflict, and adjacent slots are allowed.
- Accept only these resource types: Study Room, Computer Lab, Specialist
  Equipment, Academic Support Session, Group-work Space. Accept only these
  booking statuses: Booked, Cancelled, Attended, No-show.
- Validate booking inputs and coordinate repository reads/writes.
- Delegate transaction and savepoint handling to the repository layer.
- Enforce the agreed roles on every operation: Student creates, reads, updates,
  and cancels only their own bookings; Staff creates, reads, updates, cancels,
  and deletes Cancelled bookings only; Learning Resources Manager has read-only access to
  bookings, analytics, and reports.
- Provide simulated login against seeded users; do not authenticate real
  accounts.

**Must NOT**

- Run SQL directly, import Streamlit, or format charts/reports.
- Trust the UI to enforce permissions or validation; all checks happen before
  repository mutations.

**Main signatures** (`auth.py`, `services/`, `validation.py`)

```python
def authenticate(connection, account_code: str) -> User | None: ...
def require(allowed: bool, message: str) -> None: ...  # raises PermissionDenied

def create_booking(connection, user: User, data: BookingInput, *, today=None, now=None) -> Booking: ...
def update_booking(connection, user: User, booking_id: int, changes: BookingUpdate, ...) -> Booking: ...
def cancel_booking(connection, user: User, booking_id: int) -> Booking: ...
def delete_booking(connection, user: User, booking_id: int) -> None: ...
def busy_intervals(connection, resource_id: int, booking_date: date, ...) -> list[tuple[str, str]]: ...

def search_bookings(connection, user: User, filters: BookingFilters | None = None) -> list[Booking]: ...
def get_booking(connection, user: User, booking_id: int) -> Booking | None: ...
```

Validation helpers in `validation.py` (`date_errors`, `time_errors`,
`reason_errors`, ...) return lists of plain-language messages; the service
raises `ValidationError` for those, `BookingError` for conflicts and other
business-rule failures, and `PermissionDenied` for role failures.

Beyond the five agreed resource types, the service also handles timetabled
session slots (BR-31 to BR-36): slot capacity, slot-backed bookings,
course bookings and Staff booking on behalf of a student.

The service retrieves the existing booking and checks ownership/role before
update, cancellation, or deletion. It checks conflicts again for changes to an
active booking, excluding the booking being updated.

## 3. Analytics layer

**Responsibilities**

- Request date-bounded SQL aggregates/rows through the data repository and use
  pandas to produce tables for resource frequency, busiest days and times,
  cancellation counts and rate, utilisation and underused resources, and
  booking trends.
- Use Active booking = Booked, Attended or No-show when calculating conflicts
  and utilisation. Utilisation is active booked minutes divided by available
  opening minutes in the period; underused means below the configurable 20%
  threshold. Cancellation rate is cancelled bookings divided by all bookings.
- Apply privacy rules to every report/export table: never include individual
  student or staff IDs, and show department or course groups with fewer than
  five bookings as `"suppressed"`, never as `0`.
- Return pandas tables and chart-ready summaries, not UI elements.

**Must NOT**

- Implement CRUD, bypass service-level permission checks, or send SQL through
  user-provided strings.
- Include identifying IDs in returned tables or export data.

**Main signatures**

```python
# analytics.py: pure pandas, takes a frame from bookings_frame(rows)
def bookings_frame(rows: list[dict]) -> pd.DataFrame: ...
def summary(frame) -> dict: ...
def resource_frequency(frame) -> pd.DataFrame: ...
def busiest_days(frame) -> pd.DataFrame: ...
def busiest_hours(frame) -> pd.DataFrame: ...
def cancellation_summary(frame) -> pd.DataFrame: ...
def resource_utilisation(frame, resources, period, closures, threshold) -> pd.DataFrame: ...
def booking_trends(frame, frequency: Literal["D", "W"]) -> pd.DataFrame: ...
def pressure_weeks(frame, period, multiplier) -> pd.DataFrame: ...
def privacy_safe_group_summary(
    frame, group_by: Literal["department", "course"], groups: list[str] | None = None
) -> pd.DataFrame: ...

# services/analytics_service.py: permission-checked entry points
def build_report(connection, user: User, period: DateRange) -> AnalyticsReport: ...
def export_tables(report: AnalyticsReport, user: User) -> dict[str, pd.DataFrame]: ...
```

`build_report` and `export_tables` check that the user may view analytics or
export before retrieving or returning data; the functions in `analytics.py`
do no permission checks. The Data layer supplies ID-free booking rows, and
pandas does the tabulation and privacy suppression. The database also defines
masked analytics views (`seminar_analytics_masked`), which are tested in
`test_db.py` but are not used by the app's reports.

## 4. Presentation layer

**Responsibilities**

- Provide Streamlit login, home, bookings (find, create, manage), analytics, and report pages.
- Collect form inputs, call Service or Analytics functions, and display their
  results and validation/permission errors.
- Keep Streamlit session state for the selected seeded user and page state.

**Must NOT**

- Run SQL, calculate business rules, decide permissions, or independently
  suppress report groups.
- Make a database write without going through the Service layer.

**Main signatures**

```python
def run_app() -> None: ...                                    # app.py
def render_login_page(connection) -> None: ...                # app.py
def render_bookings_page(connection, user: User) -> None: ...   # pages/bookings.py
def render_analytics_page(connection, user: User) -> None: ... # pages/analytics.py
def render_reports_page(connection, user: User) -> None: ...   # pages/reports.py
```

`ui.py` holds shared Streamlit helpers (flash messages, error display, the
period picker) and `visualization.py` builds the matplotlib figures.

The pages are deliberately thin: they translate user actions to function calls
and render returned values. This makes the same services testable without
starting a browser.

## Component diagram

```mermaid
flowchart TB
    U[Authorised user] --> P[Presentation layer<br/>Streamlit pages]
    P --> S[Service layer<br/>auth, validation, booking rules]
    P --> A[Analytics layer<br/>pandas tables and privacy suppression]
    S --> D[Data layer<br/>repositories and parameterised SQL]
    A --> D
    D --> DB[(SQLite database)]
    D --> Seed[Synthetic seed data]
```

## Project folder tree

```text
.
├── README.md
├── pyproject.toml
├── docs/
│   ├── 01_requirements.md
│   └── 02_architecture.md
├── src/
│   └── booking_app/
│       ├── __init__.py
│       ├── app.py                  # Streamlit entry point
│       ├── pages/
│       │   ├── bookings.py
│       │   ├── analytics.py
│       │   └── reports.py
│       ├── db.py                   # SQLite connection, schema and migration
│       ├── schema.sql, migrations/ # Schema, triggers, views; v1 to v3 migration
│       ├── models.py               # Typed data records
│       ├── repositories.py         # CRUD and analytics SQL
│       ├── seed.py                 # Synthetic reference data and 3,000 bookings
│       ├── config.py               # Opening hours and thresholds
│       ├── auth.py                 # Simulated login and role checks
│       ├── validation.py
│       ├── ui.py                   # Shared Streamlit helpers
│       ├── services/
│       │   ├── booking_service.py
│       │   ├── reference_service.py
│       │   ├── search_service.py
│       │   └── analytics_service.py
│       ├── analytics.py            # pandas tables and privacy suppression
│       └── visualization.py        # matplotlib figures
└── tests/
    ├── conftest.py
    ├── test_auth.py
    ├── test_booking_service.py
    ├── test_services.py
    ├── test_conflicts.py
    ├── test_db.py
    ├── test_seed.py
    ├── test_layer_boundaries.py
    ├── test_analytics.py
    └── test_visualization.py
```

The tree matches the current repository layout. The live demonstration starts with
`streamlit run src/booking_app/app.py`.

## TDD and testability

Tests can be written first against the service signatures to specify booking
validation, role permissions, conflict boundaries, and privacy behavior before
implementation. Service tests can use an in-memory SQLite connection and
synthetic fixtures, while analytics tests can assert exact pandas table values
without rendering charts. Presentation functions then need only a small number
of integration checks because the business rules are already exercised below
the UI. This separation also makes failures easier to localise: a failed rule,
query, transformation, or rendering test points to one layer.

## Streamlit for the live demo

Streamlit is a better fit than a command-line interface for this live demo
because it presents booking forms, filters, charts, and summaries together in
a browser, making the prototype's intended workflows and analytics visible to
students and staff without terminal knowledge. It also integrates directly
with pandas and matplotlib, avoiding a separate front-end stack. The team must
accept that Streamlit's rerun-based interaction and session-state model is less
flexible than a custom web front end, so the prototype should keep UI state
simple and place durable rules in the Service and Analytics layers.

## Assumptions

- Analytics and report access is checked centrally against the agreed role
  policy; the Learning Resources Manager has read-only access to both.
- `User`, `Booking`, `BookingInput`, `BookingUpdate`, `BookingFilters`, and
  `DateRange` are defined in `models.py`; opening hours and thresholds are
  module constants in `config.py` rather than a `BookingConfig` object.
- The signatures above are abbreviated from the source; the source is
  authoritative.
- Seed data is synthetic, and no real student or staff IDs are used.
