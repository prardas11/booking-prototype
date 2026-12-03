"""Booking reads and writes, conflict detection and the booking audit log.

No permission or business-rule decisions are made here (see features/)."""

import sqlite3
from datetime import date

from models.booking import ACTIVE_STATUSES, Booking
from models.booking_requests import BookingFilters
from models.errors import BookingMoveConflict
from repositories.database import Connection

_BOOKING_SELECT = """
SELECT
    b.booking_id,
    b.booking_date,
    b.start_time,
    b.end_time,
    s.booking_status_text AS status,
    b.booking_reason AS reason,
    r.resource_id,
    r.name AS resource_name,
    rt.resource_type_name AS resource_type,
    b.user_id,
    booker.user_institutional_id AS booked_by_id,
    booker.user_display_name AS booked_by_name,
    b.booked_for_user_id,
    attendee.user_institutional_id AS attendee_id,
    attendee.user_display_name AS attendee_name,
    d.department_name AS department,
    COALESCE(bc.course_name, ac.course_name) AS course,
    b.slot_id,
    b.course_id IS NOT NULL AS course_booking,
    b.created_at,
    b.updated_at,
    b.booking_code
FROM bookings b
JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
JOIN booking_resource br ON br.booking_id = b.booking_id
JOIN resources r ON r.resource_id = br.resource_id
JOIN resource_type rt ON rt.resource_type_id = r.resource_type_id
JOIN users booker ON booker.user_id = b.user_id
JOIN users attendee ON attendee.user_id = COALESCE(b.booked_for_user_id, b.user_id)
JOIN department d ON d.department_id = attendee.department_id
LEFT JOIN course bc ON bc.course_id = b.course_id
LEFT JOIN course ac ON ac.course_id = attendee.course_id
"""


class BookingRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    @staticmethod
    def _to_booking(row: sqlite3.Row) -> Booking:
        values = dict(row)
        values["course_booking"] = bool(values["course_booking"])
        return Booking(**values)

    def fetch_booking_date_bounds(
        self,
    ) -> tuple[date, date] | None:
        """Return the earliest and latest booking dates, if bookings exist."""
        row = self.connection.execute(
            "SELECT MIN(booking_date), MAX(booking_date) FROM bookings"
        ).fetchone()
        if row[0] is None:
            return None
        return date.fromisoformat(row[0]), date.fromisoformat(row[1])

    def fetch_daily_booking_counts(self) -> dict[date, int]:
        """Number of bookings (any status) on each date that has at least one."""
        rows = self.connection.execute(
            "SELECT booking_date, COUNT(*) FROM bookings GROUP BY booking_date"
        ).fetchall()
        return {date.fromisoformat(day): count for day, count in rows}

    def fetch_booking(self, booking_id: int) -> Booking | None:
        """Fetch one booking and its associated resource and user details."""
        row = self.connection.execute(
            _BOOKING_SELECT + " WHERE b.booking_id = ?", (booking_id,)
        ).fetchone()
        return self._to_booking(row) if row else None

    def fetch_bookings(
        self,
        filters: BookingFilters,
        *,
        owner_id: int | None = None,
    ) -> list[Booking]:
        """Fetch bookings matching the supplied filters and optional owner."""
        clauses: list[str] = []
        params: list[object] = []
        if owner_id is not None:
            clauses.append("(b.user_id = ? OR b.booked_for_user_id = ?)")
            params += [owner_id, owner_id]
        if filters.booking_id is not None:
            clauses.append("b.booking_id = ?")
            params.append(filters.booking_id)
        if filters.slot_id is not None:
            clauses.append("b.slot_id = ?")
            params.append(filters.slot_id)
        if filters.start_date is not None:
            clauses.append("b.booking_date >= ?")
            params.append(filters.start_date.isoformat())
        if filters.end_date is not None:
            clauses.append("b.booking_date <= ?")
            params.append(filters.end_date.isoformat())
        if filters.resource_id is not None:
            clauses.append("r.resource_id = ?")
            params.append(filters.resource_id)
        if filters.status is not None:
            clauses.append("s.booking_status_text = ?")
            params.append(filters.status)
        if filters.department is not None:
            clauses.append("d.department_name = ?")
            params.append(filters.department)
        if filters.course is not None:
            clauses.append("COALESCE(bc.course_name, ac.course_name) = ?")
            params.append(filters.course)

        sql = _BOOKING_SELECT
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY b.booking_date DESC, b.start_time DESC, b.booking_id DESC"
        if filters.limit is not None:
            sql += " LIMIT ?"
            params.append(filters.limit)
        return [self._to_booking(row) for row in self.connection.execute(sql, params)]

    def find_conflicts(
        self,
        resource_id: int,
        booking_date: str,
        start_time: str,
        end_time: str,
        *,
        exclude_booking_id: int | None = None,
        slot_id: int | None = None,
    ) -> list[Booking]:
        """Active bookings on the resource that overlap the interval (BR-20 to BR-23)."""
        placeholders = ", ".join("?" for _ in ACTIVE_STATUSES)
        sql = (
            _BOOKING_SELECT
            + f"""
            WHERE r.resource_id = ?
              AND b.booking_date = ?
              AND s.booking_status_text IN ({placeholders})
              AND ? < b.end_time
              AND ? > b.start_time
              AND b.booking_id <> ?
              AND (? IS NULL OR b.slot_id IS NULL OR b.slot_id <> ?)
            ORDER BY b.start_time
            """
        )
        params = [
            resource_id,
            booking_date,
            *ACTIVE_STATUSES,
            start_time,
            end_time,
            exclude_booking_id if exclude_booking_id is not None else -1,
            slot_id,
            slot_id,
        ]
        return [self._to_booking(row) for row in self.connection.execute(sql, params)]

    def _status_id(self, status: str) -> int:
        row = self.connection.execute(
            "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = ?",
            (status,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown booking status: {status}")
        return row[0]

    def insert_booking(
        self,
        *,
        user_id: int,
        resource_id: int,
        booking_date: str,
        start_time: str,
        end_time: str,
        reason: str,
        booking_code: str,
        booked_for_user_id: int | None = None,
        slot_id: int | None = None,
    ) -> int:
        """Insert the booking and its resource row. The caller owns the transaction."""
        cursor = self.connection.execute(
            """
            INSERT INTO bookings (
                user_id, booking_date, start_time, end_time,
                booking_status_id, booking_reason, booked_for_user_id, slot_id, booking_code
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                booking_date,
                start_time,
                end_time,
                self._status_id("Booked"),
                reason,
                booked_for_user_id,
                slot_id,
                booking_code,
            ),
        )
        booking_id = cursor.lastrowid
        self.connection.execute(
            "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
            (booking_id, resource_id),
        )
        return booking_id

    def booking_code_exists(self, booking_code: str) -> bool:
        return (
            self.connection.execute(
                "SELECT 1 FROM bookings WHERE booking_code = ?", (booking_code,)
            ).fetchone()
            is not None
        )

    def update_booking_fields(
        self,
        booking_id: int,
        *,
        booking_date: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        reason: str | None = None,
        status: str | None = None,
    ) -> None:
        """Update only supplied booking fields."""
        assignments: list[str] = []
        params: list[object] = []
        for column, value in (
            ("booking_date", booking_date),
            ("start_time", start_time),
            ("end_time", end_time),
            ("booking_reason", reason),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        if status is not None:
            assignments.append("booking_status_id = ?")
            params.append(self._status_id(status))
        if not assignments:
            return
        params.append(booking_id)
        self.connection.execute(
            f"UPDATE bookings SET {', '.join(assignments)} WHERE booking_id = ?", params
        )

    def update_booking_resource(self, booking_id: int, resource_id: int) -> None:
        """Set the resource associated with a booking."""
        self.connection.execute(
            "UPDATE booking_resource SET resource_id = ? WHERE booking_id = ?",
            (resource_id, booking_id),
        )

    def delete_booking(self, booking_id: int) -> None:
        """Delete a booking and its dependent resource row."""
        self.connection.execute("DELETE FROM bookings WHERE booking_id = ?", (booking_id,))

    def apply_booking_schedule(
        self,
        booking_id: int,
        resource_id: int | None,
        *,
        booking_date: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        reason: str | None = None,
        status: str | None = None,
    ) -> None:
        """Apply booking fields and resource changes using a conflict-safe savepoint."""
        fields = {
            "booking_date": booking_date,
            "start_time": start_time,
            "end_time": end_time,
            "reason": reason,
            "status": status,
        }
        if resource_id is None:
            self.update_booking_fields(booking_id, **fields)
            return

        def resource_first() -> None:
            self.update_booking_resource(booking_id, resource_id)
            self.update_booking_fields(booking_id, **fields)

        def fields_first() -> None:
            self.update_booking_fields(booking_id, **fields)
            self.update_booking_resource(booking_id, resource_id)

        self.connection.execute("SAVEPOINT move_booking")
        try:
            try:
                resource_first()
            except sqlite3.IntegrityError as first_error:
                if "booking_conflict" not in str(first_error):
                    raise
                self.connection.execute("ROLLBACK TO move_booking")
                try:
                    fields_first()
                except sqlite3.IntegrityError as second_error:
                    if "booking_conflict" in str(second_error):
                        raise BookingMoveConflict(str(second_error)) from second_error
                    raise
        except BaseException:
            self.connection.execute("ROLLBACK TO move_booking")
            self.connection.execute("RELEASE move_booking")
            raise
        else:
            self.connection.execute("RELEASE move_booking")

    def insert_audit(
        self,
        actor_user_id: int,
        action: str,
        booking_id: int,
        summary: str,
    ) -> None:
        """Record an auditable action for a booking."""
        self.connection.execute(
            """
            INSERT INTO audit_log (actor_user_id, action, booking_id, change_summary)
            VALUES (?, ?, ?, ?)
            """,
            (actor_user_id, action, booking_id, summary),
        )

    def fetch_audit_rows(self, booking_id: int | None = None):
        """Fetch audit records for all bookings or one booking."""
        if booking_id is None:
            return self.connection.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
        return self.connection.execute(
            "SELECT * FROM audit_log WHERE booking_id = ? ORDER BY id", (booking_id,)
        ).fetchall()
