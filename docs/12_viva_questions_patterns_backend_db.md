# Viva Question Bank: Design Patterns, Backend, Streamlit, ER and Database Design

- **Deck:** the 33-slide HTML deck (claude.ai artifact `XD43tcsuLa6m6kDkVoDA9V`).
- **Code:** `main` @ `9311329`, schema v9 (`src/repositories/schema.sql`).
- **Purpose:** the questions a marker or architect is likely to ask about the things the deck
  **does not explain**: which design patterns are used and why, where the "backend" is, why
  Streamlit, how to read the ER diagram, why each variable, threshold and data type was chosen,
  and how the database is designed.
- `docs/11_architecture_qa_bank.md` already covers security, hosting, concurrency, privacy and
  testing. This file does not repeat those topics. It goes deeper on design and data.

Each question has a short **model answer** based on the code. **Trap** lines are the follow-up
questions that catch people out.

---

## 0. What the deck is missing on these topics

| Gap | Why a marker will notice | Suggested fix |
|---|---|---|
| **No design-patterns slide.** Slide 5 shows layers, and slides 20 and 23 mention frozen dataclasses and "thin views", but no pattern is ever named. | It is a programming module. "Which patterns did you use?" is almost certain to come up. | Add one slide that names each pattern and the file that uses it (§A). |
| **No "why Streamlit / where is the backend" slide.** | Streamlit runs the UI and the Python logic in one process, so people ask whether there is a backend at all. | Add a slide: "the backend is `endpoints/` + `features/` + `repositories/`, run in the same process as Streamlit", with the trade-offs (§B). |
| **No ER notation key or normalisation statement.** Slides 16–19 show diagrams but never say which normal form, why a junction table exists, or why statuses are a lookup table. | ER questions usually start with "what normal form is this?" | Add a legend and one line: "3NF, with two deliberate exceptions" (§C3). |
| **No data dictionary.** There is no slide on the chosen types: dates as `TEXT`, booleans as `INTEGER 0/1`, IDs as `TEXT`. | "Why is a date a string?" is a classic SQLite question. | Add a small table of types and the reason for each (§D). |
| **Thresholds have no justification.** The 20% underused limit, the suppression limit of 5, the 1.5× pressure multiplier, 30-minute slots, 4 h max, 6 months ahead, and 12 months of retention are listed but never explained. | "Why 5? Why 20%?" | Give each one a source or call it an assumption (§E). |
| **Slides 4, 7 and 31 have empty tables** (rules, role matrix, limitations). | They are the slides that answer the "why" questions. | Fill them in before presenting. |
| **Test counts don't agree.** The deck says 568 tests in 46 files; `docs/10` counted 513 in 43 files on an older commit. | A marker who runs `pytest` will see the real number. | Re-run on the commit you submit and quote that. |
| **`approved_by` column and the "Pending/Approved" vocabulary.** Booking approvals were deferred (slide 30), but the column still exists. | "What is `approved_by` for?" | Say it is reserved for the deferred approval workflow, or drop it. |

---

## A. Design patterns

**A1. Which design patterns does the system use? Name them and point to the code.**
> | Pattern | Where | What it buys us |
> |---|---|---|
> | **Layered architecture** | `frontend → endpoints → features → repositories → SQLite`; enforced by `tests/test_layer_boundaries.py` | Each layer can change without breaking the others; the UI can be swapped. |
> | **Facade** | `src/endpoints/endpoints.py` | One entry point for the UI. Permission checks and transactions sit behind it. |
> | **Repository** | `src/repositories/*_repository.py` | The only code that writes SQL. Services never see `sqlite3`. |
> | **Service layer** | `src/features/*/…_service.py` (e.g. `BookingService`, `AnalyticsService`) | Business rules live here, separate from both the UI and SQL. |
> | **MVVM** (Model–View–ViewModel) | `frontend/pages/*` (View), `frontend/viewmodels/*` (ViewModel), `models/*` (Model) | Pages only draw widgets; view models turn domain objects into display data. |
> | **Value Object / immutable DTO** | `@dataclass(frozen=True)` in `src/models/` (`Booking`, `BookingInput`, `DateRange`, `AnalyticsReport` …) | Validated once, cannot be changed afterwards, safe to cache and share. |
> | **Template Method / Strategy** | `EmailNotifier` → `ConsoleEmailNotifier`, `SmtpEmailNotifier` (`features/auth/email_notifier.py`) | Choose how email is delivered by configuration; tests use the console version. |
> | **Adapter** | `SessionConnection` in `repositories/database.py` | Makes a SQLAlchemy session (from `st.connection`) look like a `sqlite3` connection, so repositories didn't have to be rewritten for hosting. |
> | **Unit of Work (lightweight)** | `Database.write_transaction()` context manager with `BEGIN IMMEDIATE` | A booking and its audit row commit together or not at all. |
> | **Policy object** | `features/auth/permission_policy.py` | All "who may do what" rules in one place. |
> | **State machine** | Booking status `Booked → Cancelled / Attended / No-show`; trigger `bookings_status_transition` | Illegal transitions are impossible, even from a raw SQL client. |
> | **Constructor dependency injection** | Services take a `connection` in `__init__` | Tests pass an in-memory or temporary database. |

**A2. Why a Facade instead of letting pages call services directly?**
> Pages call only `Endpoints`. That gives us one place for permission checks and transaction
> boundaries, and one list of everything the UI is allowed to do. If we added a REST API, the
> facade's methods would become the routes.
> **Trap:** "Isn't `Endpoints` a god object?" Partly, yes. It is wide but shallow: each method
> delegates. The next step would be to split it per feature (`BookingEndpoints`, `AuthEndpoints`).

**A3. What is the difference between your Repository and Service layers?**
> A repository answers "how do I store or fetch this?" (SQL, rows → dataclasses).
> A service answers "is this allowed and what should happen?" (overlaps, opening hours,
> suggestions, privacy filters). For example, `BookingService` decides whether a move is valid,
> and `booking_repository` runs the `UPDATE`.

**A4. Why MVVM rather than MVC in Streamlit?**
> Streamlit has no controllers or routes. It reruns the whole script on every interaction. MVVM fits
> that model: the page (View) is redrawn from the view model's state each time, and the view
> model holds the formatting logic so it can be unit-tested without Streamlit.
> **Trap:** "Where is the binding?" Streamlit has no two-way binding. `st.session_state` plus
> the rerun is the binding, so it is MVVM in spirit, not a framework-level binding.

**A5. Why frozen dataclasses instead of dicts or ORM models?**
> Type hints, IDE support, equality for free, and immutability: once a `BookingInput` is
> validated it cannot be changed half-way through a request. Dicts allow typos in keys. ORM models
> hold mutable state and hide when queries run.
> **Trap:** "How do you 'update' a frozen object?" With `dataclasses.replace()`, which builds a new object.

**A6. Why didn't you use an ORM (SQLAlchemy models, Django ORM)?**
> Most rules are enforced in SQL (38 triggers, CHECK constraints, partial unique indexes), so
> we wanted to see the SQL. Plain parameterised SQL in repositories is easy to review. We do use
> SQLAlchemy, but only as the connection layer (via `st.connection`), not for mapping.
> **Trap:** "So you have SQL in Python strings. How do you stop injection?" Every value goes
> through `?` / named parameters. Never f-strings with user values. The only f-strings are
> `PRAGMA` calls on table names that come from our own schema.

**A7. Are there any patterns you considered and rejected?**
> - **Singleton for the DB:** rejected. `st.cache_resource` already gives one shared engine per
>   process, and a singleton would make tests share state.
> - **Observer/events for notifications:** not needed yet. Closure alerts are computed by a
>   query (the `bookings_needing_attention` view), not pushed.
> - **CQRS:** analytics reads use views and pandas frames, which is a light version of the idea,
>   but there is no separate read store.

**A8. Where do you NOT follow SOLID, honestly?**
> - Services depend on concrete repositories, not interfaces (no `Protocol`s), so the
>   Dependency Inversion principle is only half met. Tests use a real SQLite database instead of fakes.
> - `Endpoints` has many reasons to change (Single Responsibility is weak there).
> - Some business rules are in **both** Python and triggers. That is deliberate (defence in depth), but it is duplication.

---

## B. Backend and "why Streamlit"

**B1. Where is your backend?**
> There is no separate server. The backend is `endpoints/` + `features/` + `repositories/`,
> which run **in the same Python process** as the Streamlit UI. Each browser tab gets its own
> script run (thread), and they all share one SQLite file through a cached SQLAlchemy engine
> (`frontend/app.py`, `st.connection`).

**B2. Why Streamlit?**
> - The module is Python-based and the team's skills were in Python and pandas.
> - Analytics and charts (the Manager dashboard) are what Streamlit does best.
> - No HTML/JS/REST layer to build, so time went into rules, the schema and tests.
> - Built-in OIDC sign-in (`st.login`) and `st.connection` helped with auth and hosting.
> - Free hosting on Streamlit Community Cloud for the demo.

**B3. What are Streamlit's weaknesses for a booking system?**
> - **Whole-script rerun** on every click, which is less efficient and makes state handling awkward.
> - **No real routing or URLs** for deep links (we built page switching ourselves).
> - **Not built for many concurrent writers.** One process, so it scales up, not out.
> - **Limited control over UI and accessibility** (ARIA, keyboard focus, custom components).
> - **No public API**, so a mobile app or a timetable system cannot integrate with it.

**B4. How would you move to a "real" backend? What would change?**
> Because of the facade, the move is mechanical:
> 1. Put FastAPI in front of `Endpoints`, one route per method; dataclasses become Pydantic models.
> 2. Move from SQLite to PostgreSQL. Turn the triggers into PL/pgSQL or `EXCLUDE USING gist`
>    for overlap (a range constraint replaces the overlap triggers).
> 3. Build a React/Next.js front end that calls the API; Streamlit could remain for the Manager analytics.
> 4. Move sessions to signed cookies/JWT, and run retention from a scheduler (cron/Celery) instead of the CLI.
> `features/` and `models/` would be unchanged. That is the payoff of the layering.

**B5. Why not Flask/Django/FastAPI from the start?**
> Time and team size. A REST backend plus a JS front end doubles the surface to build and test.
> The prototype's purpose was to prove the rules, data model and analytics with stakeholders.
> **Trap:** "So is it production-ready?" No. It is a prototype with a clear migration path (B4).

**B6. How does state work between clicks if the script reruns?**
> `st.session_state` holds the signed-in user, the current page and form drafts per browser
> session. Everything else is re-read from the database on each run. That is why there is no stale
> data, and also why it costs more queries.

**B7. Why SQLAlchemy at all if you write raw SQL?**
> `st.connection(type="sql")` requires it, and it gives connection management that works on
> Streamlit Cloud. We use `NullPool` for file databases so each run opens and closes cleanly,
> and an event hook turns `PRAGMA foreign_keys = ON` on for every connection (SQLite has it off by default).

---

## C. ER diagram and database design

**C1. Walk me through your ER diagram. What is the central entity?**
> `bookings`. A user (`users.user_id`) **makes** many bookings. Each booking has a status
> (`booking_statuses`) and may belong to a `session_slot`. A booking is linked to resources through
> the junction table `booking_resource (booking_id, resource_id, quantity)`. Resources belong to
> a `resource_type`, a `location` and an owning `department`. Every change writes an `audit_log` row.

**C2. Why is there a junction table `booking_resource` if a booking only uses one resource?**
> The model allows one booking to hold several resources (a room **plus** equipment, with
> `quantity`), which the brief's "rooms, labs, equipment" suggests. The current UI books one
> resource. The trigger `booking_resource_keeps_last_resource` makes sure a booking never ends up
> with zero resources.
> **Trap:** "Isn't that over-engineering?" It is one extra table, and it avoids a schema change
> when equipment bundles are added. The cost is a join on every booking query (indexed by
> `idx_booking_resource_resource_booking`).

**C3. What normal form is the schema in?**
> Third normal form (3NF) for the core tables: each non-key column depends on the key, the whole
> key and nothing but the key. Lookup data (departments, courses, types, statuses, locations)
> is in its own tables. **Deliberate exceptions:**
> - `bookings.course_id` is stored even though it could be derived from the user. It records
>   the course **at the time of booking**, a historical snapshot, so reports don't change when a
>   student changes course.
> - `bookings` stores `booking_date/start_time/end_time` even when `slot_id` is set (the session
>   already has them). Triggers `bookings_slot_alignment_*` and `session_slot_reschedule_attendees`
>   keep the copies in sync, and storing them lets one overlap query cover both kinds of booking.

**C4. Why a `booking_statuses` lookup table AND a CHECK on its text?**
> The lookup table gives a foreign key (no invalid status IDs, and readable joins). The CHECK stops
> someone inserting a fifth status that the code doesn't understand. The transition rules
> themselves are in the `bookings_status_transition` trigger.

**C5. Explain the cardinalities on the diagram.**
> - department 1 — * course, department 1 — * resources, department 1 — * users
> - users 1 — * bookings (as maker), users 1 — * bookings (as `booked_for_user_id`, staff booking for a student)
> - bookings * — * resources via `booking_resource`
> - session_slot 1 — * bookings (seats), resources 1 — * session_slot
> - resources 1 — * resource_closure
> - department * — * users via `special_resource_access` (listed students)
> - users 1 — * auth_identities (Google/Microsoft), auth_challenges, auth_events
> **Trap:** "Why two foreign keys from bookings to users?" `user_id` = who made it,
> `booked_for_user_id` = whose seat it is. The trigger `bookings_booked_for_requires_staff_*` allows
> only staff to fill it in.

**C6. Why are `warwick_people` / `warwick_students` separate from `users`?**
> They mirror the **university directory** (who exists). `users` is **who has an account in our
> app**. Keeping them apart means the directory can be refreshed without touching accounts or
> bookings, and sign-in checks the directory (`directory_check.py`) before an account is created.

**C7. What do your `ON DELETE` choices mean?**
> - Almost everything is `RESTRICT`: you cannot delete a department, user or resource that is still referenced.
>   History is protected.
> - `booking_resource → bookings` is `CASCADE`: deleting a (cancelled) booking removes its link rows.
> - `bookings.approved_by` is `SET NULL`.
> - Bookings themselves can only be deleted once `Cancelled` (trigger `bookings_delete_requires_cancelled`).
> **Trap:** "Then how does retention delete a user's data?" The retention service deletes in
> dependency order inside one transaction, or masks the user (`users.is_masked = 1`) on opt-out.

**C8. Why use triggers? Isn't business logic in the database bad practice?**
> The rules that protect **integrity** (no overlap, capacity, opening hours, status transitions,
> delete only when cancelled) are in the database, so no code path or race can break them, including
> two users clicking at once. The Python checks run first to give friendly messages. The triggers
> are the last line of defence.
> **Trap:** "Downsides?" They are harder to test, debug and move to another database, and rules are
> duplicated in two languages. We accept that for the safety-critical rules only.

**C9. How does overlap detection actually work?**
> Two bookings on the same resource overlap when `new.start < existing.end AND new.end > existing.start`
> and both are active (`Booked`, and, for seats, the session rules). That uses strict inequalities, so
> back-to-back (10:00–11:00 then 11:00–12:00) is allowed. Triggers:
> `bookings_no_active_overlap_insert/update` and `booking_resource_no_active_overlap_update`.
> The writes run under `BEGIN IMMEDIATE`, so two writers are serialised.
> **Trap:** "Times are strings. Does `<` work?" Yes, because they are zero-padded `HH:MM`, so string
> order is the same as time order. The CHECK constraints guarantee the format.

**C10. What are your 6 views for?**
> `booking_report`, `seminar_analytics_report`, `seminar_analytics_masked`, `booking_export`,
> `bookings_needing_attention` (closure alerts) and `bookings_without_resource` (an integrity check:
> should always be empty). They give reports one fixed, column-limited shape. The `*_masked` and `*_export` views leave out identifiers, so privacy is
> applied in SQL before pandas sees the data.

**C11. What indexes did you add and why?**
> Indexes match the queries we run most:
> - `idx_bookings_user_date (user_id, booking_date)`: "my bookings".
> - `idx_bookings_date_time_status`: overlap checks and the calendar.
> - `idx_booking_resource_resource_booking`: availability per resource.
> - `idx_session_slot_resource_date`: sessions on a day.
> - `idx_audit_log_actor_changed`: audit by person and time.
> - Foreign-key columns are indexed, because SQLite does not index them automatically.
> **Partial unique indexes** carry business rules: one *pending* access request per student and
> department (`idx_special_access_requests_one_pending`), and one *open* retention notice per user
> (`idx_retention_notice_open_user`).

**C12. How are schema changes managed?**
> `PRAGMA user_version` stores the version (now 9). `src/repositories/migrations/` holds the
> step scripts (`v1_to_v3.sql` … `v8_to_v9.sql`). On start-up `Database` reads the version and
> applies the missing steps, then runs `PRAGMA foreign_key_check`.
> **Trap:** "Rollback/down migrations?" There are none. We'd restore from a file copy. Alembic would
> be the tool if we moved to Postgres.

**C13. What does `retention_override (flag INTEGER PRIMARY KEY CHECK (flag = 1))` do?**
> It is a single-row "switch" table: the CHECK means at most one row can exist. Its presence lets
> the retention process temporarily bypass the "delete only cancelled" trigger while it purges old records.
> It is a common SQLite idiom because SQLite triggers cannot read application variables.

**C14. Why SQLite and not PostgreSQL/MySQL?**
> Zero setup (one file), it ships with Python, it is easy for markers to run, and it supports
> triggers, CHECKs and partial indexes. The weakness is **one writer at a time**, which is fine for
> a prototype and a single department, but not for campus-wide load (see B4).

---

## D. Data types and "why is this variable this type?"

| Column / variable | Type chosen | Why | Likely follow-up |
|---|---|---|---|
| `booking_date` | `TEXT` `YYYY-MM-DD`, with `GLOB` + `date()` CHECK | SQLite has no DATE type. ISO-8601 text sorts correctly and works with `date()`/`strftime()`. | "How do you stop `2025-02-30`?" The CHECK `strftime('%Y-%m-%d', d) = d` rejects dates that don't exist. |
| `start_time` / `end_time` | `TEXT` `HH:MM` | Zero-padded, so string comparison = time comparison. `end_time > start_time` is a CHECK. | "Overnight bookings?" Not allowed: hours are 08:00–20:00. |
| `created_at` | `datetime('now','localtime')` | Readable in the audit log. | **Weak spot:** local time, no timezone. UTC would be better for hosting (BST changes). |
| `is_active`, `is_masked`, `step_free_access` | `INTEGER` with `CHECK IN (0,1)` | SQLite has no BOOLEAN. The CHECK stops values like 2. | |
| `user_institutional_id`, `student_id` | `TEXT` matching 7 digits | IDs are labels, not numbers: no arithmetic, and leading zeros must be kept. | "Why `TEXT` for a number?" Same reason as phone numbers. |
| `booking_id`, `user_id` | `INTEGER PRIMARY KEY` | An alias for SQLite's rowid: fast and auto-incrementing. | "Why not UUIDs?" Not needed in one database. UUIDs would hide the count if exposed in URLs. |
| `booking_code` | `TEXT` 6 digits, unique index | Shown to the user. Text keeps leading zeros. | **Gap:** nothing looks a booking up by it yet. |
| `user_type` / `role` | `TEXT CHECK IN ('Student','Staff','Manager')` | Only three fixed values, so a lookup table isn't worth it. | "Why a lookup table for statuses but not roles?" Statuses have transitions and appear in reports; roles are fixed in code (`PermissionPolicy`). |
| `quantity`, `capacity`, `max_attendees` | `INTEGER CHECK > 0` | Guards against zero or negative. Triggers also check capacity ≤ the type's maximum. | |
| Password | scrypt hash, never the password | Memory-hard, so brute force is slow. | See `docs/11` §D. |
| One-time codes | HMAC-SHA256 with a pepper | A database leak doesn't reveal live codes. | |
| Python models | `@dataclass(frozen=True)` + type hints | See A5. | |
| `DB_PATH`, `APP_BASE_URL` etc. | Environment variables with defaults | 12-factor style: the same code runs locally, in tests and on Streamlit Cloud. | |

---

## E. Config values in `src/config.py`: "why that number?"

Be honest: most of these are **assumptions to confirm with stakeholders**, and they live in one file
so they can be changed without touching code.

| Variable | Value | Answer to "why?" |
|---|---|---|
| `OPENING_TIME` / `CLOSING_TIME` | 08:00 / 20:00 | Typical teaching-building hours. Each resource can also have its own `open_time/close_time`. |
| `SLOT_MINUTES`, `MIN_BOOKING_MINUTES` | 30 | Half-hour grid: fine enough for study rooms, and keeps the calendar and overlap logic simple. |
| `MAX_BOOKING_MINUTES` | 240 (4 h) | Fairness: one person cannot block a room all day (Student Services' equity goal). |
| `MAX_ADVANCE_MONTHS` | 6 | About one term ahead. Stops speculative block-booking a year out. |
| `REASON_MAX_LENGTH` | 200 | Enough for a purpose. Short, because free text may hold personal data (data minimisation). |
| `UNDERUSED_THRESHOLD` | 0.20 | Manager's "underused" flag. A stated assumption; it should be agreed with the Learning Resources Manager. |
| `SUPPRESSION_THRESHOLD` | 5 | Small-number suppression: a group with under 5 bookings could identify a person. Statistical disclosure practice commonly uses thresholds in this range. Shown as "suppressed", never 0. |
| `PRESSURE_WEEK_MULTIPLIER` | 1.5 × median | The median resists outliers better than the mean. 1.5× is a simple, explainable "busy week" rule. |
| `RETENTION_MONTHS` / `RETENTION_REPLY_DAYS` | 12 / 30 | One academic year of history for planning, then storage limitation under UK GDPR. 30 days is a reasonable reply window. |
| `PASSWORD_MIN_LENGTH` | 12 | Length beats complexity rules (NCSC guidance favours long passwords). |
| `LOGIN_FAILURE_LIMIT` / `LOGIN_LOCKOUT_MINUTES` | 5 / 5 | Slows guessing without locking real users out for long. |
| `EMAIL_CODE_*` | 6 digits, 10 min, 5 tries, 60 s resend | 10⁶ codes × 5 tries makes guessing a code unlikely. A short life-time limits replay. The resend gap limits email spam. |
| `AUTH_AUTO_ENROL`, `MOCK_LOGIN_ENABLED` | on by default | Demo convenience. **Must be off when hosted.** Expect this question. |

**Trap:** "If the manager wants 15%, what do you change?" One line in `config.py`. No code or schema change.

---

## F. Quick-fire questions (one-line answers)

1. *What is the primary key of `booking_resource`?* `(booking_id, resource_id)`, a composite key.
2. *How many tables, views and triggers?* 22 / 6 / 38, schema v9.
3. *Are foreign keys enforced in SQLite by default?* No. We turn them on for every connection.
4. *What does `BEGIN IMMEDIATE` do?* It takes the write lock at the start, so two writers can't both read "free" and then both insert.
5. *Where is a status change blocked from going backwards?* Trigger `bookings_status_transition`.
6. *How is `updated_at` maintained?* Trigger `bookings_touch_updated_at`.
7. *Why are session seats bookings and not a separate table?* So capacity, overlap, audit and analytics all reuse one path.
8. *What stops a session being shrunk below its attendees?* Trigger `session_slot_capacity_not_below_attendees_update`.
9. *Which layer may import `sqlite3`?* Only `repositories/`. The layer test fails the build otherwise.
10. *What is the Adapter in your code?* `SessionConnection`: a SQLAlchemy session that looks like `sqlite3`.
11. *Where do exceptions live?* `models/errors.py`, e.g. `RepositoryIntegrityError` wraps `sqlite3.IntegrityError` so services don't depend on SQLite.
12. *What does the UI do with a `PermissionDenied`?* It shows a friendly message. The service re-checks even if the UI hides the button.

---

## H. Software development life cycle (SDLC) and process

**Evidence in the repository:**
- **Commits:** 103 commits from 25 Nov to 7 Dec 2026. 24 are merge commits from pull requests.
- **Remote branches:** 22.
- **First commit:** "docs: requirements, architecture, database design, ethics review, business
  rules", so the documents came before the code.
- **Requirements and rules:** requirements are tagged FR/NFR with MoSCoW priorities
  (`docs/01_requirements.md`), and there are 45 business rules (`docs/05`).
- **Schema history:** six migration scripts took the schema from v1 to v9.
- **CI:** smoke tests, the full test suite on 3 Python versions, ruff, pip-audit and gitleaks.
- **Pre-commit:** gitleaks, ruff and the smoke tests run before every commit.

**What the deck is missing:**
- Slide 30 names "iterative sprints", but no sprint is shown: no sprint dates, no backlog, no burndown chart.
- There is no use-case diagram and no class diagram. The deck only has a sequence diagram (slide 6) and a state diagram (slide 8).
- The deck never says which prototyping model this is (throwaway or evolutionary).
- No slide links requirements to tests.

### H1. Which SDLC model did you follow, and why?
> **Iterative and incremental** (Agile-style), with a short plan-driven start:
> 1. Write the requirements, business rules and schema first. This was needed because the data
>    model drives everything.
> 2. Build in increments: schema v1 → v9; then feature modules (bookings, sessions, analytics,
>    retention, auth); then refactoring and hardening.
>
> Each increment added a feature together with its tests and a migration.
>
> **Why not pure Waterfall?** Requirements changed as we went, for example the retention
> rules, closures and special access, and the sign-in method. The nine schema versions show that
> change happened.
>
> **Why not full Scrum?** It is a seven-person student team with no product owner available day
> to day. We kept the Agile practices that were worth it: short iterations, pull requests,
> CI, and a backlog in GitHub Issues. We dropped the formal ceremonies.
>
> **Trap:** "Name your sprints, with dates and goals." Prepare a timeline slide.

### H2. Is this a throwaway prototype or an evolutionary one?
> **Evolutionary.** The layering, the tests and the migrations are there so the code can grow
> into the real system. Only the Streamlit UI and the SQLite database would be replaced (see B4).
>
> **Trap:** "Then why call it a prototype?" Because some parts are still for demos only: mock
> login, no scheduler, and no admin role. So it isn't production-ready, even though most of the
> code would be kept.

### H3. Walk me through the phases and the artefact each one produced.
> | Phase | Artefact |
> |---|---|
> | Requirements | `docs/01_requirements.md` (FR/NFR + MoSCoW), `05_business_rules.md`, `07/08` assumptions and stakeholder questions |
> | Analysis and design | `02_architecture.md`, `03_database_design.md`, ER diagram, `docs/sql/initial_schema.sql`, `09_auth_…_plan.md` |
> | Ethics and privacy | `04_ethics_privacy_usability.md`, done **before** the code (privacy by design) |
> | Implementation | `src/`, through feature branches and pull requests |
> | Testing | `tests/`, mirroring the source tree; smoke, unit, integration and Streamlit `AppTest` page tests |
> | Deployment | Streamlit Community Cloud, `st.connection`, `.streamlit/` config |
> | Maintenance | migrations v1→v9, `06_refactor_guide.md`, the retention CLI |

### H4. How did you gather and prioritise requirements?
> - **Sources:** the scenario brief, and two stakeholder personas (the Learning Resources Manager
>   and the Student Services representative).
> - **Prioritising:** each requirement was tagged with **MoSCoW** (Must / Should / Could / Won't).
> - **Open questions:** anything we were unsure about was written down as an **assumption** to
>   confirm with the stakeholders (`docs/07`, `08`, deck slide 4), not treated as a fact.
>
> **Trap:** "Did you actually talk to a stakeholder?" Be honest. If not, say the stakeholders
> were personas from the brief and that we prepared an interview plan.

### H5. How do you know every requirement was built and tested? (traceability)
> Business rules are numbered (BR-01 …), and the code and tests refer to them by number
> (for example BR-30 suppression and BR-37 restricted resources).
>
> **Gap:** the deck has no traceability matrix that maps requirement → code → test → status.
> Add one: it is the standard answer to this question.

### H6. How did you handle changing requirements?
> - **Schema changes** were made as numbered migrations, and a database at any older version is
>   upgraded automatically. No change was made by hand.
> - **Every change** went through a branch and a pull request, so CI re-ran all the tests.
> - **New thresholds** went into `config.py`, so the stakeholders can change their minds without
>   a code change.

### H7. Did you do test-driven development (TDD)?
> **Partly. Be honest, because the deck already is (slide 29).**
> - We wrote the rules first and the tests that confirm them just after. Strictly, that is
>   test-after, not test-first.
> - Every bug got a regression test.
> - Next time we would write the failing test first (red → green → refactor).
>
> **Trap:** "Show me a commit where the test came before the code." Only 8 of the 103 commit
> messages are test commits, so don't claim strict TDD.

### H8. How does your testing map onto the V-model?
> | Development stage | Test level that checks it |
> |---|---|
> | Requirements | Acceptance: the smoke tests (end to end) and the Streamlit `AppTest` page tests |
> | Architecture | Integration: the `test_layer_boundaries.py` import check, and repository tests against a real SQLite database |
> | Detailed design | Unit: services, validators and view models |
> | Database design | The triggers are tested directly with SQL, including tests of two writers at once |

### H9. Describe your version control and CI/CD.
> **Branching:** feature branches and pull requests (GitHub Flow). `main` is protected, and each
> pull request needs a reviewer.
>
> **CI** (`.github/workflows/ci.yml`) runs on every push and pull request:
> 1. smoke tests;
> 2. the full test suite on Python 3.11, 3.12 and 3.13, with coverage measured on 3.12;
> 3. `ruff` (real errors only) and `pip-audit`;
> 4. `gitleaks` to catch committed secrets.
>
> **Pre-commit hooks** run the same checks locally.
>
> **CD:** Streamlit Cloud redeploys from the branch. There is no staging environment.
>
> **Trap:** "gitleaks is in CI, so how did an OAuth secret get committed?" See `docs/10` §0.
> The scan was added after that commit. Say the secret was rotated, if it was.

### H10. What was your Definition of Done?
> A change was done when:
> - the code was merged through a reviewed pull request;
> - CI was green;
> - it had tests for its rule;
> - the docs or migration were updated where needed;
> - and no layer-boundary violation was introduced.
>
> **Gap:** this isn't written down anywhere. Add it to the README or the deck.

### H11. How did seven people split the work without stepping on each other?
> **By layer and feature** (deck slide 28): bookings/sessions, schema/repositories,
> privacy/analytics/retention, and auth/UI/tests.
>
> - The **facade** and the **layer test** set the contracts between those areas.
> - **Pull requests** caught overlaps.
>
> **Trap:** "Commit counts are very uneven." Commits undersell review, design and testing. Name
> what each person owned.

### H12. How did you manage risk?
> | Risk | What we did about it |
> |---|---|
> | Double bookings | Overlap checks in database triggers, plus serialised writes |
> | Privacy | Suppression of small groups, masked views, retention |
> | Security | Hashed passwords and codes, lockout, gitleaks |
> | Scope creep | Approvals deferred (slide 30) to protect core CRUD |
> | Team | Owners per area, pull-request review |
>
> **Gap:** there is no risk register. A small table on a slide would answer this question.

### H13. What UML diagrams did you produce, and which are missing?
> **Have:** a sequence diagram (closure switch), a state diagram (booking lifecycle), an ER
> diagram and a layer diagram.
>
> **Missing:**
> - a **use-case diagram**, showing the three actors and their use cases (this is the classic
>   requirements diagram);
> - a **class diagram** of `models/` and the services;
> - an **activity diagram** for the booking flow or retention.
>
> Markers often ask "where's your use-case diagram?"

### H14. How would you maintain and evolve this after hand-over?
> - **Maintenance types:** corrective (regression tests), adaptive (move to Postgres or FastAPI),
>   perfective (accessibility, UI) and preventive (pip-audit, refactoring).
> - **Already in place:** the migrations, `config.py` and the docs folder make hand-over possible.
> - **Still needed:** a scheduler for retention, monitoring and logging, and a staging
>   environment.

### H15. What would you do differently next time? (reflection)
> - Write the tests before the code.
> - Agree the thresholds with the stakeholders before building the analytics.
> - Set up the security scans on day one.
> - Run real sprints with written goals and short retrospectives.
> - Draw the use-case and class diagrams up front.
> - Choose the hosting target earlier, because it forced late changes (`st.connection`).

### H16. Trap: "Your Git history covers only 25 Nov – 7 Dec. Where are the sprints?"
> Get this answer ready, because a marker can see it in the log. The first commit already
> contains all the design documents. If earlier work happened in another repository, or the
> history was squashed, say so plainly. Then point to the evidence of iteration that is there:
> 24 merged pull requests and schema versions v1→v9 in 13 days. Say they were **short
> iterations of a few days each**, not two-week sprints.

---

## G. The hardest questions (prepare these)

1. **"Draw the ER diagram for bookings from memory."** Practise the six-table core: users, bookings,
   booking_statuses, booking_resource, resources, session_slot.
2. **"Show me one rule enforced in both Python and SQL, and tell me what happens if they disagree."**
   Overlap: `booking_validator.py` + `bookings_no_active_overlap_insert`. If they disagree, the trigger
   wins and the user sees a `RepositoryIntegrityError` → "that slot was just taken".
3. **"If 500 students book at 9:00 on results day, what breaks first?"** The SQLite write lock:
   writes queue. Reads are fine. The fix is Postgres (B4).
4. **"Why is this a good design if Streamlit is the wrong tool for production?"** Because the
   Streamlit part is the thinnest layer. Everything below `endpoints/` survives the move.
5. **"Which design pattern would you add next?"** Interfaces (`Protocol`) for repositories, so
   services can be tested with fakes, plus a proper per-feature split of the facade.
