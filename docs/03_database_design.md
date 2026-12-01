# Database Design

The schema is for the `repositories` package's SQLite data layer, consistent
with [the architecture](./02_architecture.md). It uses reference tables for
`department`, `course`, `resource_type`, and `booking_statuses`; operational
records in `users`, `resources`, `session_slot`, `bookings`, and
`booking_resource`; special-resource department/user access in
`special_resource_access`; a separate `audit_log` for change history; and
`retention_notice` for the 12-month retention review.

## Entity relationship diagram

```mermaid
erDiagram
    RESOURCES }o--|| LOCATIONS : references
    BOOKINGS }o--|| USERS : references
    BOOKING_RESOURCE ||--|| BOOKINGS : references
    BOOKING_RESOURCE ||--|| RESOURCES : references
    USERS }o--|| COURSE : references
    COURSE }o--|| DEPARTMENT : references
    BOOKINGS }o--|| COURSE : references
    USERS }o--|| DEPARTMENT : references
    SPECIAL_RESOURCE_ACCESS }o--|| DEPARTMENT : restricts
    SPECIAL_RESOURCE_ACCESS }o--|| USERS : permits
    RESOURCES }o--|| RESOURCE_TYPE : references
    SESSION_SLOT }o--|| RESOURCES : references
    RESOURCE_CLOSURE o{--o| RESOURCES : references
    BOOKINGS }o--|| SESSION_SLOT : references
    RESOURCES }o--o| DEPARTMENT : optionally references
    BOOKINGS }o--|| BOOKING_STATUSES : references
    USERS ||--o{ AUDIT_LOG : performs
    USERS |o--o{ RETENTION_NOTICE : notified
    BOOKINGS o|--o{ AUDIT_LOG : records

    USERS {
        INTEGER user_id PK
        INTEGER department_id FK
        VARCHAR(255) user_institutional_id UK
        VARCHAR(255) user_display_name
        VARCHAR(255) user_email
        VARCHAR(255) user_phone
        VARCHAR(255) user_type
        INTEGER course_id FK "nullable"
        VARCHAR(255) warwick_person_id FK "nullable"
        TEXT password_hash "nullable for demo accounts"
        INTEGER is_masked "1 for retention placeholders"
    }

    RESOURCES {
        INTEGER resource_id PK
        INTEGER location_id FK
        INTEGER resource_type_id FK
        INTEGER department_id FK "nullable"
        VARCHAR(255) name
        INTEGER is_active
        INTEGER capacity
        BOOLEAN weekday_open
        BOOLEAN weekend_open
        DATETIME open_time
        DATETIME close_time
    }

    BOOKINGS {
        INTEGER booking_id PK
        INTEGER user_id FK
        DATE booking_date
        TIMESTAMP start_time
        TIMESTAMP end_time
        INTEGER booking_status_id FK
        VARCHAR(255) booking_reason
        DATETIME created_at
        DATETIME updated_at
        DATETIME cancelled_at
        INTEGER approved_by FK "nullable"
        INTEGER course_id FK "nullable"
        INTEGER slot_id FK "nullable"
        INTEGER booked_for_user_id FK "nullable"
    }

    BOOKING_RESOURCE {
        INTEGER booking_id FK
        INTEGER resource_id FK
        INTEGER quantity
    }

    LOCATIONS {
        INTEGER location_id PK
        TEXT location_name
        TEXT location_type
        INTEGER floor
        VARCHAR(255) room_num
        BOOLEAN step_free_access
    }

    COURSE {
        INTEGER course_id PK
        VARCHAR(255) course_name
        INTEGER department_id FK
    }

    DEPARTMENT {
        INTEGER department_id PK
        VARCHAR(255) department_name
    }

    RESOURCE_TYPE {
        INTEGER resource_type_id PK
        VARCHAR(255) resource_type_name
        INTEGER resource_max_capacity
    }

    SESSION_SLOT {
        INTEGER slot_id PK
        INTEGER resource_id FK
        DATE session_date
        DATETIME start_time
        TIMESTAMP end_time
        INTEGER max_attendees
    }

    RESOURCE_CLOSURE {
        INTEGER closure_id PK
        DATE closure_date
        INTEGER resource_id FK "nullable"
        TEXT reason "nullable"
    }

    BOOKING_STATUSES {
        INTEGER booking_status_id PK
        TEXT booking_status_text
    }

    AUDIT_LOG {
        INTEGER id PK
        INTEGER actor_user_id FK "nullable"
        TEXT action
        INTEGER booking_id FK "nullable after booking deletion"
        TEXT change_summary
        TEXT subject_student_id "nullable"
        TEXT subject_institutional_id "nullable"
        DATETIME changed_at
    }

    RETENTION_NOTICE {
        INTEGER notice_id PK
        INTEGER user_id FK "NULL once settled"
        DATE cutoff_date
        DATE notified_on
        TEXT response "Agree or Opt out, nullable"
        DATE responded_on
        TEXT outcome "Deleted or Masked, nullable"
        DATE processed_on
        INTEGER bookings_affected
    }

    RETENTION_OVERRIDE {
        INTEGER flag PK "1 while a retention run deletes"
    }

    SPECIAL_RESOURCE_ACCESS {
        INTEGER department_id PK, FK
        INTEGER user_id PK, FK
    }
```
| Table | Group | Main function | Key relationships | Supports |
|---|---|---|---|---|
| `users` | People | Stores all system users (students, staff, managers); `user_type` drives permissions | Links to `department` and `course`; referenced by `bookings` as booker, attendee, or approver | Authorisation, department and course analytics |
| `department` | People | Lookup of departments so names stay consistent | Referenced by `users`, `course`, and `resources` | Per-department demand and underuse |
| `course` | People | Lookup of courses, each belonging to a department | Links to `department`; referenced by `users` and `bookings` | Course-level demand analysis |
| `resources` | Resources | Central catalogue of everything bookable (rooms, labs, equipment, sessions), with status, capacity, optional owning department, and opening hours | Links to `locations` and `resource_type`, and optionally to `department`; referenced by `booking_resource` and `session_slot` | Availability checks, utilisation, most-booked resources |
| `resource_type` | Resources | Lookup that classifies resources (room, lab, equipment, session) | Referenced by `resources` | Grouping analytics by type |
| `locations` | Resources | Physical position of a resource: building, floor, room number, step-free access | Referenced by `resources` | Location-based usage, accessibility |
| `bookings` | Bookings | One record per reservation: who, start and end, status, reason, cancellation time, approver, optional course and slot | Links to `users`, `booking_statuses`, `course`, and `session_slot`; parent of `booking_resource` | CRUD, clash checks, busiest times, cancellations, trends |
| `booking_resource` | Bookings | Junction table linking a booking to the resources it covers, with a quantity | Links `bookings` and `resources` (composite key) | Clash and stock checks, equipment demand, co-booking patterns |
| `session_slot` | Bookings | Predefined time slots for support sessions, with a maximum number of attendees | Links to `resources`; referenced by `bookings` | Slot fill rate, enforcing fixed session times |
| `booking_statuses` | Bookings | Lookup of allowed booking lifecycle states (`Booked`, `Cancelled`, `Attended`, `No-show`) | Referenced by `bookings` as `booking_status_id` | Status-transition enforcement, reporting consistency |
| `resource_closure` | Bookings | Records closure dates globally (`resource_id` NULL) or per resource, with optional reason | Optional link to `resources`; checked by booking and slot triggers and used by `bookings_needing_attention` | Closure enforcement, operational alerts, holiday/maintenance planning |
| `audit_log` | Governance | Immutable record of booking-related actions and who performed them | Linked to `users` (`actor_user_id`) and optionally `bookings` (`booking_id`) | Traceability, incident review, compliance evidence |
| `retention_notice` | Governance | One retention notice per person with bookings older than 12 months: cut-off date, their reply, and the outcome. `user_id` is cleared once settled | Optional link to `users` | Retention review, no identifying data after settlement |
| `retention_override` | Governance | Flag row that lets a retention run delete non-Cancelled bookings inside one transaction | None | Keeps the Cancelled-only delete rule for everyone else |
| `special_resource_access` | Access control | Lists Students permitted to use resources belonging to special departments | Each row references one `department` and one `users` record; `(department_id, user_id)` is unique | Student create/update permission for special resources; cancellation follows existing permissions |

`user_type` from `users` is constrained to `Student`, `Staff`, or `Manager`; `Manager` is
the stored value for the Learning Resources Manager role.

Resources may have no department (for example, shared study rooms). Department analytics
group bookings by the resource's department and omit bookings for resources with no department
from that grouping. Those bookings remain included in overall analytics and resource utilisation.

The schema defines six views: `booking_report`, `seminar_analytics_report`,
`seminar_analytics_masked`, `booking_export`, `bookings_needing_attention`, and
`bookings_without_resource`.

The `warwick_people` directory table stores the trusted identity, email, active
status and role used during account registration. The registration flow never
accepts a role from the user; it copies the role from this directory record.
Local passwords are newly chosen at registration and stored only as scrypt
hashes. Seeded demo users remain separate accounts without password hashes.



## SQLite schema and indexes

SQLite stores dates/times as text in this project. `DATE`, `DATETIME`, and
`TIMESTAMP` values below are represented as ISO-8601 text (`YYYY-MM-DD` and
`YYYY-MM-DD HH:MM:SS`) and validated with `CHECK` constraints where needed.

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE department (
    department_id INTEGER PRIMARY KEY,
    department_name TEXT NOT NULL UNIQUE
);

CREATE TABLE course (
    course_id INTEGER PRIMARY KEY,
    course_name TEXT NOT NULL,
    department_id INTEGER NOT NULL,
    FOREIGN KEY (department_id)
        REFERENCES department (department_id) ON DELETE RESTRICT
);

CREATE TABLE users (
    user_id INTEGER PRIMARY KEY,
    department_id INTEGER NOT NULL,
    user_institutional_id TEXT NOT NULL UNIQUE,  -- seeded demo ID or registered Warwick ID
    user_display_name TEXT NOT NULL,
    user_email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    user_phone TEXT,
    user_type TEXT NOT NULL CHECK (user_type IN ('Student', 'Staff', 'Manager')),
    course_id INTEGER,
    password_hash TEXT,                         -- scrypt hash for registered Warwick accounts
    warwick_person_id TEXT UNIQUE,              -- NULL for seeded demo accounts
    student_id TEXT UNIQUE,                     -- NULL for demo and non-student accounts
    is_masked INTEGER NOT NULL DEFAULT 0 CHECK (is_masked IN (0, 1)),  -- 1 for retention placeholders
    FOREIGN KEY (department_id)
        REFERENCES department (department_id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id)
        REFERENCES course (course_id) ON DELETE RESTRICT
);

CREATE TABLE locations (
    location_id INTEGER PRIMARY KEY,
    location_name TEXT NOT NULL,
    location_type TEXT NOT NULL,
    floor INTEGER,
    room_num TEXT,
    step_free_access INTEGER NOT NULL DEFAULT 0 CHECK (step_free_access IN (0, 1))
);

CREATE TABLE resource_type (
    resource_type_id INTEGER PRIMARY KEY,
    resource_type_name TEXT NOT NULL UNIQUE,
    resource_max_capacity INTEGER NOT NULL CHECK (resource_max_capacity > 0)
);

CREATE TABLE resources (
    resource_id INTEGER PRIMARY KEY,
    location_id INTEGER NOT NULL,
    resource_type_id INTEGER NOT NULL,
    department_id INTEGER,
    name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    weekday_open INTEGER NOT NULL DEFAULT 1 CHECK (weekday_open IN (0, 1)),
    weekend_open INTEGER NOT NULL DEFAULT 0 CHECK (weekend_open IN (0, 1)),
    open_time TEXT NOT NULL CHECK (
        open_time GLOB '[0-2][0-9]:[0-5][0-9]'
        AND substr(open_time, 1, 2) BETWEEN '00' AND '23'
    ),
    close_time TEXT NOT NULL CHECK (
        close_time GLOB '[0-2][0-9]:[0-5][0-9]'
        AND substr(close_time, 1, 2) BETWEEN '00' AND '23'
        AND close_time > open_time
    ),
    UNIQUE (name, location_id),
    FOREIGN KEY (location_id)
        REFERENCES locations (location_id) ON DELETE RESTRICT,
    FOREIGN KEY (resource_type_id)
        REFERENCES resource_type (resource_type_id) ON DELETE RESTRICT,
    FOREIGN KEY (department_id)
        REFERENCES department (department_id) ON DELETE RESTRICT
);

CREATE TABLE session_slot (
    slot_id INTEGER PRIMARY KEY,
    resource_id INTEGER NOT NULL,
    session_date TEXT NOT NULL CHECK (
        session_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        AND date(session_date) IS NOT NULL
        AND strftime('%Y-%m-%d', session_date) = session_date
    ),
    start_time TEXT NOT NULL CHECK (
        start_time GLOB '[0-2][0-9]:[0-5][0-9]'
        AND substr(start_time, 1, 2) BETWEEN '00' AND '23'
    ),
    end_time TEXT NOT NULL CHECK (
        end_time GLOB '[0-2][0-9]:[0-5][0-9]'
        AND substr(end_time, 1, 2) BETWEEN '00' AND '23'
        AND end_time > start_time
    ),
    max_attendees INTEGER NOT NULL CHECK (max_attendees > 0),
    UNIQUE (resource_id, session_date, start_time, end_time),
    FOREIGN KEY (resource_id)
        REFERENCES resources (resource_id) ON DELETE RESTRICT
);

CREATE TABLE booking_statuses (
    booking_status_id INTEGER PRIMARY KEY,
    booking_status_text TEXT NOT NULL UNIQUE
        CHECK (booking_status_text IN ('Booked', 'Cancelled', 'Attended', 'No-show'))
);

CREATE TABLE bookings (
    booking_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    booking_date TEXT NOT NULL CHECK (
        booking_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        AND date(booking_date) IS NOT NULL
        AND strftime('%Y-%m-%d', booking_date) = booking_date
    ),
    start_time TEXT NOT NULL CHECK (
        start_time GLOB '[0-2][0-9]:[0-5][0-9]'
        AND substr(start_time, 1, 2) BETWEEN '00' AND '23'
    ),
    end_time TEXT NOT NULL CHECK (
        end_time GLOB '[0-2][0-9]:[0-5][0-9]'
        AND substr(end_time, 1, 2) BETWEEN '00' AND '23'
        AND end_time > start_time
    ),
    booking_status_id INTEGER NOT NULL,
    booking_reason TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    cancelled_at TEXT,
    approved_by INTEGER,
    course_id INTEGER,
    slot_id INTEGER,
    booked_for_user_id INTEGER,
    FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_status_id)
        REFERENCES booking_statuses (booking_status_id) ON DELETE RESTRICT,
    FOREIGN KEY (approved_by)
        REFERENCES users (user_id) ON DELETE SET NULL,
    FOREIGN KEY (booked_for_user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id)
        REFERENCES course (course_id) ON DELETE RESTRICT,
    FOREIGN KEY (slot_id)
        REFERENCES session_slot (slot_id) ON DELETE RESTRICT
);

CREATE TABLE booking_resource (
    booking_id INTEGER NOT NULL,
    resource_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (booking_id, resource_id),
    FOREIGN KEY (booking_id)
        REFERENCES bookings (booking_id) ON DELETE CASCADE,
    FOREIGN KEY (resource_id)
        REFERENCES resources (resource_id) ON DELETE RESTRICT
);

CREATE TABLE special_resource_access (
    department_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (department_id, user_id),
    FOREIGN KEY (department_id)
        REFERENCES department (department_id),
    FOREIGN KEY (user_id)
        REFERENCES users (user_id)
);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY,
    actor_user_id INTEGER,
    action TEXT NOT NULL CHECK (action IN (
        'CREATE', 'UPDATE', 'CANCEL', 'DELETE', 'APPROVE', 'REGISTER', 'LOGIN_FAILED'
    )),
    booking_id INTEGER,
    change_summary TEXT,
    subject_student_id TEXT,
    subject_institutional_id TEXT,
    changed_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (actor_user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_id)
        REFERENCES bookings (booking_id) ON DELETE SET NULL
);

CREATE TABLE retention_notice (
    notice_id INTEGER PRIMARY KEY,
    user_id INTEGER,
    cutoff_date TEXT NOT NULL,
    notified_on TEXT NOT NULL,
    response TEXT CHECK (response IN ('Agree', 'Opt out')),
    responded_on TEXT,
    outcome TEXT CHECK (outcome IN ('Deleted', 'Masked')),
    processed_on TEXT,
    bookings_affected INTEGER,
    CHECK (
        (outcome IS NULL AND user_id IS NOT NULL AND processed_on IS NULL)
        OR (outcome IS NOT NULL AND user_id IS NULL AND processed_on IS NOT NULL)
    ),
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX idx_retention_notice_open_user
    ON retention_notice (user_id) WHERE outcome IS NULL;

CREATE TABLE retention_override (
    flag INTEGER PRIMARY KEY CHECK (flag = 1)
);

CREATE INDEX idx_users_department ON users (department_id);
CREATE INDEX idx_users_course ON users (course_id);
CREATE INDEX idx_course_department ON course (department_id);
CREATE INDEX idx_resources_location ON resources (location_id);
CREATE INDEX idx_resources_type ON resources (resource_type_id);
CREATE INDEX idx_resources_department ON resources (department_id);
CREATE INDEX idx_session_slot_resource_date ON session_slot (resource_id, session_date);
CREATE INDEX idx_bookings_user_date ON bookings (user_id, booking_date);
CREATE INDEX idx_bookings_status ON bookings (booking_status_id);
CREATE INDEX idx_bookings_slot ON bookings (slot_id);
CREATE INDEX idx_bookings_booked_for ON bookings (booked_for_user_id);
CREATE INDEX idx_booking_resource_resource ON booking_resource (resource_id);
CREATE INDEX idx_audit_log_booking ON audit_log (booking_id);
CREATE INDEX idx_audit_log_actor_changed ON audit_log (actor_user_id, changed_at);
```

The audit log keeps the actor and action; `booking_id` becomes `NULL` when a
booking is deleted so the deletion event remains.

## Conflict prevention and validation

`session_slot` defines the canonical resource schedule and prevents duplicate
resource/time intervals through the composite `UNIQUE` constraint on
`(resource_id, session_date, start_time, end_time)`.

A session slot is a shared session: many bookings may reference the same
`slot_id`, one per attendee. Database triggers (schema version 4) enforce that:

- bookings sharing a `slot_id` are exempt from each other's overlap check, while
  overlaps with ad-hoc bookings or other slots still raise `booking_conflict`,
- active bookings per slot never exceed `session_slot.max_attendees`
  (`slot_full`),
- a slot-backed booking's date, times and resource match the slot
  (`slot_mismatch`), so `slot_id` cannot be used to dodge conflict checks,
- and a user holds at most one active booking per slot
  (`slot_duplicate_attendee`).

Further triggers enforce rules that must hold even for direct SQL access:

- moving a booking to another resource re-runs the overlap check
  (`booking_resource_no_active_overlap_update`),
- status changes follow BR-17 to BR-19 (`invalid_status_transition`),
- only Cancelled bookings can be deleted (`delete_requires_cancelled`), except
  during a retention run (see Retention below),
- and active bookings must fall inside the resource's `open_time`/`close_time`,
  respect `weekday_open`/`weekend_open`, and target an `is_active` resource
  (`resource_closed`). Cancelled bookings are exempt, and changing only a
  booking's status never re-checks hours.

A booking may hold several resources (for example a room and equipment), so the
database cannot require a resource at insert time. Instead,
`booking_requires_resource` stops the last `booking_resource` row from being
deleted or reassigned to another booking while its booking exists, and the `bookings_without_resource` view
exposes any booking that has none. The service layer must insert a booking and
its resources in one transaction, and tests assert the view stays empty.

Only Staff may book on behalf of a course (`course_booking_requires_staff`;
Managers are read-only, per BR-01). Course bookings are protected from both
sides: a user who has booked on behalf of a course cannot be changed to another
role (`user_has_course_bookings`), and a
course that has bookings cannot be deleted (`bookings.course_id` is
`ON DELETE RESTRICT`), so a course booking never silently becomes a personal one.

Course bookings and proxy bookings:

- a course booking on a session slot takes the whole slot: it needs the slot to
  have no other active booking, and once active it blocks everyone else
  (`slot_full`); cancelling it frees the slot,
- `bookings.user_id` is who made the booking and `booked_for_user_id` is who it
  is for (NULL means the booker themself); only Staff may book for someone
  else (`booked_for_requires_staff`), and a Staff user with such bookings cannot
  change role (`user_has_proxy_bookings`),
- and a slot attendee is the `booked_for_user_id`, falling back to `user_id`, so
  one Staff member can book many students into a slot but no person attends it
  twice.

Calendar and session-slot lifecycle rules:

- `resource_closure` lists closed dates, for every resource (`resource_id` NULL)
  or one resource; bookings on a closed date are rejected with
  `resource_closed`, and `bookings_needing_attention` lists future Booked
  bookings that sit on a closed date or an inactive resource so staff can
  contact the users,
- a session slot cannot be deleted while bookings reference it
  (`bookings.slot_id` is `ON DELETE RESTRICT`),
- changing a slot's date or times moves all of its bookings with it, and the
  whole change is rejected if any attendee's booking would clash or fall
  outside opening hours,
- a slot's resource cannot change once it has bookings (`slot_has_bookings`),
  and `max_attendees` cannot drop below its current attendee count,
- and `booking_export` is the identity-free view for exports (no user, name,
  reason or approver), while `seminar_analytics_masked` lists every course for
  every week in range, so a week with no bookings shows `suppressed` rather
  than a missing row.

Time and connections:

- booking dates and times are naive local campus time, and the stamps
  `created_at`, `updated_at`, `cancelled_at` and `changed_at` also use local
  time (`datetime('now', 'localtime')`), so they agree with the "today" checks;
  the one hour a year repeated by a clock change is accepted,
- and SQLite enforces foreign keys per connection, so always open the database
  with `get_connection()`. `check_foreign_keys()` runs `PRAGMA
  foreign_key_check` and raises on any orphan row; the seed and the migration
  call it, and the app should call it at startup.

Data-quality rules are also enforced in the database:

- seeded demo `users.user_institutional_id` values use `STU`, `STF` or `MGR`
  plus six digits; registered students use their seven-digit Warwick student ID,
  stored uniquely in `users.student_id`, and `user_email` is unique ignoring case,
- `booking_resource.quantity` cannot exceed `resources.capacity`
  (`quantity_exceeds_capacity`), and `resources.capacity` cannot exceed the
  type's `resource_max_capacity` (`capacity_exceeds_type_maximum`),
- `cancelled_at` is filled automatically when a booking becomes Cancelled and
  is rejected on any other status (`cancelled_at_requires_cancelled`),
- and `updated_at` is refreshed whenever a booking's data columns change.

The service layer must still enforce business rules that depend on context,
including:

- slot increments,
- and authorisation rules for approval and cancellation.

## Privacy

Personal or potentially identifying data is held in
`users.user_institutional_id`, `users.user_display_name`, `users.user_email`,
`users.user_phone`, `users.department_id`, and `users.course_id`; bookings link
these attributes through `bookings.user_id` and may contain personal details in
`bookings.booking_reason`. `audit_log.actor_user_id` identifies the user or
staff member who performed an action. Identifiable booking and audit data is
kept for 12 months, then handled by the retention review described below.

Analytics must aggregate without returning institutional IDs, display names,
email addresses, phone numbers, `user_id`, or `actor_user_id`. Department and
course reports must suppress groups with fewer than five bookings as
`"suppressed"`.
`seminar_analytics_masked` applies that rule to `seminar_analytics_report`;
reports shown to users should read the masked view. Weeks are Monday-start
(`week_start`), and `total_booked_minutes` counts non-cancelled bookings only.

## Warwick student registration (schema v5)

Schema v5 adds the `warwick_students` roster table, unique nullable
`users.student_id`, nullable scrypt `users.password_hash`, database-backed
`auth_login_attempts`, and `REGISTER`/`LOGIN_FAILED` audit actions. Migration
`v4_to_v5.sql` preserves existing demo accounts and booking data. Registration
requires a roster entry marked `current`; the roster's department and course
codes resolve to the existing `department` and `course` records. The repository's
default roster is synthetic and must not be used to verify real identities.

## Retention (schema v9)

Schema v9 (`v8_to_v9.sql`) adds `users.is_masked`, `retention_notice` and
`retention_override`, and changes the `bookings_delete_requires_cancelled`
trigger so it allows a delete while `retention_override` holds a row. Only the
retention service sets that row, inside the transaction that deletes, and
clears it before committing. Rules are BR-40 to BR-44 in
`05_business_rules.md`.

- A partial unique index allows one open notice per person. A check constraint
  makes a settled notice carry no `user_id`, so it cannot identify anyone.
- Masking points the booking's booker, attendee and audit actors at new
  `is_masked = 1` users that copy only role, department and course. Their IDs
  are in a reserved `STU9xxxxx` / `STF9xxxxx` / `MGR9xxxxx` range, they have no
  password, and `UserRepository` hides them from user lists and ID lookups.
- Audit rows with no booking are deleted once 12 months old.

## Assumptions

- `Manager` is the stored `user_type` value for the agreed Learning Resources
  Manager role.
- `booking_resource` supports multi-resource bookings and per-resource quantity.
- `slot_id` in `bookings` is nullable to support both slot-backed and ad-hoc
  bookings during transition.
- Audit rows are written in the same transaction as booking changes.
- Differencing across a masked view and a visible total (for example department total minus visible courses) can reveal a suppressed count; complementary suppression is out of scope for this
  prototype.
