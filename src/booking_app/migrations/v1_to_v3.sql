PRAGMA foreign_keys = OFF;
BEGIN TRANSACTION;

DROP TRIGGER IF EXISTS bookings_no_active_overlap_insert;
DROP TRIGGER IF EXISTS bookings_no_active_overlap_update;
DROP TRIGGER IF EXISTS bookings_course_booking_requires_staff_insert;
DROP TRIGGER IF EXISTS bookings_course_booking_requires_staff_update;

CREATE TABLE department_new (
    department_id INTEGER PRIMARY KEY,
    department_name TEXT NOT NULL UNIQUE
);

INSERT INTO department_new (department_id, department_name)
SELECT id, name
FROM departments;

INSERT INTO department_new (department_name)
SELECT 'Legacy Department'
WHERE NOT EXISTS (SELECT 1 FROM department_new);

CREATE TABLE course_new (
    course_id INTEGER PRIMARY KEY,
    course_name TEXT NOT NULL,
    department_id INTEGER NOT NULL,
    FOREIGN KEY (department_id)
        REFERENCES department_new (department_id) ON DELETE RESTRICT
);

INSERT INTO course_new (course_id, course_name, department_id)
SELECT id, name, department_id
FROM courses;

CREATE TABLE users_new (
    user_id INTEGER PRIMARY KEY,
    department_id INTEGER NOT NULL,
    user_institutional_id TEXT NOT NULL UNIQUE CHECK (
        (user_type = 'Student' AND user_institutional_id GLOB 'STU[0-9][0-9][0-9][0-9][0-9][0-9]')
        OR (user_type = 'Staff' AND user_institutional_id GLOB 'STF[0-9][0-9][0-9][0-9][0-9][0-9]')
        OR (user_type = 'Manager' AND user_institutional_id GLOB 'MGR[0-9][0-9][0-9][0-9][0-9][0-9]')
    ),
    user_display_name TEXT NOT NULL,
    user_email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    user_phone TEXT,
    user_type TEXT NOT NULL CHECK (user_type IN ('Student', 'Staff', 'Manager')),
    course_id INTEGER,
    FOREIGN KEY (department_id)
        REFERENCES department_new (department_id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id)
        REFERENCES course_new (course_id) ON DELETE RESTRICT
);

INSERT INTO users_new (
    user_id,
    department_id,
    user_institutional_id,
    user_display_name,
    user_email,
    user_phone,
    user_type,
    course_id
)
SELECT
    id,
    department_id,
    institutional_id,
    display_name,
    'legacy_' || lower(institutional_id) || '@example.invalid',
    NULL,
    user_type,
    course_id
FROM users;

CREATE TABLE locations_new (
    location_id INTEGER PRIMARY KEY,
    location_name TEXT NOT NULL,
    location_type TEXT NOT NULL,
    floor INTEGER,
    room_num TEXT,
    step_free_access INTEGER NOT NULL DEFAULT 0 CHECK (step_free_access IN (0, 1))
);

INSERT INTO locations_new (
    location_id,
    location_name,
    location_type,
    floor,
    room_num,
    step_free_access
)
SELECT
    id,
    'Legacy Location',
    'Room',
    1,
    'LEG-' || printf('%04d', id),
    1
FROM resources;

CREATE TABLE resource_type_new (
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

INSERT INTO resource_type_new (
    resource_type_id,
    resource_type_name,
    resource_max_capacity
)
SELECT
    rt.id,
    rt.name,
    COALESCE(
        (SELECT MAX(r.capacity) FROM resources r WHERE r.resource_type_id = rt.id),
        1
    )
FROM resource_types rt;

CREATE TABLE resources_new (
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
        REFERENCES locations_new (location_id) ON DELETE RESTRICT,
    FOREIGN KEY (resource_type_id)
        REFERENCES resource_type_new (resource_type_id) ON DELETE RESTRICT,
    FOREIGN KEY (department_id)
        REFERENCES department_new (department_id) ON DELETE RESTRICT
);

INSERT INTO resources_new (
    resource_id,
    location_id,
    resource_type_id,
    department_id,
    name,
    is_active,
    capacity,
    weekday_open,
    weekend_open,
    open_time,
    close_time
)
SELECT
    id,
    id,
    resource_type_id,
    COALESCE((SELECT MIN(department_id) FROM department_new), 1),
    name,
    is_active,
    capacity,
    1,
    0,
    '09:00',
    '18:00'
FROM resources;

CREATE TABLE session_slot_new (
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
        REFERENCES resources_new (resource_id) ON DELETE RESTRICT
);

CREATE TABLE resource_closure (
    closure_id INTEGER PRIMARY KEY,
    closure_date TEXT NOT NULL CHECK (
        closure_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        AND date(closure_date) IS NOT NULL
        AND strftime('%Y-%m-%d', closure_date) = closure_date
    ),
    resource_id INTEGER,
    reason TEXT,
    UNIQUE (closure_date, resource_id),
    FOREIGN KEY (resource_id)
        REFERENCES resources_new (resource_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX idx_resource_closure_all_resources
    ON resource_closure (closure_date)
    WHERE resource_id IS NULL;

CREATE TABLE booking_statuses_new (
    booking_status_id INTEGER PRIMARY KEY,
    booking_status_text TEXT NOT NULL UNIQUE
        CHECK (booking_status_text IN ('Booked', 'Cancelled', 'Attended', 'No-show'))
);

INSERT INTO booking_statuses_new (booking_status_id, booking_status_text)
SELECT id, name
FROM booking_statuses;

CREATE TABLE bookings_new (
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
        REFERENCES users_new (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_status_id)
        REFERENCES booking_statuses_new (booking_status_id) ON DELETE RESTRICT,
    FOREIGN KEY (approved_by)
        REFERENCES users_new (user_id) ON DELETE SET NULL,
    FOREIGN KEY (booked_for_user_id)
        REFERENCES users_new (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id)
        REFERENCES course_new (course_id) ON DELETE RESTRICT,
    FOREIGN KEY (slot_id)
        REFERENCES session_slot_new (slot_id) ON DELETE RESTRICT
);

INSERT INTO bookings_new (
    booking_id,
    user_id,
    booking_date,
    start_time,
    end_time,
    booking_status_id,
    booking_reason,
    created_at,
    updated_at,
    cancelled_at,
    approved_by,
    course_id,
    slot_id
)
SELECT
    old.booking_id,
    old.user_id,
    old.booking_date,
    old.start_time,
    old.end_time,
    old.status_id,
    old.reason,
    old.created_at,
    old.updated_at,
    old.cancelled_at,
    old.approved_by,
    old.course_id,
    old.slot_id
FROM (
    SELECT
        id AS booking_id,
        user_id,
        booking_date,
        start_time,
        end_time,
        status_id,
        reason,
        created_at,
        updated_at,
        cancelled_at,
        approved_by,
        course_id,
        slot_id
    FROM bookings
) old;

CREATE TABLE booking_resource_new (
    booking_id INTEGER NOT NULL,
    resource_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (booking_id, resource_id),
    FOREIGN KEY (booking_id)
        REFERENCES bookings_new (booking_id) ON DELETE CASCADE,
    FOREIGN KEY (resource_id)
        REFERENCES resources_new (resource_id) ON DELETE RESTRICT
);

INSERT INTO booking_resource_new (booking_id, resource_id, quantity)
SELECT id, resource_id, 1
FROM bookings;

CREATE TABLE audit_log_new (
    id INTEGER PRIMARY KEY,
    actor_user_id INTEGER NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('CREATE', 'UPDATE', 'CANCEL', 'DELETE', 'APPROVE')),
    booking_id INTEGER,
    change_summary TEXT,
    changed_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (actor_user_id)
        REFERENCES users_new (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_id)
        REFERENCES bookings_new (booking_id) ON DELETE SET NULL
);

INSERT INTO audit_log_new (id, actor_user_id, action, booking_id, change_summary, changed_at)
SELECT id, actor_user_id, action, booking_id, NULL, created_at
FROM audit_log;

DROP TABLE audit_log;
DROP TABLE bookings;
DROP TABLE booking_statuses;
DROP TABLE resources;
DROP TABLE resource_types;
DROP TABLE users;
DROP TABLE courses;
DROP TABLE departments;

ALTER TABLE department_new RENAME TO department;
ALTER TABLE course_new RENAME TO course;
ALTER TABLE users_new RENAME TO users;
ALTER TABLE locations_new RENAME TO locations;
ALTER TABLE resource_type_new RENAME TO resource_type;
ALTER TABLE resources_new RENAME TO resources;
ALTER TABLE session_slot_new RENAME TO session_slot;
ALTER TABLE booking_statuses_new RENAME TO booking_statuses;
ALTER TABLE bookings_new RENAME TO bookings;
ALTER TABLE booking_resource_new RENAME TO booking_resource;
ALTER TABLE audit_log_new RENAME TO audit_log;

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
    (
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
    OR (
        NEW.course_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM bookings existing_booking
            JOIN booking_statuses existing_status
                ON existing_status.booking_status_id = existing_booking.booking_status_id
            WHERE existing_booking.slot_id = NEW.slot_id
              AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
        )
    )
    OR EXISTS (
        SELECT 1
        FROM bookings existing_booking
        JOIN booking_statuses existing_status
            ON existing_status.booking_status_id = existing_booking.booking_status_id
        WHERE existing_booking.slot_id = NEW.slot_id
          AND existing_booking.course_id IS NOT NULL
          AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
    )
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_full');
END;

CREATE TRIGGER bookings_slot_capacity_update
BEFORE UPDATE OF slot_id, booking_status_id, course_id ON bookings
WHEN NEW.slot_id IS NOT NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) <> 'Cancelled'
 AND (
    (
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
    OR (
        NEW.course_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM bookings existing_booking
            JOIN booking_statuses existing_status
                ON existing_status.booking_status_id = existing_booking.booking_status_id
            WHERE existing_booking.slot_id = NEW.slot_id
              AND existing_booking.booking_id <> NEW.booking_id
              AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
        )
    )
    OR EXISTS (
        SELECT 1
        FROM bookings existing_booking
        JOIN booking_statuses existing_status
            ON existing_status.booking_status_id = existing_booking.booking_status_id
        WHERE existing_booking.slot_id = NEW.slot_id
          AND existing_booking.booking_id <> NEW.booking_id
          AND existing_booking.course_id IS NOT NULL
          AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
    )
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
      AND COALESCE(existing_booking.booked_for_user_id, existing_booking.user_id)
          = COALESCE(NEW.booked_for_user_id, NEW.user_id)
      AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_duplicate_attendee');
END;

CREATE TRIGGER bookings_slot_duplicate_attendee_update
BEFORE UPDATE OF user_id, booked_for_user_id, slot_id, booking_status_id ON bookings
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
      AND COALESCE(existing_booking.booked_for_user_id, existing_booking.user_id)
          = COALESCE(NEW.booked_for_user_id, NEW.user_id)
      AND existing_booking.booking_id <> NEW.booking_id
      AND existing_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
 )
BEGIN
    SELECT RAISE(ABORT, 'slot_duplicate_attendee');
END;

CREATE TRIGGER bookings_booked_for_requires_staff_insert
BEFORE INSERT ON bookings
WHEN NEW.booked_for_user_id IS NOT NULL
 AND NEW.booked_for_user_id <> NEW.user_id
 AND COALESCE((SELECT user_type FROM users WHERE user_id = NEW.user_id), '') <> 'Staff'
BEGIN
    SELECT RAISE(ABORT, 'booked_for_requires_staff');
END;

CREATE TRIGGER bookings_booked_for_requires_staff_update
BEFORE UPDATE OF user_id, booked_for_user_id ON bookings
WHEN NEW.booked_for_user_id IS NOT NULL
 AND NEW.booked_for_user_id <> NEW.user_id
 AND COALESCE((SELECT user_type FROM users WHERE user_id = NEW.user_id), '') <> 'Staff'
BEGIN
    SELECT RAISE(ABORT, 'booked_for_requires_staff');
END;

CREATE TRIGGER users_proxy_booking_requires_staff_update
BEFORE UPDATE OF user_type ON users
WHEN NEW.user_type <> 'Staff'
 AND EXISTS (
    SELECT 1
    FROM bookings
    WHERE user_id = NEW.user_id
      AND booked_for_user_id IS NOT NULL
      AND booked_for_user_id <> user_id
 )
BEGIN
    SELECT RAISE(ABORT, 'user_has_proxy_bookings');
END;

CREATE TRIGGER booking_resource_no_active_overlap_update
BEFORE UPDATE OF booking_id, resource_id ON booking_resource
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
      AND NOT (
            existing_booking_resource.booking_id = OLD.booking_id
            AND existing_booking_resource.resource_id = OLD.resource_id
      )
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

CREATE TRIGGER bookings_status_transition
BEFORE UPDATE OF booking_status_id ON bookings
WHEN NEW.booking_status_id <> OLD.booking_status_id
 AND (
    (
        SELECT booking_status_text
        FROM booking_statuses
        WHERE booking_status_id = OLD.booking_status_id
    ) IN ('Cancelled', 'Attended', 'No-show')
    OR (
        (
            SELECT booking_status_text
            FROM booking_statuses
            WHERE booking_status_id = NEW.booking_status_id
        ) IN ('Attended', 'No-show')
        AND NEW.booking_date > date('now', 'localtime')
    )
 )
BEGIN
    SELECT RAISE(ABORT, 'invalid_status_transition');
END;

CREATE TRIGGER bookings_delete_requires_cancelled
BEFORE DELETE ON bookings
WHEN (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = OLD.booking_status_id
) <> 'Cancelled'
BEGIN
    SELECT RAISE(ABORT, 'delete_requires_cancelled');
END;

CREATE TRIGGER booking_resource_open_hours_insert
BEFORE INSERT ON booking_resource
WHEN EXISTS (
    SELECT 1
    FROM bookings booking
    JOIN booking_statuses status
        ON status.booking_status_id = booking.booking_status_id
    JOIN resources resource
        ON resource.resource_id = NEW.resource_id
    WHERE booking.booking_id = NEW.booking_id
      AND status.booking_status_text <> 'Cancelled'
      AND (
            resource.is_active = 0
            OR EXISTS (
                SELECT 1
                FROM resource_closure closure
                WHERE closure.closure_date = booking.booking_date
                  AND (closure.resource_id IS NULL OR closure.resource_id = resource.resource_id)
            )
            OR booking.start_time < resource.open_time
            OR booking.end_time > resource.close_time
            OR (
                strftime('%w', booking.booking_date) IN ('0', '6')
                AND resource.weekend_open = 0
            )
            OR (
                strftime('%w', booking.booking_date) NOT IN ('0', '6')
                AND resource.weekday_open = 0
            )
      )
)
BEGIN
    SELECT RAISE(ABORT, 'resource_closed');
END;

CREATE TRIGGER booking_resource_open_hours_update
BEFORE UPDATE OF booking_id, resource_id ON booking_resource
WHEN EXISTS (
    SELECT 1
    FROM bookings booking
    JOIN booking_statuses status
        ON status.booking_status_id = booking.booking_status_id
    JOIN resources resource
        ON resource.resource_id = NEW.resource_id
    WHERE booking.booking_id = NEW.booking_id
      AND status.booking_status_text <> 'Cancelled'
      AND (
            resource.is_active = 0
            OR EXISTS (
                SELECT 1
                FROM resource_closure closure
                WHERE closure.closure_date = booking.booking_date
                  AND (closure.resource_id IS NULL OR closure.resource_id = resource.resource_id)
            )
            OR booking.start_time < resource.open_time
            OR booking.end_time > resource.close_time
            OR (
                strftime('%w', booking.booking_date) IN ('0', '6')
                AND resource.weekend_open = 0
            )
            OR (
                strftime('%w', booking.booking_date) NOT IN ('0', '6')
                AND resource.weekday_open = 0
            )
      )
)
BEGIN
    SELECT RAISE(ABORT, 'resource_closed');
END;

CREATE TRIGGER bookings_open_hours_update
BEFORE UPDATE OF booking_date, start_time, end_time ON bookings
WHEN (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
) <> 'Cancelled'
 AND EXISTS (
    SELECT 1
    FROM booking_resource booking_resource
    JOIN resources resource
        ON resource.resource_id = booking_resource.resource_id
    WHERE booking_resource.booking_id = NEW.booking_id
      AND (
            resource.is_active = 0
            OR EXISTS (
                SELECT 1
                FROM resource_closure closure
                WHERE closure.closure_date = NEW.booking_date
                  AND (closure.resource_id IS NULL OR closure.resource_id = resource.resource_id)
            )
            OR NEW.start_time < resource.open_time
            OR NEW.end_time > resource.close_time
            OR (
                strftime('%w', NEW.booking_date) IN ('0', '6')
                AND resource.weekend_open = 0
            )
            OR (
                strftime('%w', NEW.booking_date) NOT IN ('0', '6')
                AND resource.weekday_open = 0
            )
      )
 )
BEGIN
    SELECT RAISE(ABORT, 'resource_closed');
END;

CREATE TRIGGER booking_resource_keeps_last_resource
BEFORE DELETE ON booking_resource
WHEN EXISTS (SELECT 1 FROM bookings WHERE booking_id = OLD.booking_id)
 AND NOT EXISTS (
    SELECT 1
    FROM booking_resource other_resource
    WHERE other_resource.booking_id = OLD.booking_id
      AND other_resource.resource_id <> OLD.resource_id
 )
BEGIN
    SELECT RAISE(ABORT, 'booking_requires_resource');
END;

CREATE TRIGGER booking_resource_keeps_last_resource_update
BEFORE UPDATE OF booking_id ON booking_resource
WHEN NEW.booking_id <> OLD.booking_id
 AND EXISTS (SELECT 1 FROM bookings WHERE booking_id = OLD.booking_id)
 AND NOT EXISTS (
    SELECT 1
    FROM booking_resource other_resource
    WHERE other_resource.booking_id = OLD.booking_id
      AND other_resource.resource_id <> OLD.resource_id
 )
BEGIN
    SELECT RAISE(ABORT, 'booking_requires_resource');
END;

CREATE TRIGGER resources_capacity_within_type_insert
BEFORE INSERT ON resources
WHEN NEW.capacity > (
    SELECT resource_max_capacity
    FROM resource_type
    WHERE resource_type_id = NEW.resource_type_id
)
BEGIN
    SELECT RAISE(ABORT, 'capacity_exceeds_type_maximum');
END;

CREATE TRIGGER resources_capacity_within_type_update
BEFORE UPDATE OF capacity, resource_type_id ON resources
WHEN NEW.capacity > (
    SELECT resource_max_capacity
    FROM resource_type
    WHERE resource_type_id = NEW.resource_type_id
)
BEGIN
    SELECT RAISE(ABORT, 'capacity_exceeds_type_maximum');
END;

CREATE TRIGGER booking_resource_quantity_within_capacity_insert
BEFORE INSERT ON booking_resource
WHEN NEW.quantity > (SELECT capacity FROM resources WHERE resource_id = NEW.resource_id)
BEGIN
    SELECT RAISE(ABORT, 'quantity_exceeds_capacity');
END;

CREATE TRIGGER booking_resource_quantity_within_capacity_update
BEFORE UPDATE OF resource_id, quantity ON booking_resource
WHEN NEW.quantity > (SELECT capacity FROM resources WHERE resource_id = NEW.resource_id)
BEGIN
    SELECT RAISE(ABORT, 'quantity_exceeds_capacity');
END;

CREATE TRIGGER bookings_cancelled_at_insert
AFTER INSERT ON bookings
WHEN NEW.cancelled_at IS NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) = 'Cancelled'
BEGIN
    UPDATE bookings SET cancelled_at = datetime('now', 'localtime') WHERE booking_id = NEW.booking_id;
END;

CREATE TRIGGER bookings_cancelled_at_update
AFTER UPDATE OF booking_status_id ON bookings
WHEN NEW.cancelled_at IS NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) = 'Cancelled'
BEGIN
    UPDATE bookings SET cancelled_at = datetime('now', 'localtime') WHERE booking_id = NEW.booking_id;
END;

CREATE TRIGGER bookings_cancelled_at_requires_cancelled_insert
BEFORE INSERT ON bookings
WHEN NEW.cancelled_at IS NOT NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) <> 'Cancelled'
BEGIN
    SELECT RAISE(ABORT, 'cancelled_at_requires_cancelled');
END;

CREATE TRIGGER bookings_cancelled_at_requires_cancelled_update
BEFORE UPDATE OF cancelled_at, booking_status_id ON bookings
WHEN NEW.cancelled_at IS NOT NULL
 AND (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = NEW.booking_status_id
 ) <> 'Cancelled'
BEGIN
    SELECT RAISE(ABORT, 'cancelled_at_requires_cancelled');
END;

CREATE TRIGGER bookings_touch_updated_at
AFTER UPDATE OF
    user_id, booking_date, start_time, end_time, booking_status_id,
    booking_reason, approved_by, course_id, slot_id
ON bookings
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE bookings SET updated_at = datetime('now', 'localtime') WHERE booking_id = NEW.booking_id;
END;

CREATE TRIGGER session_slot_reschedule_attendees
AFTER UPDATE OF session_date, start_time, end_time ON session_slot
BEGIN
    UPDATE bookings
    SET booking_date = NEW.session_date,
        start_time = NEW.start_time,
        end_time = NEW.end_time
    WHERE slot_id = NEW.slot_id;
END;

CREATE TRIGGER session_slot_resource_locked_update
BEFORE UPDATE OF resource_id ON session_slot
WHEN NEW.resource_id <> OLD.resource_id
 AND EXISTS (SELECT 1 FROM bookings WHERE slot_id = OLD.slot_id)
BEGIN
    SELECT RAISE(ABORT, 'slot_has_bookings');
END;

CREATE TRIGGER session_slot_capacity_not_below_attendees_update
BEFORE UPDATE OF max_attendees ON session_slot
WHEN NEW.max_attendees < (
    SELECT COUNT(*)
    FROM bookings booking
    JOIN booking_statuses status
        ON status.booking_status_id = booking.booking_status_id
    WHERE booking.slot_id = OLD.slot_id
      AND status.booking_status_text IN ('Booked', 'Attended', 'No-show')
)
BEGIN
    SELECT RAISE(ABORT, 'slot_full');
END;

CREATE TRIGGER bookings_course_booking_requires_staff_insert
BEFORE INSERT ON bookings
WHEN NEW.course_id IS NOT NULL
 AND COALESCE(
        (SELECT user_type FROM users WHERE user_id = NEW.user_id),
        ''
    ) <> 'Staff'
BEGIN
    SELECT RAISE(ABORT, 'course_booking_requires_staff');
END;

CREATE TRIGGER bookings_course_booking_requires_staff_update
BEFORE UPDATE OF user_id, course_id ON bookings
WHEN NEW.course_id IS NOT NULL
 AND COALESCE(
        (SELECT user_type FROM users WHERE user_id = NEW.user_id),
        ''
    ) <> 'Staff'
BEGIN
    SELECT RAISE(ABORT, 'course_booking_requires_staff');
END;

CREATE TRIGGER users_course_booking_requires_staff_update
BEFORE UPDATE OF user_type ON users
WHEN NEW.user_type <> 'Staff'
 AND EXISTS (
    SELECT 1
    FROM bookings
    WHERE user_id = NEW.user_id
      AND course_id IS NOT NULL
 )
BEGIN
    SELECT RAISE(ABORT, 'user_has_course_bookings');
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
    b.slot_id,
    b.booked_for_user_id,
    bf.user_display_name AS booked_for_name
FROM bookings b
JOIN users u ON u.user_id = b.user_id
JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
LEFT JOIN course c ON c.course_id = b.course_id
LEFT JOIN users bf ON bf.user_id = b.booked_for_user_id;

CREATE VIEW seminar_analytics_report AS
WITH course_booking AS (
    SELECT
        b.booking_id,
        b.course_id,
        date(b.booking_date, 'weekday 0', '-6 days') AS week_start,
        s.booking_status_text AS status_text,
        b.slot_id,
        (CAST(substr(b.end_time, 1, 2) AS INTEGER) * 60 + CAST(substr(b.end_time, 4, 2) AS INTEGER))
        - (CAST(substr(b.start_time, 1, 2) AS INTEGER) * 60 + CAST(substr(b.start_time, 4, 2) AS INTEGER))
            AS minutes
    FROM bookings b
    JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
    WHERE b.course_id IS NOT NULL
)
SELECT
    c.course_id,
    c.course_name,
    d.department_name,
    strftime('%Y-%W', cb.week_start) AS year_week,
    cb.week_start,
    COUNT(*) AS total_bookings,
    SUM(CASE WHEN cb.status_text = 'Booked' THEN 1 ELSE 0 END) AS booked_count,
    SUM(CASE WHEN cb.status_text = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled_count,
    SUM(CASE WHEN cb.status_text = 'Attended' THEN 1 ELSE 0 END) AS attended_count,
    SUM(CASE WHEN cb.status_text = 'No-show' THEN 1 ELSE 0 END) AS no_show_count,
    SUM(CASE WHEN cb.status_text <> 'Cancelled' THEN cb.minutes ELSE 0 END) AS total_booked_minutes,
    SUM(CASE WHEN cb.slot_id IS NOT NULL THEN 1 ELSE 0 END) AS slot_linked_count,
    (
        SELECT COUNT(DISTINCT br.resource_id)
        FROM course_booking cb2
        JOIN booking_resource br ON br.booking_id = cb2.booking_id
        WHERE cb2.course_id = cb.course_id
          AND cb2.week_start = cb.week_start
    ) AS distinct_resource_count
FROM course_booking cb
JOIN course c ON c.course_id = cb.course_id
JOIN department d ON d.department_id = c.department_id
GROUP BY
    c.course_id,
    c.course_name,
    d.department_name,
    cb.week_start;

CREATE VIEW seminar_analytics_masked AS
WITH RECURSIVE week_range AS (
    SELECT MIN(week_start) AS first_week, MAX(week_start) AS last_week
    FROM seminar_analytics_report
),
week(week_start) AS (
    SELECT first_week FROM week_range WHERE first_week IS NOT NULL
    UNION ALL
    SELECT date(week.week_start, '+7 days')
    FROM week, week_range
    WHERE week.week_start < week_range.last_week
)
SELECT
    c.course_id,
    c.course_name,
    d.department_name,
    strftime('%Y-%W', week.week_start) AS year_week,
    week.week_start,
    CASE WHEN COALESCE(r.total_bookings, 0) < 5 THEN 'suppressed' ELSE r.total_bookings END AS total_bookings,
    CASE WHEN COALESCE(r.total_bookings, 0) < 5 THEN 'suppressed' ELSE r.booked_count END AS booked_count,
    CASE WHEN COALESCE(r.total_bookings, 0) < 5 THEN 'suppressed' ELSE r.cancelled_count END AS cancelled_count,
    CASE WHEN COALESCE(r.total_bookings, 0) < 5 THEN 'suppressed' ELSE r.attended_count END AS attended_count,
    CASE WHEN COALESCE(r.total_bookings, 0) < 5 THEN 'suppressed' ELSE r.no_show_count END AS no_show_count,
    CASE WHEN COALESCE(r.total_bookings, 0) < 5 THEN 'suppressed' ELSE r.total_booked_minutes END AS total_booked_minutes,
    CASE WHEN COALESCE(r.total_bookings, 0) < 5 THEN 'suppressed' ELSE r.slot_linked_count END AS slot_linked_count,
    CASE WHEN COALESCE(r.total_bookings, 0) < 5 THEN 'suppressed' ELSE r.distinct_resource_count END AS distinct_resource_count
FROM week
CROSS JOIN course c
JOIN department d ON d.department_id = c.department_id
LEFT JOIN seminar_analytics_report r
    ON r.course_id = c.course_id
   AND r.week_start = week.week_start;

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

CREATE VIEW bookings_needing_attention AS
SELECT
    b.booking_id,
    br.resource_id,
    b.booking_date,
    b.start_time,
    b.end_time,
    'resource_inactive' AS reason
FROM bookings b
JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
JOIN booking_resource br ON br.booking_id = b.booking_id
JOIN resources r ON r.resource_id = br.resource_id
WHERE s.booking_status_text = 'Booked'
  AND b.booking_date >= date('now', 'localtime')
  AND r.is_active = 0
UNION ALL
SELECT
    b.booking_id,
    br.resource_id,
    b.booking_date,
    b.start_time,
    b.end_time,
    'closed_date' AS reason
FROM bookings b
JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
JOIN booking_resource br ON br.booking_id = b.booking_id
JOIN resource_closure rc
    ON rc.closure_date = b.booking_date
   AND (rc.resource_id IS NULL OR rc.resource_id = br.resource_id)
WHERE s.booking_status_text = 'Booked'
  AND b.booking_date >= date('now', 'localtime');

CREATE VIEW bookings_without_resource AS
SELECT b.booking_id, b.booking_date, b.start_time, b.end_time, b.booking_status_id
FROM bookings b
WHERE NOT EXISTS (
    SELECT 1 FROM booking_resource br WHERE br.booking_id = b.booking_id
);

PRAGMA user_version = 3;

COMMIT;
PRAGMA foreign_keys = ON;
