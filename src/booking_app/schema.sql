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
    user_institutional_id TEXT NOT NULL UNIQUE,
    user_display_name TEXT NOT NULL,
    user_email TEXT NOT NULL UNIQUE,
    user_phone TEXT,
    user_type TEXT NOT NULL CHECK (user_type IN ('Student', 'Staff', 'Manager')),
    course_id INTEGER,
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
    resource_type_name TEXT NOT NULL UNIQUE
        CHECK (resource_type_name IN (
                'Study Room',
                'Computer Lab',
                'Specialist Equipment',
                'Academic Support Session',
                'Group-work Space'
            )),
    resource_max_capacity INTEGER NOT NULL CHECK (resource_max_capacity > 0)
);

CREATE TABLE resources (
    resource_id INTEGER PRIMARY KEY,
    location_id INTEGER NOT NULL,
    resource_type_id INTEGER NOT NULL,
    department_id INTEGER NOT NULL,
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
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cancelled_at TEXT,
    approved_by INTEGER,
    course_id INTEGER,
    slot_id INTEGER,
    FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_status_id)
        REFERENCES booking_statuses (booking_status_id) ON DELETE RESTRICT,
    FOREIGN KEY (approved_by)
        REFERENCES users (user_id) ON DELETE SET NULL,
    FOREIGN KEY (course_id)
        REFERENCES course (course_id) ON DELETE SET NULL,
    FOREIGN KEY (slot_id)
        REFERENCES session_slot (slot_id) ON DELETE SET NULL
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

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY,
    actor_user_id INTEGER NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('CREATE', 'UPDATE', 'CANCEL', 'DELETE', 'APPROVE')),
    booking_id INTEGER,
    change_summary TEXT,
    changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (actor_user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_id)
        REFERENCES bookings (booking_id) ON DELETE SET NULL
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
CREATE INDEX idx_bookings_date_time_status
    ON bookings (booking_date, start_time, end_time, booking_status_id);
CREATE INDEX idx_booking_resource_resource ON booking_resource (resource_id);
CREATE INDEX idx_booking_resource_resource_booking
    ON booking_resource (resource_id, booking_id);
CREATE INDEX idx_audit_log_booking ON audit_log (booking_id);
CREATE INDEX idx_audit_log_actor_changed ON audit_log (actor_user_id, changed_at);

CREATE TRIGGER bookings_no_active_overlap_insert
BEFORE INSERT ON booking_resource
WHEN (
    SELECT status.booking_status_text
    FROM bookings booking
    JOIN booking_statuses status
        ON status.booking_status_id = booking.booking_status_id
    WHERE booking.booking_id = NEW.booking_id
) <> 'Cancelled'
 AND EXISTS (
    SELECT 1
    FROM bookings new_booking
    JOIN booking_resource existing_booking_resource
        ON existing_booking_resource.resource_id = NEW.resource_id
    JOIN bookings existing_booking
        ON existing_booking.booking_id = existing_booking_resource.booking_id
    JOIN booking_statuses existing_status
        ON existing_status.booking_status_id = existing_booking.booking_status_id
    WHERE new_booking.booking_id = NEW.booking_id
      AND existing_booking.booking_id <> NEW.booking_id
      AND existing_booking.booking_date = new_booking.booking_date
      AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
      AND new_booking.start_time < existing_booking.end_time
      AND new_booking.end_time > existing_booking.start_time
      AND (
            new_booking.slot_id IS NULL
            OR existing_booking.slot_id IS NULL
            OR new_booking.slot_id <> existing_booking.slot_id
      )
 )
BEGIN
    SELECT RAISE(ABORT, 'booking_conflict');
END;

CREATE TRIGGER bookings_no_active_overlap_update
BEFORE UPDATE OF booking_date, start_time, end_time, booking_status_id, slot_id ON bookings
WHEN (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
) <> 'Cancelled'
 AND EXISTS (
    SELECT 1
    FROM booking_resource updated_booking_resource
    JOIN booking_resource existing_booking_resource
        ON existing_booking_resource.resource_id = updated_booking_resource.resource_id
    JOIN bookings existing_booking
        ON existing_booking.booking_id = existing_booking_resource.booking_id
    JOIN booking_statuses existing_status
        ON existing_status.booking_status_id = existing_booking.booking_status_id
    WHERE updated_booking_resource.booking_id = NEW.booking_id
      AND existing_booking.booking_id <> NEW.booking_id
      AND existing_booking.booking_date = NEW.booking_date
      AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
      AND NEW.start_time < existing_booking.end_time
      AND NEW.end_time > existing_booking.start_time
      AND (
            NEW.slot_id IS NULL
            OR existing_booking.slot_id IS NULL
            OR NEW.slot_id <> existing_booking.slot_id
      )
 )
BEGIN
    SELECT RAISE(ABORT, 'booking_conflict');
END;

CREATE TRIGGER bookings_slot_alignment_insert
BEFORE INSERT ON bookings
WHEN NEW.slot_id IS NOT NULL
 AND NOT EXISTS (
    SELECT 1
    FROM session_slot slot
    WHERE slot.slot_id = NEW.slot_id
      AND slot.session_date = NEW.booking_date
      AND slot.start_time = NEW.start_time
      AND slot.end_time = NEW.end_time
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_mismatch');
END;

CREATE TRIGGER bookings_slot_alignment_update
BEFORE UPDATE OF slot_id, booking_date, start_time, end_time ON bookings
WHEN NEW.slot_id IS NOT NULL
 AND NOT EXISTS (
    SELECT 1
    FROM session_slot slot
    WHERE slot.slot_id = NEW.slot_id
      AND slot.session_date = NEW.booking_date
      AND slot.start_time = NEW.start_time
      AND slot.end_time = NEW.end_time
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_mismatch');
END;

CREATE TRIGGER booking_resource_slot_resource_insert
BEFORE INSERT ON booking_resource
WHEN EXISTS (
    SELECT 1
    FROM bookings booking
    JOIN session_slot slot ON slot.slot_id = booking.slot_id
    WHERE booking.booking_id = NEW.booking_id
      AND slot.resource_id <> NEW.resource_id
)
BEGIN
    SELECT RAISE(ABORT, 'slot_mismatch');
END;

CREATE TRIGGER booking_resource_slot_resource_update
BEFORE UPDATE OF booking_id, resource_id ON booking_resource
WHEN EXISTS (
    SELECT 1
    FROM bookings booking
    JOIN session_slot slot ON slot.slot_id = booking.slot_id
    WHERE booking.booking_id = NEW.booking_id
      AND slot.resource_id <> NEW.resource_id
)
BEGIN
    SELECT RAISE(ABORT, 'slot_mismatch');
END;

CREATE TRIGGER bookings_slot_capacity_insert
BEFORE INSERT ON bookings
WHEN NEW.slot_id IS NOT NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) <> 'Cancelled'
 AND (
    SELECT COUNT(*)
    FROM bookings existing_booking
    JOIN booking_statuses existing_status
        ON existing_status.booking_status_id = existing_booking.booking_status_id
    WHERE existing_booking.slot_id = NEW.slot_id
      AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
 ) >= COALESCE(
    (SELECT max_attendees FROM session_slot WHERE slot_id = NEW.slot_id),
    0
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_full');
END;

CREATE TRIGGER bookings_slot_capacity_update
BEFORE UPDATE OF slot_id, booking_status_id ON bookings
WHEN NEW.slot_id IS NOT NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) <> 'Cancelled'
 AND (
    SELECT COUNT(*)
    FROM bookings existing_booking
    JOIN booking_statuses existing_status
        ON existing_status.booking_status_id = existing_booking.booking_status_id
    WHERE existing_booking.slot_id = NEW.slot_id
      AND existing_booking.booking_id <> NEW.booking_id
      AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
 ) >= COALESCE(
    (SELECT max_attendees FROM session_slot WHERE slot_id = NEW.slot_id),
    0
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_full');
END;

CREATE TRIGGER bookings_slot_duplicate_attendee_insert
BEFORE INSERT ON bookings
WHEN NEW.slot_id IS NOT NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) <> 'Cancelled'
 AND EXISTS (
    SELECT 1
    FROM bookings existing_booking
    JOIN booking_statuses existing_status
        ON existing_status.booking_status_id = existing_booking.booking_status_id
    WHERE existing_booking.slot_id = NEW.slot_id
      AND existing_booking.user_id = NEW.user_id
      AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_duplicate_attendee');
END;

CREATE TRIGGER bookings_slot_duplicate_attendee_update
BEFORE UPDATE OF user_id, slot_id, booking_status_id ON bookings
WHEN NEW.slot_id IS NOT NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) <> 'Cancelled'
 AND EXISTS (
    SELECT 1
    FROM bookings existing_booking
    JOIN booking_statuses existing_status
        ON existing_status.booking_status_id = existing_booking.booking_status_id
    WHERE existing_booking.slot_id = NEW.slot_id
      AND existing_booking.user_id = NEW.user_id
      AND existing_booking.booking_id <> NEW.booking_id
      AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_duplicate_attendee');
END;

CREATE TRIGGER bookings_course_booking_requires_staff_or_manager_insert
BEFORE INSERT ON bookings
WHEN NEW.course_id IS NOT NULL
 AND COALESCE(
        (SELECT user_type FROM users WHERE user_id = NEW.user_id),
        ''
    ) NOT IN ('Staff', 'Manager')
BEGIN
    SELECT RAISE(ABORT, 'course_booking_requires_staff_or_manager');
END;

CREATE TRIGGER bookings_course_booking_requires_staff_or_manager_update
BEFORE UPDATE OF user_id, course_id ON bookings
WHEN NEW.course_id IS NOT NULL
 AND COALESCE(
        (SELECT user_type FROM users WHERE user_id = NEW.user_id),
        ''
    ) NOT IN ('Staff', 'Manager')
BEGIN
    SELECT RAISE(ABORT, 'course_booking_requires_staff_or_manager');
END;

CREATE VIEW booking_report AS
SELECT
    b.booking_id,
    b.booking_date,
    b.start_time,
    b.end_time,
    s.booking_status_text,
    b.user_id,
    u.user_display_name AS booked_by_name,
    u.user_type AS booked_by_type,
    b.course_id,
    c.course_name AS booked_for_course,
    CASE
        WHEN b.course_id IS NULL THEN 'Personal'
        ELSE 'Course'
    END AS booking_scope,
    b.slot_id
FROM bookings b
JOIN users u ON u.user_id = b.user_id
JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
LEFT JOIN course c ON c.course_id = b.course_id;

CREATE VIEW seminar_analytics_report AS
SELECT
    c.course_id,
    c.course_name,
    d.department_name,
    strftime('%Y-%W', b.booking_date) AS year_week,
    COUNT(*) AS total_bookings,
    SUM(CASE WHEN s.booking_status_text = 'Booked' THEN 1 ELSE 0 END) AS booked_count,
    SUM(CASE WHEN s.booking_status_text = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled_count,
    SUM(CASE WHEN s.booking_status_text = 'Attended' THEN 1 ELSE 0 END) AS attended_count,
    SUM(CASE WHEN s.booking_status_text = 'No-show' THEN 1 ELSE 0 END) AS no_show_count,
    SUM(
        (CAST(substr(b.end_time, 1, 2) AS INTEGER) * 60 + CAST(substr(b.end_time, 4, 2) AS INTEGER))
        - (CAST(substr(b.start_time, 1, 2) AS INTEGER) * 60 + CAST(substr(b.start_time, 4, 2) AS INTEGER))
    ) AS total_booked_minutes,
    SUM(CASE WHEN b.slot_id IS NOT NULL THEN 1 ELSE 0 END) AS slot_linked_count,
    COUNT(DISTINCT br.resource_id) AS distinct_resource_count
FROM bookings b
JOIN course c ON c.course_id = b.course_id
JOIN department d ON d.department_id = c.department_id
JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
LEFT JOIN booking_resource br ON br.booking_id = b.booking_id
GROUP BY
    c.course_id,
    c.course_name,
    d.department_name,
    strftime('%Y-%W', b.booking_date);

PRAGMA user_version = 3;
