PRAGMA foreign_keys = OFF;
BEGIN TRANSACTION;

DROP TRIGGER IF EXISTS bookings_booked_for_requires_staff_insert;
DROP TRIGGER IF EXISTS bookings_booked_for_requires_staff_update;
DROP TRIGGER IF EXISTS users_proxy_booking_requires_staff_update;
DROP TRIGGER IF EXISTS bookings_course_booking_requires_staff_insert;
DROP TRIGGER IF EXISTS bookings_course_booking_requires_staff_update;
DROP TRIGGER IF EXISTS users_course_booking_requires_staff_update;
DROP VIEW IF EXISTS booking_report;

CREATE TABLE users_v5 (
    user_id INTEGER PRIMARY KEY,
    department_id INTEGER NOT NULL,
    user_institutional_id TEXT NOT NULL UNIQUE CHECK (
        (user_type = 'Student' AND (
            user_institutional_id GLOB 'STU[0-9][0-9][0-9][0-9][0-9][0-9]'
            OR user_institutional_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
        ))
        OR (user_type = 'Staff' AND user_institutional_id GLOB 'STF[0-9][0-9][0-9][0-9][0-9][0-9]')
        OR (user_type = 'Manager' AND user_institutional_id GLOB 'MGR[0-9][0-9][0-9][0-9][0-9][0-9]')
    ),
    user_display_name TEXT NOT NULL,
    user_email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    user_phone TEXT,
    user_type TEXT NOT NULL CHECK (user_type IN ('Student', 'Staff', 'Manager')),
    course_id INTEGER,
    password_hash TEXT,
    student_id TEXT UNIQUE CHECK (
        student_id IS NULL OR (
            user_type = 'Student'
            AND student_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
            AND student_id = user_institutional_id
            AND password_hash IS NOT NULL
        )
    ) CHECK (user_type = 'Student' OR password_hash IS NULL),
    FOREIGN KEY (department_id)
        REFERENCES department (department_id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id)
        REFERENCES course (course_id) ON DELETE RESTRICT
);

INSERT INTO users_v5 (
    user_id, department_id, user_institutional_id, user_display_name,
    user_email, user_phone, user_type, course_id, password_hash, student_id
)
SELECT
    user_id, department_id, user_institutional_id, user_display_name,
    user_email, user_phone, user_type, course_id, NULL, NULL
FROM users;

DROP TABLE users;
ALTER TABLE users_v5 RENAME TO users;

CREATE TABLE audit_log_v5 (
    id INTEGER PRIMARY KEY,
    actor_user_id INTEGER,
    action TEXT NOT NULL CHECK (action IN (
        'CREATE', 'UPDATE', 'CANCEL', 'DELETE', 'APPROVE', 'REGISTER', 'LOGIN_FAILED'
    )),
    booking_id INTEGER,
    change_summary TEXT,
    subject_student_id TEXT,
    changed_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (actor_user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_id)
        REFERENCES bookings (booking_id) ON DELETE SET NULL
);

INSERT INTO audit_log_v5 (
    id, actor_user_id, action, booking_id, change_summary, subject_student_id, changed_at
)
SELECT id, actor_user_id, action, booking_id, change_summary, NULL, changed_at
FROM audit_log;

DROP TABLE audit_log;
ALTER TABLE audit_log_v5 RENAME TO audit_log;

CREATE TABLE warwick_students (
    student_id TEXT PRIMARY KEY CHECK (
        student_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
    ),
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    department_code TEXT NOT NULL,
    course_code TEXT NOT NULL,
    year_of_study INTEGER NOT NULL CHECK (year_of_study BETWEEN 1 AND 10),
    enrolment_status TEXT NOT NULL,
    department_id INTEGER NOT NULL,
    course_id INTEGER NOT NULL,
    FOREIGN KEY (department_id)
        REFERENCES department (department_id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id)
        REFERENCES course (course_id) ON DELETE RESTRICT
);

CREATE TABLE auth_login_attempts (
    student_id TEXT PRIMARY KEY CHECK (
        student_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
    ),
    failed_attempts INTEGER NOT NULL CHECK (failed_attempts > 0),
    locked_until TEXT
);

CREATE INDEX idx_users_department ON users (department_id);
CREATE INDEX idx_users_course ON users (course_id);
CREATE INDEX idx_audit_log_booking ON audit_log (booking_id);
CREATE INDEX idx_audit_log_actor_changed ON audit_log (actor_user_id, changed_at);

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

PRAGMA user_version = 5;
COMMIT;
PRAGMA foreign_keys = ON;
