-- Schema v7: email verification, OIDC identities and email sign-in challenges.
-- Additive only: no table rebuilds, so existing triggers and views are untouched.
BEGIN TRANSACTION;

ALTER TABLE users ADD COLUMN email_verified_at TEXT;

CREATE TABLE auth_identities (
    identity_id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('google', 'microsoft')),
    subject TEXT NOT NULL CHECK (length(subject) > 0),
    user_id INTEGER NOT NULL,
    email TEXT NOT NULL COLLATE NOCASE,
    linked_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (provider, subject),
    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE auth_challenges (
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

CREATE INDEX idx_auth_identities_user ON auth_identities (user_id);
CREATE TABLE auth_events (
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

CREATE INDEX idx_auth_challenges_user_created ON auth_challenges (user_id, created_at);
CREATE INDEX idx_auth_events_user ON auth_events (user_id, occurred_at);

PRAGMA user_version = 7;
COMMIT;
