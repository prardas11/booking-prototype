"""Sign-in tables added in schema v7: email challenges, OIDC links and auth events."""

from repositories.database import Connection

_CHALLENGE_SELECT = """
SELECT challenge_id, user_id, purpose, code_hash, token_hash, created_at, expires_at,
       failed_attempts, consumed_at
FROM auth_challenges
"""


class AuthRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    # -------------------------------------------------------- challenges

    def insert_challenge(
        self,
        *,
        challenge_id: str,
        user_id: int,
        purpose: str,
        code_hash: str,
        token_hash: str,
        created_at: str,
        expires_at: str,
    ) -> None:
        self.connection.execute(
            """
            INSERT INTO auth_challenges (
                challenge_id, user_id, purpose, code_hash, token_hash, created_at, expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (challenge_id, user_id, purpose, code_hash, token_hash, created_at, expires_at),
        )

    def fetch_challenge(self, challenge_id: str) -> dict | None:
        row = self.connection.execute(
            _CHALLENGE_SELECT + " WHERE challenge_id = ?", (challenge_id,)
        ).fetchone()
        return dict(row) if row else None

    def fetch_challenge_by_token_hash(self, token_hash: str) -> dict | None:
        row = self.connection.execute(
            _CHALLENGE_SELECT + " WHERE token_hash = ?", (token_hash,)
        ).fetchone()
        return dict(row) if row else None

    def latest_challenge_created_at(self, user_id: int, purpose: str) -> str | None:
        return self.connection.execute(
            "SELECT MAX(created_at) FROM auth_challenges WHERE user_id = ? AND purpose = ?",
            (user_id, purpose),
        ).fetchone()[0]

    def record_challenge_failure(self, challenge_id: str) -> None:
        self.connection.execute(
            """
            UPDATE auth_challenges SET failed_attempts = failed_attempts + 1
            WHERE challenge_id = ?
            """,
            (challenge_id,),
        )

    def consume_challenge(self, challenge_id: str, consumed_at: str) -> bool:
        """Mark a challenge used. Returns False when it was already used."""
        cursor = self.connection.execute(
            """
            UPDATE auth_challenges SET consumed_at = ?
            WHERE challenge_id = ? AND consumed_at IS NULL
            """,
            (consumed_at, challenge_id),
        )
        return cursor.rowcount == 1

    def delete_challenge(self, challenge_id: str) -> None:
        """Remove a challenge whose email could not be sent (so no resend cooldown)."""
        self.connection.execute(
            "DELETE FROM auth_challenges WHERE challenge_id = ?", (challenge_id,)
        )

    def consume_open_challenges(self, user_id: int, purpose: str, consumed_at: str) -> None:
        """Retire older unused challenges when a new one is issued."""
        self.connection.execute(
            """
            UPDATE auth_challenges SET consumed_at = ?
            WHERE user_id = ? AND purpose = ? AND consumed_at IS NULL
            """,
            (consumed_at, user_id, purpose),
        )

    # -------------------------------------------------------- identities

    def fetch_identity_user_id(self, provider: str, subject: str) -> int | None:
        row = self.connection.execute(
            "SELECT user_id FROM auth_identities WHERE provider = ? AND subject = ?",
            (provider, subject),
        ).fetchone()
        return row[0] if row else None

    def insert_identity(self, provider: str, subject: str, user_id: int, email: str) -> None:
        self.connection.execute(
            """
            INSERT INTO auth_identities (provider, subject, user_id, email)
            VALUES (?, ?, ?, ?)
            """,
            (provider, subject, user_id, email),
        )

    # ------------------------------------------------------------ events

    def insert_event(
        self,
        action: str,
        *,
        user_id: int | None,
        institutional_id: str | None,
        summary: str,
    ) -> None:
        """Record a sign-in event (codes, OIDC, directory checks) in ``auth_events``."""
        self.connection.execute(
            """
            INSERT INTO auth_events (action, user_id, institutional_id, summary)
            VALUES (?, ?, ?, ?)
            """,
            (action, user_id, institutional_id, summary),
        )
