PRAGMA foreign_keys = OFF;
BEGIN TRANSACTION;

DROP TRIGGER IF EXISTS bookings_booked_for_requires_staff_insert;
DROP TRIGGER IF EXISTS bookings_booked_for_requires_staff_update;
DROP TRIGGER IF EXISTS users_proxy_booking_requires_staff_update;
DROP TRIGGER IF EXISTS bookings_course_booking_requires_staff_insert;
DROP TRIGGER IF EXISTS bookings_course_booking_requires_staff_update;
DROP TRIGGER IF EXISTS users_course_booking_requires_staff_update;
DROP VIEW IF EXISTS booking_report;

CREATE TABLE warwick_people (
    institutional_id TEXT PRIMARY KEY CHECK (
        institutional_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
    ),
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('Student', 'Staff', 'Manager')),
    department_code TEXT NOT NULL,
    course_code TEXT,
    active INTEGER NOT NULL CHECK (active IN (0, 1)),
    department_id INTEGER NOT NULL,
    course_id INTEGER,
    FOREIGN KEY (department_id)
        REFERENCES department (department_id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id)
        REFERENCES course (course_id) ON DELETE RESTRICT
);

INSERT INTO warwick_people (
    institutional_id, email, first_name, last_name, role, department_code,
    course_code, active, department_id, course_id
)
SELECT
    student_id, email, first_name, last_name, 'Student', department_code,
    course_code, CASE WHEN lower(enrolment_status) = 'current' THEN 1 ELSE 0 END,
    department_id, course_id
FROM warwick_students;

CREATE TABLE users_v6 (
    user_id INTEGER PRIMARY KEY,
    department_id INTEGER NOT NULL,
    user_institutional_id TEXT NOT NULL UNIQUE CHECK (
        (user_type = 'Student' AND (
            user_institutional_id GLOB 'STU[0-9][0-9][0-9][0-9][0-9][0-9]'
            OR user_institutional_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
        ))
        OR (user_type = 'Staff' AND (
            user_institutional_id GLOB 'STF[0-9][0-9][0-9][0-9][0-9][0-9]'
            OR user_institutional_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
        ))
        OR (user_type = 'Manager' AND (
            user_institutional_id GLOB 'MGR[0-9][0-9][0-9][0-9][0-9][0-9]'
            OR user_institutional_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
        ))
    ),
    user_display_name TEXT NOT NULL,
    user_email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    user_phone TEXT,
    user_type TEXT NOT NULL CHECK (user_type IN ('Student', 'Staff', 'Manager')),
    course_id INTEGER,
    password_hash TEXT,
    warwick_person_id TEXT UNIQUE,
    student_id TEXT UNIQUE CHECK (
        student_id IS NULL OR (
            user_type = 'Student'
            AND student_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
            AND student_id = user_institutional_id
            AND student_id = warwick_person_id
            AND password_hash IS NOT NULL
        )
    ),
    CHECK (
        (warwick_person_id IS NULL AND password_hash IS NULL AND student_id IS NULL)
        OR (
            warwick_person_id = user_institutional_id
            AND password_hash IS NOT NULL
            AND (
                (user_type = 'Student' AND student_id = warwick_person_id)
                OR (user_type IN ('Staff', 'Manager') AND student_id IS NULL)
            )
        )
    ),
    FOREIGN KEY (department_id)
        REFERENCES department (department_id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id)
        REFERENCES course (course_id) ON DELETE RESTRICT,
    FOREIGN KEY (warwick_person_id)
        REFERENCES warwick_people (institutional_id) ON DELETE RESTRICT
);

INSERT INTO users_v6 (
    user_id, department_id, user_institutional_id, user_display_name,
    user_email, user_phone, user_type, course_id, password_hash,
    warwick_person_id, student_id
)
SELECT
    user_id, department_id, user_institutional_id, user_display_name,
    user_email, user_phone, user_type, course_id, password_hash,
    student_id, student_id
FROM users;

DROP TABLE users;
ALTER TABLE users_v6 RENAME TO users;
ALTER TABLE audit_log ADD COLUMN subject_institutional_id TEXT;
UPDATE audit_log SET subject_institutional_id = subject_student_id
WHERE subject_student_id IS NOT NULL;
ALTER TABLE auth_login_attempts RENAME COLUMN student_id TO institutional_id;

CREATE INDEX idx_users_department ON users (department_id);
CREATE INDEX idx_users_course ON users (course_id);

CREATE TRIGGER bookings_booked_for_requires_staff_insert
BEFORE INSERT ON bookings
WHEN NEW.booked_for_user_id IS NOT NULL
 AND COALESCE(
        (SELECT user_type FROM users WHERE user_id = NEW.user_id),
        ''
    ) <> 'Staff'
BEGIN
    SELECT RAISE(ABORT, 'booked_for_requires_staff');
END;

CREATE TRIGGER bookings_booked_for_requires_staff_update
BEFORE UPDATE OF user_id, booked_for_user_id ON bookings
WHEN NEW.booked_for_user_id IS NOT NULL
 AND COALESCE(
        (SELECT user_type FROM users WHERE user_id = NEW.user_id),
        ''
    ) <> 'Staff'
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
 )
BEGIN
    SELECT RAISE(ABORT, 'user_has_proxy_bookings');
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

PRAGMA user_version = 6;
COMMIT;
PRAGMA foreign_keys = ON;
