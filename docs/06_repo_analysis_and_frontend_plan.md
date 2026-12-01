# Repository Analysis and Frontend Migration Plan

Snapshot: `main` @ `c359b44` (after PR #4, T4 analytics/privacy). 200 tests pass in about 3 s.

---

## Part 1: What the application is

A learning-resource booking prototype for a university. Students and Staff book study rooms, computer
labs, specialist equipment, academic support sessions and group-work spaces. A Learning Resources
Manager sees analytics and exports privacy-safe reports.

| Concern | Choice |
|---|---|
| Language | Python 3.11+ |
| UI | Streamlit (multi-page via `st.navigation`) |
| Database | SQLite through the standard `sqlite3` module (no ORM, by requirement NFR-04) |
| Analytics | pandas |
| Charts | matplotlib (rendered as static images through `st.pyplot`) |
| Tests | pytest, in-memory SQLite |
| Packaging | `pyproject.toml`, setuptools, `src/` layout |

### Code size (approximate lines)

| Area | Files | Lines |
|---|---|---|
| Schema + migration SQL | `schema.sql`, `migrations/v1_to_v3.sql` | 1,030 + 1,210 |
| Data access | `db.py`, `repositories.py`, `seed.py` | 100 + 520 + 730 |
| Services / domain | `services/*`, `auth.py`, `validation.py`, `models.py`, `analytics.py` | ~1,100 |
| Presentation | `app.py`, `ui.py`, `pages/*`, `visualization.py` | ~950 |
| Tests | 13 files | ~3,200 |

---

## Part 2: Architecture and services

### Layering

```
Presentation  (app.py, ui.py, pages/*.py, visualization.py)   ← Streamlit + matplotlib only
     │
Service       (services/booking_service, search_service,
               reference_service, analytics_service)           ← rules, permissions, audit
     │       + auth.py (permission matrix), validation.py,
     │         analytics.py (pure pandas)
     │
Data          (repositories.py, db.py, seed.py)                ← all SQL, transactions
     │
SQLite        (schema.sql: tables, 36 triggers, 6 views)        ← last line of defence
```

The dependency direction is one-way. `tests/test_layer_boundaries.py` enforces part of it: only `db.py`,
`repositories.py` and `seed.py` may import `sqlite3`.

**Why this matters for the migration:** the service layer has no Streamlit imports. Every service takes
a `connection` and a `User` and returns frozen dataclasses or DataFrames. You can wrap it in an HTTP
API without rewriting any business logic.

### Service-by-service

#### `auth.py`: simulated login and permission matrix (BR-01…BR-07)
- `authenticate(conn, institutional_id)` looks up a user by ID. **There is no password.** Anyone who
  types `MGR000001` becomes the Manager.
- Pure predicate functions: `can_create`, `can_book_for_others`, `can_read`, `can_read_all`,
  `can_update`, `can_cancel`, `can_record_attendance`, `can_delete`, `can_view_analytics`, `can_export`.
- `require(allowed, message)` raises `PermissionDenied`.

| Action | Student | Staff | Manager |
|---|---|---|---|
| Create | own only | self or on behalf of a student | ✗ |
| Read | own only | all | all (read-only) |
| Update / Cancel | own only | any | ✗ |
| Record attendance | ✗ | ✓ (on or after the booking date) | ✗ |
| Delete | ✗ | Cancelled bookings only | ✗ |
| Analytics / Export | ✗ | ✗ | ✓ |

#### `services/booking_service.py`: the write path
- `create_booking`: permission check → validation (date window, 30-min grid, 08:00–20:00,
  30 min–4 h, not in the past, reason 1–200 chars, resource active and open that day) → pre-check
  conflicts → `BEGIN IMMEDIATE` transaction → insert booking + `booking_resource` row + `audit_log` row.
- `update_booking`: computes a diff (date / time / resource / status / reason). It enforces:
  only `Booked` can be rescheduled, session seats cannot be moved, status may only go
  `Booked → Attended/No-show` (Staff, on or after the date), and cancel goes through its own endpoint.
  Resource moves use a **savepoint** that tries "resource first" then "fields first" so the overlap
  trigger does not fire falsely mid-move.
- `cancel_booking`, `delete_booking`: delete writes the audit row *before* deleting, because the
  audit FK becomes NULL afterwards.
- `busy_intervals`: merged busy ranges for a resource on a day (no personal data). The UI uses this
  to offer only free start/end times.
- DB trigger codes (`booking_conflict`, `resource_closed`, `slot_full`, …) are mapped to plain-English
  messages in `_TRIGGER_MESSAGES`.

#### `services/search_service.py`: role-scoped reads
- `search_bookings(conn, user, filters)` forces `owner_id = user.user_id` for Students.
- `get_booking` returns `None` (not 403) for bookings the user cannot see, so their existence does not leak.

#### `services/reference_service.py`
Lists resources, departments, courses, login users and students, plus booking date bounds.

#### `services/analytics_service.py` + `analytics.py`
- `build_report(conn, user, period)` (Manager only) produces an `AnalyticsReport` with: summary KPIs,
  resource frequency, busiest weekdays, busiest start hours, a weekday×hour heatmap matrix,
  cancellations by type, utilisation (booked minutes ÷ open minutes, with closures removed and
  overlapping session places counted once), weekly trends, pressure weeks (> 1.5 × the median), and
  department and course demand with **small-group suppression (< 5 → "suppressed")**.
- `export_tables(report, user)` cuts each of the eight tables to an explicit column **allow-list**
  (`EXPORT_COLUMNS`), so no IDs, names or emails reach a CSV.

#### `validation.py`
Pure functions with user-facing messages that say what to fix. It also produces slot lists
(`slot_times`, `free_start_times`, `free_end_times`). The frontend needs the same rules for its forms.

#### `benchmark.py`
Times retrieval and analysis on 3,000 bookings: 0.121 s against the NFR-05 target of 2 s.

---

## Part 3: The data in the database

### Tables (schema `user_version = 4`)

| Table | Purpose | Key columns / constraints |
|---|---|---|
| `department` | Lookup | `department_name` UNIQUE |
| `course` | Lookup | FK → department (RESTRICT) |
| `users` | Accounts | `user_institutional_id` UNIQUE, CHECK pattern `STU/STF/MGR` + 6 digits matched to `user_type`; `user_display_name`; `user_email` UNIQUE NOCASE; `user_phone` (nullable, **unused**); `user_type ∈ {Student, Staff, Manager}`; `course_id` nullable |
| `locations` | Physical place | `floor`, `room_num`, `step_free_access` (0/1) |
| `resource_type` | 5 fixed types | CHECK on the name; `resource_max_capacity` |
| `resources` | Bookable things | FK location/type/department; `is_active`; `capacity ≤ type max` (trigger); `weekday_open`, `weekend_open`; `open_time < close_time` (HH:MM text) |
| `session_slot` | Timetabled group sessions | (resource, date, start, end) UNIQUE; `max_attendees` |
| `resource_closure` | Closed days | `resource_id` NULL means **all resources**; partial unique index |
| `booking_statuses` | Lookup | Booked / Cancelled / Attended / No-show |
| `bookings` | Core record | `user_id` (booker), `booked_for_user_id` (attendee, proxy booking), date + start/end (TEXT, CHECKed formats), status FK, `booking_reason`, `created_at`/`updated_at`/`cancelled_at`, `approved_by` (**unused**), `course_id` (course booking), `slot_id` (session seat) |
| `booking_resource` | M:N booking↔resource | PK (booking, resource), `quantity ≤ capacity` |
| `audit_log` | Who did what | `actor_user_id`, `action ∈ {CREATE, UPDATE, CANCEL, DELETE, APPROVE}`, `booking_id` (SET NULL on delete), `change_summary`, `changed_at` |

### Business rules enforced in the database (36 triggers)

- **No overlapping active bookings** on the same resource (insert, update, and resource moves).
  Cancelled bookings do not block; adjacent bookings are allowed; seats in the same session slot do not conflict.
- **Opening rules**: inactive resource, closure day, outside open/close time, or weekday/weekend closed → `resource_closed`.
- **Status machine**: Cancelled, Attended and No-show are final. Attended or No-show cannot be set for a future date.
- **Delete only Cancelled** bookings. A booking must keep at least one resource.
- **Session slots**: the booking must match the slot's date and time and the slot's resource; capacity
  is enforced; one place per attendee; a course booking takes the whole slot exclusively; changing a
  slot's time reschedules its attendees; a slot's capacity cannot drop below its attendees.
- **Proxy and course bookings are Staff-only.** A user cannot be demoted while they own such bookings.
- **Capacity**: resource ≤ type maximum; booking quantity ≤ resource capacity.
- **Timestamps**: `cancelled_at` is auto-set and must agree with the status; `updated_at` is touched on change.

### Views
`booking_report`, `seminar_analytics_report`, `seminar_analytics_masked` (suppression in SQL),
`booking_export`, `bookings_needing_attention` (future bookings on inactive or closed resources),
`bookings_without_resource` (integrity check).

### Seeded data (`seed.py`, deterministic seed 42)
- 6 departments, 8 courses, 5 resource types, 12 resources, locations, and 2 daily session slots (09:00, 13:00, 50 places each).
- **200 users**: 190 students (`STU000001…`), 9 staff, 1 manager (`MGR000001`). Names are
  "Synthetic Student 001". Emails are `stu000001@example.invalid`. No phone numbers.
- **3,000 bookings + 300 cancellations** over 12 weeks (1 Sep – 23 Nov 2025). Peaks are Tue–Thu
  13:00–17:00, and two resources are deliberately under-used.

### Personal data actually held

| Field | Sensitivity | Where it surfaces |
|---|---|---|
| Institutional ID | Identifier | Login, booking tables ("For"), staff booking-for picker |
| Display name | Identifier | Booking tables, sidebar |
| Email | Contact | Stored only; never selected by the app |
| Phone | Contact | Column exists; never populated |
| Booking reason (free text) | Possibly sensitive | Booking details / table |
| Audit trail | Behavioural | Stored; no UI |

---

## Part 4: Practices in use

### Strong points
1. **Defence in depth.** Each rule is checked in Python first, which gives friendly messages, and again in
   SQL triggers, which hold under concurrency or if a different client writes. Trigger codes map back to user text.
2. **Concurrency.** `BEGIN IMMEDIATE` serialises writers. The pre-check conflict query is only for UX; the
   trigger is the real guard. Savepoints handle the two-step resource move.
3. **Parameterised SQL everywhere.** The only f-strings build column lists from fixed internal names, never from user input.
4. **Immutable typed models.** `@dataclass(frozen=True)` for User, Resource, Booking and the inputs.
5. **Layer boundary test.** An AST check stops `sqlite3` from leaking into upper layers.
6. **Privacy by design.** Synthetic data, `.invalid` emails, an analytics query that selects no
   identifiers, export allow-lists, small-group suppression with "suppressed" rather than 0, and existence
   of other users' bookings hidden (`None`, not 403).
7. **Audit log** on every create, update, cancel and delete.
8. **TDD workflow** visible in history ("test … (failing)" → "feat" → "docs"). Commits reference requirement IDs (FR, NFR, BR).
9. **Accessible charts.** Values are written as text, there is a colour-blind-safe palette, and every chart has a paired table.
10. **Documentation.** Requirements, architecture, DB design, ethics, business rules and an ER gap report.

### Gaps and risks (most important first)

| # | Issue | Impact | Where |
|---|---|---|---|
| 1 | **No real authentication.** The ID alone logs you in, and the session holds only the ID in `st.session_state`. | Anyone can impersonate the Manager. **Blocker** for any web frontend exposed beyond a laptop. | `auth.authenticate`, `app.py` |
| 2 | **Local-time text timestamps** (`datetime('now','localtime')`) with no timezone. Server "today" drives the status trigger. | Wrong results once the API server and browser are in different time zones. | `schema.sql` defaults and triggers |
| 3 | **Booking is modelled as 1 resource**, but the schema is M:N with `quantity`. `_BOOKING_SELECT` JOINs `booking_resource` and returns duplicate rows if a booking ever had 2 resources. `update_booking_resource` rewrites all rows. | Latent bug; the API contract should decide which model is real. | `repositories.py` |
| 4 | **Schema features with no UI or service**: `session_slot` management, `resource_closure` management, `locations` / step-free access, `approved_by` / `APPROVE`, audit log viewer, `bookings_needing_attention`. | Opportunity for the new UI, or dead weight to drop. | |
| 5 | **Two schema copies**: `docs/sql/initial_schema.sql` differs from `src/booking_app/schema.sql` (for example, the CHECK on institutional ID). The migration is named `v1_to_v3`, but `user_version = 4`, and detection is by table set, not version. | Schema drift; no forward migration path. | `db.py`, `docs/sql` |
| 6 | **No retention or anonymisation job.** The 12-month rule is documented only. Free-text reason. | GDPR exposure with real data. | `docs/04` |
| 7 | **No complementary suppression.** Totals can reveal a suppressed group. | Documented known limitation. | `analytics.py` |
| 8 | Minor: `delete_booking` uses an inline role check instead of `auth.can_delete`; `_resource_errors` loads every resource to find one; a new SQLite connection on each Streamlit rerun. | Small cleanups. | |
| 9 | Commit `25099cf` "add missing analytics_repository.py" did not survive the merge into `main`. Nothing imports it, so it is harmless, but check that nothing was intended. | | git history |
| 10 | **SQLite single-writer.** Fine for a prototype, but a multi-user web deployment wants Postgres. There, overlap becomes an `EXCLUDE USING gist (resource_id WITH =, tsrange WITH &&)` constraint instead of triggers. | Future scaling. | |

---

## Part 5: Plan to replace Streamlit with Next.js / React

### Guiding principle
**Keep Python as the backend and put an HTTP API in front of the existing service layer.** The services
are already framework-free, permission-checked and tested (200 tests). Rewriting them in TypeScript
would throw that away. The new frontend is a pure client of the API.

```
Next.js (App Router, TS)  ──HTTPS/JSON──▶  FastAPI  ──▶  existing services/  ──▶  repositories  ──▶  SQLite → Postgres
   UI, forms, charts                        auth, DTOs     (unchanged)
```

### Recommended stack

| Concern | Choice | Why |
|---|---|---|
| API | **FastAPI** + Pydantic v2 | Python, so it reuses the services. Generates OpenAPI automatically. |
| Auth | Session cookie (httpOnly, SameSite=Lax) or JWT. Real password/SSO later; for the prototype, a **dev-only "demo login"** behind a feature flag. | Fixes gap #1. |
| Frontend | **Next.js 15 (App Router) + TypeScript** | Routing, layouts per role, middleware for auth redirects. |
| Styling / components | Tailwind CSS + **shadcn/ui** (Radix primitives) | Accessible by default (keyboard, focus, ARIA), which meets NFR-06. |
| Server state | **TanStack Query** | Caching, invalidation after mutations, optimistic cancel. |
| Forms | react-hook-form + **zod** | Client-side mirror of `validation.py` rules; the server stays authoritative. |
| API types | `openapi-typescript` + `openapi-fetch` (or Orval) | Types generated from FastAPI, so there is no drift. |
| Tables | TanStack Table (server-side pagination and filters) | Replaces `st.dataframe` with its 500-row cap. |
| Charts | Recharts or Apache ECharts | Interactive, themeable, with text labels kept for accessibility. |
| Dates | date-fns + `date-fns-tz` | Explicit Europe/London handling (gap #2). |
| Testing | Vitest + Testing Library, **Playwright** E2E, axe-core a11y checks | |

### API surface (maps 1:1 to the services)

| Method & path | Service call | Roles |
|---|---|---|
| `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | `auth.authenticate` | all |
| `GET /reference/resources?active_only=` | `reference_service.list_resources` | all |
| `GET /reference/departments`, `/courses`, `/students` | reference_service | Staff+ for students |
| `GET /bookings?from&to&resource_id&status&department&course&page&page_size` | `search_service.search_bookings` | role-scoped |
| `GET /bookings/{id}` | `search_service.get_booking` (404 if not visible) | role-scoped |
| `POST /bookings` | `booking_service.create_booking` | Student, Staff |
| `PATCH /bookings/{id}` | `booking_service.update_booking` | owner / Staff |
| `POST /bookings/{id}/cancel` | `cancel_booking` | owner / Staff |
| `POST /bookings/{id}/attendance` `{status}` | `update_booking(status=…)` | Staff |
| `DELETE /bookings/{id}` | `delete_booking` | Staff |
| `GET /resources/{id}/availability?date=` | `busy_intervals` + `free_start_times` | Student, Staff |
| `GET /analytics?start&end` | `analytics_service.build_report` → JSON | Manager |
| `GET /reports/{name}.csv?start&end`, `GET /reports.zip` | `export_tables` | Manager |

Error mapping: `ValidationError` → **422** `{messages: [...]}`; `PermissionDenied` → **403**;
`BookingError` → **409** (conflicts) or **400**; not found or not visible → **404**.

### Screens / information architecture

| Route | Who | Replaces | Upgrade over Streamlit |
|---|---|---|---|
| `/login` | all | sign-in page | Real auth; demo-account picker only in dev |
| `/` dashboard | Student/Staff | home | Upcoming bookings as cards, quick "Book again", next free slot |
| `/book` | Student/Staff | "New booking" tab | **Visual day/week timeline per resource** (click a free cell to book), resource filter by type, capacity and step-free access, Staff "book for" combobox with search |
| `/bookings` | all | "Find bookings" | Server-paginated table, URL-synced filters, status chips, row → detail drawer |
| `/bookings/[id]` | all | "Manage a booking" | Detail, reschedule via the same timeline, confirm dialogs for cancel/delete, attendance toggle, **audit history** |
| `/resources` (new) | all | n/a | Resource catalogue with location, opening hours and accessibility |
| `/analytics` | Manager | analytics page | KPI tiles, interactive charts with hover, period presets, every chart with a "view as table" toggle |
| `/reports` | Manager | reports page | Preview + per-table CSV + ZIP |
| `/admin/closures`, `/admin/sessions` (later) | Staff/Manager | none | Uses the unused `resource_closure` / `session_slot` tables |

Role guard: Next.js `middleware.ts` redirects unauthenticated users. Layouts hide navigation the role
cannot use. **The API still enforces every permission**, so the UI never stands in for authorisation.

### Phased roadmap

**Phase 0: Backend prep (about 1 week)**
1. Add `api/` package: FastAPI app, Pydantic DTOs mirroring `models.py`, dependency `get_connection()`
   per request, exception → HTTP mapping.
2. Real auth: add a `password_hash` column (argon2) or an SSO stub; httpOnly session cookie; CORS for the Next origin.
3. Fix timestamps: store UTC ISO-8601, and pass "today" explicitly in Europe/London to services (they already accept `today`/`now`).
4. Pagination (`limit`/`offset` + total count) in `fetch_bookings`.
5. Decide 1-resource vs M:N (gap #3) and make the repository match.
6. API tests with `httpx.AsyncClient` that reuse the existing fixtures. Export the OpenAPI JSON in CI.

**Phase 1: Frontend foundation (about 1 week)**
- `web/` Next.js app (monorepo next to `src/`), Tailwind, shadcn/ui, design tokens (light/dark), and the
  generated API client.
- Auth flow, app shell (sidebar, topbar, role badge), error/empty/loading states, toast system.

**Phase 2: Booking flows (1–2 weeks)**
- Bookings list + filters + detail drawer.
- New booking with availability timeline, zod schema mirroring `validation.py` (30-min grid, 08:00–20:00,
  30 min–4 h, ≤ 6 months, reason ≤ 200 chars), and server 422/409 messages shown inline.
- Edit, cancel, attendance and delete with confirmation; optimistic updates and rollback.

**Phase 3: Manager analytics and reports (about 1 week)**
- Return analytics as JSON (DataFrame → records). Use the same palette and keep value labels.
- Reports: preview tables + download links that stream CSV/ZIP from the API.

**Phase 4: Quality and hardening (about 1 week)**
- Playwright E2E per role (Student books → conflict shown → cancels; Staff books for a student → records
  attendance → deletes; Manager exports, and the ZIP contains no IDs).
- axe accessibility checks on each page (NFR-06 keyboard check, still pending today).
- Retention job (gap #6), and complementary suppression if required (gap #7).
- Deployment: Next on Vercel or a container, FastAPI in a container, and move to Postgres when there is more than one writer.

**Phase 5 (optional): new features the schema already supports.** Session-slot booking UI, closure
management, step-free filter, approval workflow (`approved_by`), "needs attention" queue.

### Repo layout after migration

```
booking-prototype/
├── src/booking_app/        # unchanged domain + services
│   └── api/                # NEW FastAPI app, routers, schemas, deps
├── web/                    # NEW Next.js app
│   ├── app/(auth)/login
│   ├── app/(app)/{page,book,bookings,resources,analytics,reports}
│   ├── components/ui       # shadcn
│   ├── lib/api             # generated client
│   └── lib/validation.ts   # zod mirror of validation.py
├── tests/                  # + tests/api
└── docs/
```

Keep the Streamlit app running until Phase 3 lands. Both clients use the same services, so you can
compare them side by side.

### Things to agree with the team before starting
1. The auth model for the demo (passwords vs SSO stub vs demo-only).
2. Single resource vs multi-resource bookings.
3. Whether to stay on SQLite for the coursework or move to Postgres now.
4. Which unused schema features, if any, are in scope.
