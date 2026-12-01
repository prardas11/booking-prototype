PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

ALTER TABLE users ADD COLUMN is_masked INTEGER NOT NULL DEFAULT 0 CHECK (is_masked IN (0, 1));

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

DROP TRIGGER IF EXISTS bookings_delete_requires_cancelled;
CREATE TRIGGER bookings_delete_requires_cancelled
BEFORE DELETE ON bookings
WHEN (
    SELECT booking_status_text
    FROM booking_statuses
    WHERE booking_status_id = OLD.booking_status_id
) <> 'Cancelled'
 AND NOT EXISTS (SELECT 1 FROM retention_override)
BEGIN
    SELECT RAISE(ABORT, 'delete_requires_cancelled');
END;

PRAGMA user_version = 9;
COMMIT;
