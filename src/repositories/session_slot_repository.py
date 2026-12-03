"""Session slot reads with active seat counts (BR-31, BR-33, BR-35).

No permission or business-rule decisions are made here (see features/)."""

from datetime import date

from models.booking import ACTIVE_STATUSES
from models.session_slot import SessionSlot
from repositories.database import Connection

_ACTIVE = ", ".join("?" for _ in ACTIVE_STATUSES)

# Active places per slot. Cancelled places are left out, so they free a seat (BR-31).
_SLOT_SELECT = f"""
SELECT
    sl.slot_id,
    sl.resource_id,
    r.name AS resource_name,
    sl.session_date,
    sl.start_time,
    sl.end_time,
    sl.max_attendees,
    COUNT(place.booking_id) AS seats_taken,
    COALESCE(MAX(place.course_id IS NOT NULL), 0) AS course_booked
FROM session_slot sl
JOIN resources r ON r.resource_id = sl.resource_id
LEFT JOIN (
    SELECT b.booking_id, b.slot_id, b.course_id
    FROM bookings b
    JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
    WHERE b.slot_id IS NOT NULL
      AND s.booking_status_text IN ({_ACTIVE})
) place ON place.slot_id = sl.slot_id
"""


class SessionSlotRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def _fetch(self, clauses: list[str], params: list[object]) -> list[SessionSlot]:
        sql = _SLOT_SELECT
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " GROUP BY sl.slot_id ORDER BY sl.session_date, sl.start_time, r.name"
        rows = self.connection.execute(sql, [*ACTIVE_STATUSES, *params])
        return [
            SessionSlot(**{**dict(row), "course_booked": bool(row["course_booked"])})
            for row in rows
        ]

    def fetch_session_slots(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        resource_id: int | None = None,
    ) -> list[SessionSlot]:
        """Session slots in date and time order, with active seat counts."""
        clauses: list[str] = []
        params: list[object] = []
        if start_date is not None:
            clauses.append("sl.session_date >= ?")
            params.append(start_date.isoformat())
        if end_date is not None:
            clauses.append("sl.session_date <= ?")
            params.append(end_date.isoformat())
        if resource_id is not None:
            clauses.append("sl.resource_id = ?")
            params.append(resource_id)
        return self._fetch(clauses, params)

    def fetch_session_slot(self, slot_id: int) -> SessionSlot | None:
        """One session slot with its active seat count."""
        slots = self._fetch(["sl.slot_id = ?"], [slot_id])
        return slots[0] if slots else None

    def has_active_slot_place(self, slot_id: int, attendee_user_id: int) -> bool:
        """Whether the person already holds an active place in the slot (BR-33)."""
        row = self.connection.execute(
            f"""
            SELECT EXISTS (
                SELECT 1
                FROM bookings b
                JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
                WHERE b.slot_id = ?
                  AND COALESCE(b.booked_for_user_id, b.user_id) = ?
                  AND s.booking_status_text IN ({_ACTIVE})
            )
            """,
            (slot_id, attendee_user_id, *ACTIVE_STATUSES),
        ).fetchone()
        return bool(row[0])
