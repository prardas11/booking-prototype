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

**Main signatures**

```python
def get_connection(db_path: Path) -> sqlite3.Connection: ...
def initialize_database(connection: sqlite3.Connection) -> None: ...
def seed_database(connection: sqlite3.Connection) -> None: ...

def insert_booking(connection: sqlite3.Connection, booking: BookingInput) -> Booking: ...
def fetch_booking(connection: sqlite3.Connection, booking_id: int) -> Booking | None: ...
def fetch_bookings(
    connection: sqlite3.Connection,
    filters: BookingFilters,
    *,
    owner_id: str | None = None,
) -> list[Booking]: ...
def update_booking(
    connection: sqlite3.Connection, booking_id: int, changes: BookingUpdate
) -> Booking: ...
def delete_booking(connection: sqlite3.Connection, booking_id: int) -> None: ...
def fetch_analytics_rows(
    connection: sqlite3.Connection, period: DateRange
) -> AnalyticsRows: ...
```

The repository owns SQL, including grouped SQL aggregation; analytics receives
only the aggregate or booking rows it needs. This keeps database details out
of callers while allowing SQLite to do efficient grouping.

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

**Main signatures**

```python
def authenticate(account_code: str) -> User | None: ...
def validate_booking(data: BookingInput, config: BookingConfig) -> None: ...
def create_booking(user: User, data: BookingInput) -> Booking: ...
def list_bookings(
    user: User, filters: BookingFilters | None = None
) -> list[Booking]: ...
def update_booking(
    user: User, booking_id: int, changes: BookingUpdate
) -> Booking: ...
def cancel_booking(user: User, booking_id: int) -> Booking: ...
def delete_booking(user: User, booking_id: int) -> None: ...
```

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
def resource_frequency(user: User, period: DateRange) -> pd.DataFrame: ...
def busiest_days_and_times(user: User, period: DateRange) -> pd.DataFrame: ...
def cancellation_summary(user: User, period: DateRange) -> pd.DataFrame: ...
def resource_utilisation(
    user: User, period: DateRange, config: BookingConfig
) -> pd.DataFrame: ...
def booking_trends(user: User, period: DateRange, frequency: str) -> pd.DataFrame: ...
def privacy_safe_group_summary(
    user: User, period: DateRange, group_by: Literal["department", "course"]
) -> pd.DataFrame: ...
```

Each public analytics function checks that the user is permitted to view
analytics/reports before retrieving data. SQL aggregation is implemented in
the Data layer's analytics repository; pandas performs the final tabulation
and privacy suppression here.

## 4. Presentation layer

**Responsibilities**

- Provide Streamlit login, booking, search, analytics, and report pages.
- Collect form inputs, call Service or Analytics functions, and display their
  results and validation/permission errors.
- Keep Streamlit session state for the selected seeded user and page state.

**Must NOT**

- Run SQL, calculate business rules, decide permissions, or independently
  suppress report groups.
- Make a database write without going through the Service layer.

**Main signatures**

```python
def run_app() -> None: ...
def render_login_page() -> User | None: ...
def render_bookings_page(user: User) -> None: ...
def render_analytics_page(user: User) -> None: ...
def render_reports_page(user: User) -> None: ...
```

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
│       ├── db.py                   # SQLite connection and schema
│       ├── models.py               # Typed data records
│       ├── repositories.py         # CRUD and analytics SQL
│       ├── seed.py                 # Synthetic users and reference data
│       ├── config.py               # Opening hours and thresholds
│       ├── auth.py                 # Simulated login and role checks
│       ├── validation.py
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
    ├── test_analytics.py
    └── test_visualization.py
```

The tree keeps the existing `booking_app` modules and tests, adding a dedicated
Streamlit entry point and page modules. `cli.py` may remain as a developer
utility, but the live demonstration starts with `streamlit run
src/booking_app/app.py`.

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

- The folder tree is the proposed target structure: it retains the existing
  modules and adds Streamlit entry/page modules rather than requiring an
  immediate package-wide reorganisation.
- Analytics and report access is checked centrally against the agreed role
  policy; the Learning Resources Manager has read-only access to both.
- `User`, `Booking`, `BookingInput`, `BookingUpdate`, `BookingFilters`,
  `DateRange`, `BookingConfig`, and `AnalyticsRows` are illustrative typed
  records to define or adapt in `models.py`; the signatures describe layer
  contracts, not existing implementations.
- Seed data is synthetic, and no real student or staff IDs are used.
