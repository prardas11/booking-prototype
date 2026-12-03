# Database Design (Current)

This document reflects the current SQLite schema used by the running prototype.
The source of truth is `src/repositories/schema.sql`.

## Schema version and migration state

- Current schema version: `PRAGMA user_version = 9`.
- Migration orchestrator: `src/repositories/database.py` (`Database.migrate`).
- Supported upgrade path in `src/repositories/migrations/`:
  - `v1_to_v3.sql`
  - `v4_to_v5.sql`
  - `v5_to_v6.sql`
  - `v6_to_v7.sql`
  - `v7_to_v8.sql`
  - `v8_to_v9.sql`

Version 9 adds retention tables and special-resource access requests. For v8
upgrades, migration also backfills unique six-digit `booking_code` values.

## Entity relationship diagram (detailed)

```mermaid
erDiagram
    DEPARTMENT ||--o{ COURSE : "has"
    DEPARTMENT ||--o{ USERS : "belongs to"
    DEPARTMENT |o--o{ RESOURCES : "owns (nullable)"
    DEPARTMENT ||--o{ SPECIAL_RESOURCE_ACCESS : "grants access for"
    DEPARTMENT ||--o{ SPECIAL_RESOURCE_ACCESS_REQUESTS : "requested access for"
    DEPARTMENT ||--o{ WARWICK_STUDENTS : "roster department"
    DEPARTMENT ||--o{ WARWICK_PEOPLE : "directory department"

    COURSE |o--o{ USERS : "enrols (nullable)"
    COURSE |o--o{ BOOKINGS : "course booking (nullable)"
    COURSE ||--o{ WARWICK_STUDENTS : "roster course"
    COURSE |o--o{ WARWICK_PEOPLE : "directory course (nullable)"

    WARWICK_PEOPLE |o--o| USERS : "registered as"
    USERS ||--o{ SPECIAL_RESOURCE_ACCESS : "listed for department"
    USERS ||--o{ SPECIAL_RESOURCE_ACCESS_REQUESTS : "requests access"
    USERS |o--o{ SPECIAL_RESOURCE_ACCESS_REQUESTS : "reviews request"
    USERS ||--o{ BOOKINGS : "makes (user_id)"
    USERS |o--o{ BOOKINGS : "booked for (booked_for_user_id)"
    USERS |o--o{ BOOKINGS : "approves (approved_by)"
    USERS |o--o{ AUDIT_LOG : "acts (actor_user_id)"

    LOCATIONS ||--o{ RESOURCES : "houses"
    RESOURCE_TYPE ||--o{ RESOURCES : "classifies"
    RESOURCES ||--o{ SESSION_SLOT : "offers"
    RESOURCES |o--o{ RESOURCE_CLOSURE : "closed (NULL = all resources)"
    RESOURCES ||--o{ BOOKING_RESOURCE : "booked as"

    SESSION_SLOT |o--o{ BOOKINGS : "session place (nullable)"
    BOOKINGS ||--o{ BOOKING_RESOURCE : "covers"
    BOOKING_STATUSES ||--o{ BOOKINGS : "status"
    BOOKINGS |o--o{ AUDIT_LOG : "records (nullable)"

    USERS {
        INTEGER user_id PK
        INTEGER department_id FK
        TEXT user_institutional_id UK "seeded demo ID or 7-digit Warwick ID"
        TEXT user_display_name
        TEXT user_email UK "case-insensitive"
        TEXT user_phone "nullable"
        TEXT user_type "Student, Staff or Manager"
        INTEGER course_id FK "nullable"
        TEXT warwick_person_id FK "nullable"
        TEXT student_id UK "nullable"
        TEXT password_hash "nullable for demo accounts"
        INTEGER is_masked "0 or 1"
    }

    WARWICK_PEOPLE {
        TEXT institutional_id PK "7-digit"
        TEXT email UK
        TEXT first_name
        TEXT last_name
        TEXT role "Student, Staff, Manager"
        TEXT department_code
        TEXT course_code "nullable"
        INTEGER active "0 or 1"
        INTEGER department_id FK
        INTEGER course_id FK "nullable"
    }

    WARWICK_STUDENTS {
        TEXT student_id PK "7-digit"
        TEXT email UK
        TEXT first_name
        TEXT last_name
        TEXT department_code
        TEXT course_code
        INTEGER year_of_study
        TEXT enrolment_status
        INTEGER department_id FK
        INTEGER course_id FK
    }

    AUTH_LOGIN_ATTEMPTS {
        TEXT institutional_id PK
        INTEGER failed_attempts
        TEXT locked_until "nullable"
    }

    LOCATIONS {
        INTEGER location_id PK
        TEXT location_name
        TEXT location_type
        INTEGER floor "nullable"
        TEXT room_num "nullable"
        INTEGER step_free_access "0 or 1"
    }

    RESOURCE_TYPE {
        INTEGER resource_type_id PK
        TEXT resource_type_name UK "five allowed types"
        INTEGER resource_max_capacity
    }

    RESOURCES {
        INTEGER resource_id PK
        INTEGER location_id FK
        INTEGER resource_type_id FK
        INTEGER department_id FK "nullable"
        TEXT name
        INTEGER is_active "0 or 1"
        INTEGER capacity
        INTEGER weekday_open "0 or 1"
        INTEGER weekend_open "0 or 1"
        TEXT open_time "HH:MM"
        TEXT close_time "HH:MM"
    }

    SESSION_SLOT {
        INTEGER slot_id PK
        INTEGER resource_id FK
        TEXT session_date "YYYY-MM-DD"
        TEXT start_time "HH:MM"
        TEXT end_time "HH:MM"
        INTEGER max_attendees
    }

    RESOURCE_CLOSURE {
        INTEGER closure_id PK
        TEXT closure_date "YYYY-MM-DD"
        INTEGER resource_id FK "nullable"
        TEXT reason "nullable"
    }

    BOOKING_STATUSES {
        INTEGER booking_status_id PK
        TEXT booking_status_text UK "Booked, Cancelled, Attended, No-show"
    }

    BOOKINGS {
        INTEGER booking_id PK
        INTEGER user_id FK
        INTEGER booked_for_user_id FK "nullable"
        INTEGER booking_status_id FK
        INTEGER slot_id FK "nullable"
        INTEGER approved_by FK "nullable"
        INTEGER course_id FK "nullable"
        TEXT booking_date "YYYY-MM-DD"
        TEXT start_time "HH:MM"
        TEXT end_time "HH:MM"
        TEXT booking_reason
        TEXT booking_notes "nullable"
        TEXT booking_code UK "6 digits"
        TEXT created_at
        TEXT updated_at
        TEXT cancelled_at "nullable"
    }

    BOOKING_RESOURCE {
        INTEGER booking_id PK, FK
        INTEGER resource_id PK, FK
        INTEGER quantity
    }

    SPECIAL_RESOURCE_ACCESS {
        INTEGER department_id PK, FK
        INTEGER user_id PK, FK
    }

    SPECIAL_RESOURCE_ACCESS_REQUESTS {
        INTEGER request_id PK
        INTEGER department_id FK
        INTEGER user_id FK
        TEXT status "Pending, Approved, Denied"
        TEXT requested_at
        INTEGER reviewed_by FK "nullable"
        TEXT reviewed_at "nullable"
    }

    AUDIT_LOG {
        INTEGER audit_id PK
        INTEGER actor_user_id FK "nullable"
        INTEGER booking_id FK "nullable"
        TEXT action
        TEXT summary
        TEXT created_at
    }

    RETENTION_NOTICE {
        INTEGER notice_id PK
        INTEGER user_id FK "nullable"
        TEXT user_institutional_id
        TEXT user_display_name
        TEXT user_email
        TEXT first_due_at
        TEXT last_notified_at
        TEXT response "Pending, Keep, Delete"
        TEXT response_received_at "nullable"
        TEXT settled_at "nullable"
    }

    RETENTION_OVERRIDE {
        INTEGER id PK "single-row flag"
        INTEGER enabled "0 or 1"
        TEXT updated_at
    }
```

## Table purpose summary

| Table | Domain | Purpose |
|---|---|---|
| `department`, `course` | Reference | Controlled taxonomy for people and reporting groups |
| `users` | Identity | Demo/registered users, role, course/department and masking state |
| `warwick_people` | Registration directory | Trusted source for registration validation and role assignment |
| `warwick_students` | Fixture compatibility | Legacy synthetic student fixture support |
| `auth_login_attempts` | Security | Failed-login counts and temporary lockout |
| `locations`, `resource_type`, `resources` | Inventory | Resource catalog, capacity and opening windows |
| `session_slot` | Timetabling | Seat-limited sessions per resource/date/time |
| `resource_closure` | Availability | Date/resource closures (global if `resource_id` is `NULL`) |
| `booking_statuses`, `bookings`, `booking_resource` | Transactions | Booking lifecycle and resource linkage |
| `special_resource_access` | Access control | Per-student permission rows for special departments |
| `special_resource_access_requests` | Access workflow | Pending/approved/denied access request process |
| `audit_log` | Governance | Immutable action history for booking operations |
| `retention_notice`, `retention_override` | Retention | Notice workflow + controlled override for retention deletions |

## Key integrity rules

### Constraints (`CHECK`, `UNIQUE`, `FK`)

- `users.user_type` must be `Student`, `Staff`, or `Manager`.
- Role-dependent institutional-ID formats are enforced in the schema.
- `resource_type.resource_type_name` is limited to five allowed types.
- Date/time text fields use strict format checks (`YYYY-MM-DD`, `HH:MM`).
- Foreign keys are enforced for all app connections.

### Trigger-backed rules

- Active-booking overlap prevention on insert/update.
- Slot alignment and slot/resource consistency.
- Session capacity and duplicate attendee prevention.
- Course/proxy booking restrictions to staff-managed actions.
- Booking status transition guardrails and `cancelled_at` consistency.
- Delete restriction to Cancelled bookings (except retention override path).
- Open-hours and closure constraints.
- Resource capacity bounds and booking quantity bounds.
- `special_resource_access` limited to `Student` users.

## Reporting and support views

The schema defines these views:

- `booking_report`
- `seminar_analytics_report`
- `seminar_analytics_masked`
- `booking_export`
- `bookings_needing_attention`
- `bookings_without_resource`

`seminar_analytics_masked` suppresses low-volume groups (`< 5`) for privacy-safe
reporting.

## Runtime notes

- Connections are created via `Database.connect()` with `PRAGMA foreign_keys = ON`.
- Repository writes use `Database.write_transaction()` (`BEGIN IMMEDIATE`) to
  serialise writes and rollback reliably on errors.
- `SetupService.ensure_database()` loops migrations until schema is current.
- Any future schema change should update both `schema.sql` and the migration
  chain, plus repository-level tests.

## Current SQLite schema excerpt (v9)

This excerpt is intentionally short and should mirror the live definitions in
`src/repositories/schema.sql` (current `PRAGMA user_version = 9`).

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE special_resource_access_requests (
    request_id INTEGER PRIMARY KEY,
    department_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Approved', 'Denied')),
    requested_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    reviewed_by INTEGER,
    reviewed_at TEXT,
    CHECK (
        (status = 'Pending' AND reviewed_by IS NULL AND reviewed_at IS NULL)
        OR
        (status IN ('Approved', 'Denied') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
    ),
    FOREIGN KEY (department_id)
        REFERENCES department (department_id) ON DELETE RESTRICT,
    FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (reviewed_by)
        REFERENCES users (user_id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX idx_special_access_requests_one_pending
    ON special_resource_access_requests (department_id, user_id)
    WHERE status = 'Pending';

CREATE TABLE retention_notice (
    notice_id INTEGER PRIMARY KEY,
    user_id INTEGER,
    cutoff_date TEXT NOT NULL CHECK (cutoff_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    notified_on TEXT NOT NULL CHECK (notified_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    response TEXT CHECK (response IN ('Agree', 'Opt out')),
    responded_on TEXT,
    outcome TEXT CHECK (outcome IN ('Deleted', 'Masked')),
    processed_on TEXT,
    bookings_affected INTEGER,
    CHECK (
        (outcome IS NULL AND user_id IS NOT NULL AND processed_on IS NULL)
        OR (outcome IS NOT NULL AND user_id IS NULL AND processed_on IS NOT NULL)
    ),
    FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX idx_retention_notice_open_user
    ON retention_notice (user_id) WHERE outcome IS NULL;

CREATE TABLE retention_override (
    flag INTEGER PRIMARY KEY CHECK (flag = 1)
);

CREATE VIEW booking_export AS
SELECT
    b.booking_id,
    b.booking_date,
    b.start_time,
    b.end_time,
    s.booking_status_text,
    CASE WHEN b.course_id IS NULL THEN 'Personal' ELSE 'Course' END AS booking_scope,
    b.slot_id,
    (
        SELECT GROUP_CONCAT(r.name, ', ')
        FROM booking_resource br
        JOIN resources r ON r.resource_id = br.resource_id
        WHERE br.booking_id = b.booking_id
    ) AS resource_names
FROM bookings b
JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id;

PRAGMA user_version = 9;
```

When schema changes are made, update this excerpt in the same PR as
`src/repositories/schema.sql` and migration scripts.
