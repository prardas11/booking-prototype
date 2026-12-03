-- v8 -> v9: access requests, retention, sign-in (OIDC / email code) and booking codes.
-- Every statement is safe to repeat: branches used the numbers 7-9 for different shapes,
-- so a database may already hold some of these parts. Database.migrate() adds the
-- columns, fills booking codes, sets the version and commits this open transaction.

PRAGMA foreign_keys = ON;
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

CREATE TABLE IF NOT EXISTS retention_notice (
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

CREATE UNIQUE INDEX IF NOT EXISTS idx_special_access_requests_one_pending
    ON special_resource_access_requests (department_id, user_id)
    WHERE status = 'Pending';
    
CREATE UNIQUE INDEX IF NOT EXISTS idx_retention_notice_open_user
    ON retention_notice (user_id) WHERE outcome IS NULL;

CREATE TABLE IF NOT EXISTS retention_override (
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

-- Sign-in tables.
CREATE TABLE IF NOT EXISTS auth_identities (
    identity_id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('google', 'microsoft')),
    subject TEXT NOT NULL CHECK (length(subject) > 0),
    user_id INTEGER NOT NULL,
    email TEXT NOT NULL COLLATE NOCASE,
    linked_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (provider, subject),
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS auth_challenges (
    challenge_id TEXT PRIMARY KEY CHECK (length(challenge_id) >= 16),
    user_id INTEGER NOT NULL,
    purpose TEXT NOT NULL CHECK (purpose IN ('login', 'verify_email')),
    code_hash TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
    consumed_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_auth_identities_user ON auth_identities (user_id);
CREATE TABLE IF NOT EXISTS auth_events (
    event_id INTEGER PRIMARY KEY,
    occurred_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    action TEXT NOT NULL CHECK (action IN (
        'OTP_SENT', 'OTP_FAILED', 'LOGIN_SUCCEEDED',
        'OIDC_LINKED', 'OIDC_REJECTED', 'DIRECTORY_ENROLLED', 'DIRECTORY_REJECTED'
    )),
    user_id INTEGER,
    institutional_id TEXT,
    summary TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_auth_challenges_user_created ON auth_challenges (user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_auth_events_user ON auth_events (user_id, occurred_at);
