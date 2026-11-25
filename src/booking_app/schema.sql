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
