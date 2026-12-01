# Prototype Architecture

The prototype is split into four layers plus a small shared kernel. Imports
point one way and never skip a layer; see [06_refactor_guide.md](06_refactor_guide.md)
for the rules, the class conventions and where each old module went.

```
frontend  ->  endpoints  ->  features  ->  repositories        (models, config: shared)
```

- `repositories/` is the Data layer (section 1): `Database`, `UserRepository`,
  `DepartmentRepository`, `ResourceRepository`, `BookingRepository`,
  `AnalyticsRepository`, `Seeder`.
- `features/` holds the business rules (sections 2 and 3), one folder per
  requirement: `auth`, `bookings`, `suggestions`, `analytics`, `retention`, `setup`.
- `endpoints/endpoints.py` is the single API surface the frontend calls.
- `frontend/` is the Streamlit View and ViewModel code (sections 4 and 5).

Sections 1 to 5 below describe each layer's responsibilities. Where they name old
modules or functions (`repositories.py`, `booking_service.py`, ...), the
equivalent is now a method on the class in the new package.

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
def seed_database(db_path, seed=42, reset=False) -> dict[str, int]: ...  # or: python -m repositories.seeder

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
- Show the no-show rate (no-shows / past student bookings with attendance recorded) by
  resource type, department and course, suppressing groups with fewer than
  five recorded bookings (FR-24, BR-38).
- Show how many students can book each special department's resources, and,
  separately, demand for each special-access resource as active student
  bookings per listed student, for every department with no suppression
  (FR-25, BR-39).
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
# features/analytics/: pure pandas, each takes a frame from BookingFrame.bookings_frame(rows)
BookingFrame.bookings_frame(rows: list[dict]) -> pd.DataFrame
UsageMetrics.summary(frame) -> dict
UsageMetrics.resource_frequency(frame) -> pd.DataFrame
UsageMetrics.busiest_days(frame) -> pd.DataFrame
UsageMetrics.busiest_hours(frame) -> pd.DataFrame
UsageMetrics.cancellation_summary(frame) -> pd.DataFrame
UsageMetrics.booking_trends(frame, frequency: Literal["D", "W"]) -> pd.DataFrame
UtilisationMetrics.resource_utilisation(frame, resources, period, closures, threshold) -> pd.DataFrame
UtilisationMetrics.pressure_weeks(frame, period, multiplier) -> pd.DataFrame
PrivacyFilter.privacy_safe_group_summary(
    frame, group_by: Literal["department", "course"], groups: list[str] | None = None
) -> pd.DataFrame
NoShowMetrics.overall_rate(frame, today: date) -> float                      # FR-24
NoShowMetrics.rates_by_group(frame, group_by, today: date, groups=None) -> pd.DataFrame
SpecialAccessMetrics.students_by_department(eligible: dict[str, int]) -> pd.DataFrame  # FR-25
SpecialAccessMetrics.demand(frame, resources, eligible: dict[str, int]) -> pd.DataFrame

# features/analytics/analytics_service.py: permission-checked entry points
AnalyticsService(connection).build_report(user: User, period: DateRange, *, today=None) -> AnalyticsReport
AnalyticsService.export_tables(report: AnalyticsReport, user: User) -> dict[str, pd.DataFrame]
```

`build_report` and `export_tables` check that the user may view analytics or
export before retrieving or returning data; the metric classes in
`features/analytics/` do no permission checks. The Data layer supplies ID-free booking rows, and
pandas does the tabulation and privacy suppression. The database also defines
masked analytics views (`seminar_analytics_masked`), which are tested in
`test_db.py` but are not used by the app's reports.

## 4. ViewModel layer

**Responsibilities**

- Coordinate high-level account and booking operations used by Views:
  registration/sign-in, role-aware capabilities, search, availability, create,
  update, cancellation, deletion, and attendance recording.
- Combine service and reference-data calls needed to populate screens.
- Return domain records and presentation-facing capability state without
  importing Streamlit.
- Keep orchestration thin; validation, permissions, conflict detection,
  privacy/suppression, and database transactions remain in their current
  business/domain modules.

**Must NOT**

- Import Streamlit or page modules, contain SQL, or bypass a business service.
- Reimplement role permissions, booking rules, or registration checks.

The ViewModels live in `viewmodels/auth_view_model.py` and
`viewmodels/booking_view_model.py`. They depend on `auth.py`, services, models,
and connection setup; Views do not call those business services directly.

## 5. View layer

**Responsibilities**

- Provide Streamlit login, home, bookings (find, create, manage), analytics, and report pages.
- Provide Streamlit login, booking, search, analytics, and report pages.
- Collect form inputs, call ViewModels for account and booking workflows, and
  display their results and validation/permission errors.
- Analytics and report screens continue to call the analytics service until a
  separate MVVM pass includes them.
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

Booking and account pages are Views: they translate interaction into
ViewModel calls and render returned values. Business services and ViewModels
can be tested without starting a browser.

## Component diagram

```mermaid
flowchart TB
    U[Authorised user] --> V[View layer<br/>Streamlit pages]
    V --> VM[ViewModel layer<br/>auth and booking workflows]
    VM --> S[Business model<br/>services, permissions, validation]
    VM --> M[Data models<br/>typed records]
    S --> M
    V --> A[Analytics layer<br/>pandas tables and privacy suppression]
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
├── src/
│   ├── config.py                    # Opening hours and thresholds
│   ├── models/                      # Typed records and shared errors
│   ├── repositories/                # database, schema.sql, migrations/, one class per table group, seeder
│   ├── features/
│   │   ├── auth/                    # AuthService, RegistrationService, PermissionPolicy, PasswordHasher
│   │   ├── bookings/                # BookingService, BookingValidator, SlotCalendar, ReferenceService
│   │   ├── suggestions/             # SuggestionService, AvailabilityFinder
│   │   ├── analytics/               # AnalyticsService, BookingFrame, UsageMetrics, ...
│   │   ├── retention/               # RetentionService (12-month notice, delete or mask)
│   │   └── setup/                   # SetupService (migrate, seed, load directory)
│   ├── endpoints/
│   │   └── endpoints.py             # Endpoints class + AuthAccess / BookingAccess
│   └── frontend/
│       ├── app.py                   # Streamlit entry point (App)
│       ├── ui.py, chart_renderer.py
│       ├── pages/                   # one class per page
│       └── viewmodels/              # AuthViewModel, BookingViewModel
└── tests/                           # mirrors src/
    ├── conftest.py
    ├── test_layer_boundaries.py
    ├── models/, repositories/, features/, endpoints/, frontend/
```

The tree matches the current repository layout. The live demonstration starts with
`PYTHONPATH=src streamlit run src/frontend/app.py`.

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
