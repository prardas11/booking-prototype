"""Retention notices and the SQL that deletes or masks due bookings.

No decisions about who may respond or what a reply means are made here (see features/)."""

import sqlite3
from datetime import date

from models.errors import RepositoryIntegrityError
from models.retention import RetentionNotice
from repositories.database import Connection

_PREFIXES = {"Student": "STU", "Staff": "STF", "Manager": "MGR"}
_MASKED_ID_BASE = 900000
_MASKED_ID_LIMIT = 1_000_000
_ATTENDEE = "COALESCE(b.booked_for_user_id, b.user_id)"


class RetentionRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    @staticmethod
    def _to_notice(row: sqlite3.Row, booking_count: int = 0) -> RetentionNotice:
        def day(value: str | None) -> date | None:
            return date.fromisoformat(value) if value else None

        return RetentionNotice(
            notice_id=row["notice_id"],
            user_id=row["user_id"],
            cutoff_date=date.fromisoformat(row["cutoff_date"]),
            notified_on=date.fromisoformat(row["notified_on"]),
            response=row["response"],
            responded_on=day(row["responded_on"]),
            outcome=row["outcome"],
            processed_on=day(row["processed_on"]),
            bookings_affected=row["bookings_affected"],
            booking_count=booking_count,
        )

    # ------------------------------------------------------------ notices

    def fetch_users_with_due_bookings(self, cutoff: date) -> list[int]:
        """Real people with no open notice and at least one booking dated on or before cutoff."""
        rows = self.connection.execute(
            f"""
            SELECT DISTINCT {_ATTENDEE} AS user_id
            FROM bookings b
            JOIN users u ON u.user_id = {_ATTENDEE}
            WHERE b.booking_date <= ?
              AND u.is_masked = 0
              AND NOT EXISTS (
                  SELECT 1 FROM retention_notice n
                  WHERE n.user_id = u.user_id AND n.outcome IS NULL
              )
            ORDER BY user_id
            """,
            (cutoff.isoformat(),),
        )
        return [row["user_id"] for row in rows]

    def insert_notice(self, user_id: int, cutoff: date, notified_on: date) -> int:
        cursor = self.connection.execute(
            "INSERT INTO retention_notice (user_id, cutoff_date, notified_on) VALUES (?, ?, ?)",
            (user_id, cutoff.isoformat(), notified_on.isoformat()),
        )
        return cursor.lastrowid

    def count_due_bookings(self, user_id: int, cutoff: date) -> int:
        return self.connection.execute(
            f"SELECT COUNT(*) FROM bookings b WHERE {_ATTENDEE} = ? AND b.booking_date <= ?",
            (user_id, cutoff.isoformat()),
        ).fetchone()[0]

    def fetch_notice(self, notice_id: int) -> RetentionNotice | None:
        row = self.connection.execute(
            "SELECT * FROM retention_notice WHERE notice_id = ?", (notice_id,)
        ).fetchone()
        return self._to_notice(row) if row else None

    def fetch_open_notice(self, user_id: int) -> RetentionNotice | None:
        row = self.connection.execute(
            "SELECT * FROM retention_notice WHERE user_id = ? AND outcome IS NULL", (user_id,)
        ).fetchone()
        if row is None:
            return None
        return self._to_notice(row, self.count_due_bookings(user_id, date.fromisoformat(row["cutoff_date"])))

    def fetch_open_notices(self) -> list[RetentionNotice]:
        rows = self.connection.execute(
            "SELECT * FROM retention_notice WHERE outcome IS NULL ORDER BY notice_id"
        )
        return [self._to_notice(row) for row in rows]

    def fetch_closed_notices(self) -> list[RetentionNotice]:
        rows = self.connection.execute(
            "SELECT * FROM retention_notice WHERE outcome IS NOT NULL ORDER BY notice_id"
        )
        return [self._to_notice(row) for row in rows]

    def fetch_status_counts(self) -> dict:
        """Aggregate notice counts. No person is identified."""
        open_row = self.connection.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE response IS NULL) AS awaiting,
                COUNT(*) FILTER (WHERE response = 'Agree') AS agree,
                COUNT(*) FILTER (WHERE response = 'Opt out') AS opt_out,
                MIN(notified_on) FILTER (WHERE response IS NULL) AS oldest_awaiting
            FROM retention_notice WHERE outcome IS NULL
            """
        ).fetchone()
        closed_row = self.connection.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE outcome = 'Deleted') AS deleted_notices,
                COUNT(*) FILTER (WHERE outcome = 'Masked') AS masked_notices,
                COALESCE(SUM(bookings_affected) FILTER (WHERE outcome = 'Deleted'), 0) AS deleted,
                COALESCE(SUM(bookings_affected) FILTER (WHERE outcome = 'Masked'), 0) AS masked,
                MAX(processed_on) AS last_processed
            FROM retention_notice WHERE outcome IS NOT NULL
            """
        ).fetchone()
        masked_accounts = self.connection.execute(
            "SELECT COUNT(*) FROM users WHERE is_masked = 1"
        ).fetchone()[0]
        return {**dict(open_row), **dict(closed_row), "masked_accounts": masked_accounts}

    def record_response(self, notice_id: int, response: str, responded_on: date) -> None:
        self.connection.execute(
            "UPDATE retention_notice SET response = ?, responded_on = ? WHERE notice_id = ?",
            (response, responded_on.isoformat(), notice_id),
        )

    def close_notice(
        self, notice_id: int, outcome: str, processed_on: date, bookings_affected: int
    ) -> None:
        """Record the outcome and drop the link to the person."""
        self.connection.execute(
            """
            UPDATE retention_notice
            SET outcome = ?, processed_on = ?, bookings_affected = ?, user_id = NULL
            WHERE notice_id = ?
            """,
            (outcome, processed_on.isoformat(), bookings_affected, notice_id),
        )

    # ---------------------------------------------------- deleting bookings

    def fetch_due_booking_ids(self, user_id: int, cutoff: date) -> list[int]:
        rows = self.connection.execute(
            f"""
            SELECT b.booking_id FROM bookings b
            WHERE {_ATTENDEE} = ? AND b.booking_date <= ?
            ORDER BY b.booking_id
            """,
            (user_id, cutoff.isoformat()),
        )
        return [row[0] for row in rows]

    def set_override(self, enabled: bool) -> None:
        """Let the booking delete trigger accept non-Cancelled bookings inside one transaction."""
        if enabled:
            self.connection.execute("INSERT OR IGNORE INTO retention_override (flag) VALUES (1)")
        else:
            self.connection.execute("DELETE FROM retention_override")

    def delete_booking_and_audit(self, booking_id: int) -> None:
        self.connection.execute("DELETE FROM audit_log WHERE booking_id = ?", (booking_id,))
        self.connection.execute("DELETE FROM bookings WHERE booking_id = ?", (booking_id,))

    def purge_audit_rows_without_booking(self, cutoff: date) -> int:
        """Delete audit rows that no longer point at a booking and are due for review.

        Covers deletes by Staff, registrations and failed logins, whose actor or subject ID
        would otherwise be kept for ever.
        """
        cursor = self.connection.execute(
            "DELETE FROM audit_log WHERE booking_id IS NULL AND date(changed_at) <= ?",
            (cutoff.isoformat(),),
        )
        return cursor.rowcount

    # ------------------------------------------------------ masking bookings

    def fetch_booking_people(self, booking_id: int) -> tuple[int, int | None]:
        row = self.connection.execute(
            "SELECT user_id, booked_for_user_id FROM bookings WHERE booking_id = ?",
            (booking_id,),
        ).fetchone()
        return row["user_id"], row["booked_for_user_id"]

    def fetch_audit_actor_ids(self, booking_id: int) -> list[int]:
        rows = self.connection.execute(
            "SELECT DISTINCT actor_user_id FROM audit_log "
            "WHERE booking_id = ? AND actor_user_id IS NOT NULL",
            (booking_id,),
        )
        return [row[0] for row in rows]

    def insert_masked_user(self, original_user_id: int) -> int:
        """A placeholder with the original's role, department and course but no identity."""
        original = self.connection.execute(
            "SELECT user_type, department_id, course_id FROM users WHERE user_id = ?",
            (original_user_id,),
        ).fetchone()
        number = self.connection.execute(
            "SELECT COUNT(*) FROM users WHERE is_masked = 1"
        ).fetchone()[0] + 1
        if _MASKED_ID_BASE + number >= _MASKED_ID_LIMIT:
            raise RepositoryIntegrityError("No masked account numbers are left.")
        role = original["user_type"]
        cursor = self.connection.execute(
            """
            INSERT INTO users (
                department_id, user_institutional_id, user_display_name, user_email,
                user_type, course_id, is_masked
            )
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (
                original["department_id"],
                f"{_PREFIXES[role]}{_MASKED_ID_BASE + number}",
                f"Masked {role.lower()}",
                f"masked-{number}@masked.invalid",
                role,
                original["course_id"],
            ),
        )
        return cursor.lastrowid

    def relink_booking(
        self, booking_id: int, user_id: int, booked_for_user_id: int | None, reason: str
    ) -> None:
        self.connection.execute(
            """
            UPDATE bookings
            SET user_id = ?, booked_for_user_id = ?, booking_reason = ?, approved_by = NULL
            WHERE booking_id = ?
            """,
            (user_id, booked_for_user_id, reason, booking_id),
        )

    def relink_audit_actor(self, booking_id: int, old_user_id: int, new_user_id: int) -> None:
        self.connection.execute(
            "UPDATE audit_log SET actor_user_id = ? WHERE booking_id = ? AND actor_user_id = ?",
            (new_user_id, booking_id, old_user_id),
        )
