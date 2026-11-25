# Database Design

The schema is for the `booking_app` package's SQLite data layer, consistent
with [the architecture](./02_architecture.md). It uses reference tables for
departments, courses, resource types, and booking statuses; `users`, `resources`,
`bookings`, and `audit_log` reference those records by key. Reference tables
should be seeded with the agreed resource types and statuses before bookings
are inserted.

## Entity relationship diagram

```mermaid
erDiagram
    DEPARTMENTS ||--o{ COURSES : contains
    DEPARTMENTS ||--o{ USERS : associates
    COURSES o|--o{ USERS : enrols
    RESOURCE_TYPES ||--o{ RESOURCES : classifies
    USERS ||--o{ BOOKINGS : makes
    RESOURCES ||--o{ BOOKINGS : receives
    BOOKING_STATUSES ||--o{ BOOKINGS : describes
    USERS ||--o{ AUDIT_LOG : performs
    BOOKINGS o|--o{ AUDIT_LOG : records

    DEPARTMENTS {
        INTEGER id PK
        TEXT name UK
    }
    COURSES {
        INTEGER id PK
        TEXT code UK
        TEXT name
        INTEGER department_id FK
    }
    USERS {
        INTEGER id PK
        TEXT user_type
        TEXT institutional_id UK
        TEXT display_name
        INTEGER department_id FK
        INTEGER course_id FK "nullable"
    }
    RESOURCE_TYPES {
        INTEGER id PK
        TEXT name UK
    }
    RESOURCES {
        INTEGER id PK
        TEXT name
        INTEGER resource_type_id FK
        INTEGER capacity
        INTEGER is_active
    }
    BOOKING_STATUSES {
        INTEGER id PK
        TEXT name UK
    }
    BOOKINGS {
        INTEGER id PK
        INTEGER user_id FK
        INTEGER resource_id FK
        TEXT booking_date
        TEXT start_time
        TEXT end_time
        INTEGER status_id FK
        TEXT reason
        TEXT created_at
        TEXT updated_at
        TEXT cancelled_at
    }
    AUDIT_LOG {
        INTEGER id PK
        INTEGER actor_user_id FK
        TEXT action
        INTEGER booking_id FK "nullable after booking deletion"
        TEXT created_at
    }
```

`user_type` is constrained to `Student`, `Staff`, or `Manager`; `Manager` is
the database value for the agreed Learning Resources Manager role. A composite
foreign key ensures a user's optional course belongs to their stated
department. This avoids storing a course/department pairing that contradicts
the course's own department.

## SQLite schema and indexes

Dates and times are stored as zero-padded `YYYY-MM-DD` and `HH:MM` text, so
valid values sort chronologically as text while remaining straightforward to
read and handle with Python's standard library.

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE departments (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE courses (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    department_id INTEGER NOT NULL,
    UNIQUE (id, department_id),
    FOREIGN KEY (department_id) REFERENCES departments (id) ON DELETE RESTRICT
);

CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    user_type TEXT NOT NULL
        CHECK (user_type IN ('Student', 'Staff', 'Manager')),
    institutional_id TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    department_id INTEGER NOT NULL,
    course_id INTEGER,
    FOREIGN KEY (department_id) REFERENCES departments (id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id, department_id)
        REFERENCES courses (id, department_id) ON DELETE RESTRICT
);

CREATE TABLE resource_types (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
        CHECK (name IN (
            'Study Room',
            'Computer Lab',
            'Specialist Equipment',
            'Academic Support Session',
            'Group-work Space'
        ))
);

CREATE TABLE resources (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    resource_type_id INTEGER NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (name, resource_type_id),
    FOREIGN KEY (resource_type_id)
        REFERENCES resource_types (id) ON DELETE RESTRICT
);

CREATE TABLE booking_statuses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
        CHECK (name IN ('Booked', 'Cancelled', 'Attended', 'No-show'))
);

CREATE TABLE bookings (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    resource_id INTEGER NOT NULL,
    booking_date TEXT NOT NULL
        CHECK (
            booking_date GLOB
                '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
            AND date(booking_date) IS NOT NULL
            AND strftime('%Y-%m-%d', booking_date) = booking_date
        ),
    start_time TEXT NOT NULL
        CHECK (
            start_time GLOB '[0-2][0-9]:[0-5][0-9]'
            AND substr(start_time, 1, 2) BETWEEN '00' AND '23'
        ),
    end_time TEXT NOT NULL
        CHECK (
            end_time GLOB '[0-2][0-9]:[0-5][0-9]'
            AND substr(end_time, 1, 2) BETWEEN '00' AND '23'
            AND end_time > start_time
        ),
    status_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cancelled_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY (resource_id) REFERENCES resources (id) ON DELETE RESTRICT,
    FOREIGN KEY (status_id) REFERENCES booking_statuses (id) ON DELETE RESTRICT
);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY,
    actor_user_id INTEGER NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('CREATE', 'UPDATE', 'CANCEL', 'DELETE')),
    booking_id INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (actor_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_id) REFERENCES bookings (id) ON DELETE SET NULL
);

CREATE INDEX idx_bookings_resource_date_start
    ON bookings (resource_id, booking_date, start_time, end_time, status_id);
CREATE INDEX idx_bookings_date_start
    ON bookings (booking_date, start_time);
CREATE INDEX idx_bookings_status
    ON bookings (status_id);
CREATE INDEX idx_users_department ON users (department_id);
CREATE INDEX idx_users_course ON users (course_id);
CREATE INDEX idx_courses_department ON courses (department_id);
CREATE INDEX idx_audit_log_booking ON audit_log (booking_id);
CREATE INDEX idx_audit_log_actor_created ON audit_log (actor_user_id, created_at);

CREATE TRIGGER bookings_no_active_overlap_insert
BEFORE INSERT ON bookings
WHEN (SELECT name FROM booking_statuses WHERE id = NEW.status_id) <> 'Cancelled'
 AND EXISTS (
    SELECT 1
    FROM bookings AS existing
    JOIN booking_statuses AS existing_status
        ON existing_status.id = existing.status_id
    WHERE existing.resource_id = NEW.resource_id
      AND existing.booking_date = NEW.booking_date
      AND existing_status.name IN ('Booked', 'Attended', 'No-show')
      AND NEW.start_time < existing.end_time
      AND NEW.end_time > existing.start_time
 )
BEGIN
    SELECT RAISE(ABORT, 'booking_conflict');
END;

CREATE TRIGGER bookings_no_active_overlap_update
BEFORE UPDATE OF resource_id, booking_date, start_time, end_time, status_id
ON bookings
WHEN (SELECT name FROM booking_statuses WHERE id = NEW.status_id) <> 'Cancelled'
 AND EXISTS (
    SELECT 1
    FROM bookings AS existing
    JOIN booking_statuses AS existing_status
        ON existing_status.id = existing.status_id
    WHERE existing.id <> OLD.id
      AND existing.resource_id = NEW.resource_id
      AND existing.booking_date = NEW.booking_date
      AND existing_status.name IN ('Booked', 'Attended', 'No-show')
      AND NEW.start_time < existing.end_time
      AND NEW.end_time > existing.start_time
 )
BEGIN
    SELECT RAISE(ABORT, 'booking_conflict');
END;
```

The audit log keeps the actor and action; `booking_id` becomes `NULL` when a
booking is deleted so the deletion event remains. Audit rows should be written
by the service in the same transaction as the corresponding booking change.

## Conflict prevention and validation

The insert and update triggers enforce the overlap rule inside SQLite for
concurrent writes: active statuses are Booked, Attended, and No-show, and
adjacent intervals are allowed by the strict `<`/`>` comparisons; Cancelled
bookings are excluded. This rule cannot be expressed as a simple `UNIQUE`
constraint because a conflict depends on intersecting time ranges between
multiple rows, rather than equality of a fixed set of columns.

The service layer must also check conflicts to provide a clear validation
message and enforce user permissions. It owns configurable opening hours and
30-minute slot rules (which should not be hard-coded into a general-purpose
database schema), as well as ownership and role checks. SQLite checks the
date/time text shape and ordering, but the service must ensure times fall
within the configured opening window and on valid slot boundaries.

## Privacy

Personal or potentially identifying data is held in `users.institutional_id`,
`users.display_name`, `users.department_id`, and `users.course_id`; bookings
link these attributes through `bookings.user_id` and may contain personal
details in `bookings.reason`. `audit_log.actor_user_id` identifies the staff
or user who performed an action. Access to these columns belongs in the
authorised booking/audit workflows, not analytics or exports.

Analytics must aggregate without returning `institutional_id`, display names,
`user_id`, or `actor_user_id`. Department and course reports must suppress
groups with fewer than five bookings as `"suppressed"` rather than returning
zero. This is applied by the analytics/report layer, in line with the
architecture, rather than by a schema constraint.

## Assumptions

- `Manager` is the stored `user_type` value for the agreed Learning Resources
  Manager role because the required table definition specifies `Manager`.
- `departments.name` and `courses.code` identify unique reference records;
  resources are uniquely named within a resource type.
- The database enforces overlap prevention and basic date/time formatting, but
  the service enforces configurable opening hours, slot increments,
  permissions, and privacy-safe analytics.
