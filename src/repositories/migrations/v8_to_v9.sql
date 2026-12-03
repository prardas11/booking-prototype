-- v8 -> v9 combines special-resource access requests and booking codes.
-- Database.migrate() backfills unique codes and commits this transaction.
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS special_resource_access_requests (
    request_id INTEGER PRIMARY KEY,
    department_id INTEGER NOT NULL REFERENCES department (department_id) ON DELETE RESTRICT,
    user_id INTEGER NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Approved', 'Denied')),
    requested_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    reviewed_by INTEGER REFERENCES users (user_id) ON DELETE RESTRICT,
    reviewed_at TEXT,
    CHECK (
        (status = 'Pending' AND reviewed_by IS NULL AND reviewed_at IS NULL)
        OR
        (status IN ('Approved', 'Denied') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_special_access_requests_one_pending
    ON special_resource_access_requests (department_id, user_id)
    WHERE status = 'Pending';

ALTER TABLE bookings ADD COLUMN booking_code TEXT CHECK (
    booking_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'
);
CREATE UNIQUE INDEX idx_bookings_booking_code ON bookings (booking_code);
