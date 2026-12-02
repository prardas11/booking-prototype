PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

DROP VIEW IF EXISTS booking_export;
DROP VIEW IF EXISTS bookings_needing_attention;

DROP TRIGGER IF EXISTS special_resource_access_requires_student;
DROP TRIGGER IF EXISTS special_resource_access_requires_student_update;
DROP TRIGGER IF EXISTS booking_resource_open_hours_insert;
DROP TRIGGER IF EXISTS booking_resource_open_hours_update;
DROP TRIGGER IF EXISTS bookings_open_hours_update;
DROP TRIGGER IF EXISTS booking_resource_quantity_within_capacity_insert;
DROP TRIGGER IF EXISTS booking_resource_quantity_within_capacity_update;
DROP TRIGGER IF EXISTS resources_capacity_within_type_insert;
DROP TRIGGER IF EXISTS resources_capacity_within_type_update;

CREATE TABLE resources_v8 (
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

INSERT INTO resources_v8 (
    resource_id, location_id, resource_type_id, department_id, name, is_active,
    capacity, weekday_open, weekend_open, open_time, close_time
)
SELECT
    resource_id, location_id, resource_type_id, department_id, name, is_active,
    capacity, weekday_open, weekend_open, open_time, close_time
FROM resources;

DROP TABLE resources;
ALTER TABLE resources_v8 RENAME TO resources;

CREATE INDEX idx_resources_location ON resources (location_id);
CREATE INDEX idx_resources_type ON resources (resource_type_id);
CREATE INDEX idx_resources_department ON resources (department_id);

CREATE TRIGGER special_resource_access_requires_student
BEFORE INSERT ON booking_resource
WHEN EXISTS (
    SELECT 1
    FROM bookings booking
    JOIN users booker ON booker.user_id = booking.user_id
    JOIN users attendee
      ON attendee.user_id = COALESCE(booking.booked_for_user_id, booking.user_id)
    JOIN resources resource ON resource.resource_id = NEW.resource_id
    WHERE booking.booking_id = NEW.booking_id
      AND booker.user_type = 'Student'
      AND attendee.user_type = 'Student'
      AND EXISTS (
          SELECT 1
          FROM special_resource_access any_access
          WHERE any_access.department_id = resource.department_id
      )
      AND NOT EXISTS (
          SELECT 1
          FROM special_resource_access allowed_access
          WHERE allowed_access.department_id = resource.department_id
            AND allowed_access.user_id = booking.user_id
      )
)
BEGIN
    SELECT RAISE(ABORT, 'special_resource_access_required');
END;

CREATE TRIGGER special_resource_access_requires_student_update
BEFORE UPDATE OF booking_id, resource_id ON booking_resource
WHEN EXISTS (
    SELECT 1
    FROM bookings booking
    JOIN users booker ON booker.user_id = booking.user_id
    JOIN users attendee
      ON attendee.user_id = COALESCE(booking.booked_for_user_id, booking.user_id)
    JOIN resources resource ON resource.resource_id = NEW.resource_id
    WHERE booking.booking_id = NEW.booking_id
      AND booker.user_type = 'Student'
      AND attendee.user_type = 'Student'
      AND EXISTS (
          SELECT 1
          FROM special_resource_access any_access
          WHERE any_access.department_id = resource.department_id
      )
      AND NOT EXISTS (
          SELECT 1
          FROM special_resource_access allowed_access
          WHERE allowed_access.department_id = resource.department_id
            AND allowed_access.user_id = booking.user_id
      )
)
BEGIN
    SELECT RAISE(ABORT, 'special_resource_access_required');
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

PRAGMA user_version = 8;
COMMIT;
PRAGMA foreign_keys = ON;