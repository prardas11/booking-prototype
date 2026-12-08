"""Resource closures, out-of-service resources and the bookings they affect (T2-05).

No permission or business-rule decisions are made here (see features/)."""

from datetime import date

from models.booking_alert import UnavailableResource
from repositories.database import Connection

# Same rules as the bookings_needing_attention view in schema.sql, with the closure
# reason added and "today" passed in so it can be tested.
_ATTENTION = """
SELECT
    b.booking_id,
    CASE WHEN r.is_active = 0 THEN 'resource_inactive' ELSE 'closed_date' END AS reason,
    CASE WHEN r.is_active = 0 THEN NULL ELSE (
        SELECT rc.reason FROM resource_closure rc
        WHERE rc.closure_date = b.booking_date
          AND (rc.resource_id IS NULL OR rc.resource_id = br.resource_id)
        ORDER BY rc.resource_id IS NULL
        LIMIT 1
    ) END AS note
FROM bookings b
JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
JOIN booking_resource br ON br.booking_id = b.booking_id
JOIN resources r ON r.resource_id = br.resource_id
WHERE s.booking_status_text = 'Booked'
  AND b.booking_date >= ?
  AND (
      r.is_active = 0
      OR EXISTS (
          SELECT 1 FROM resource_closure rc
          WHERE rc.closure_date = b.booking_date
            AND (rc.resource_id IS NULL OR rc.resource_id = br.resource_id)
      )
  )
"""


class AvailabilityRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def fetch_attention(
        self, *, today: date, owner_id: int | None = None
    ) -> list[tuple[int, str, str | None]]:
        """(booking_id, reason, closure note) for future Booked bookings on an
        out-of-service resource or a closed date, soonest first."""
        sql = _ATTENTION
        params: list[object] = [today.isoformat()]
        if owner_id is not None:
            sql += " AND (b.user_id = ? OR b.booked_for_user_id = ?)"
            params += [owner_id, owner_id]
        sql += " ORDER BY b.booking_date, b.start_time, b.booking_id"
        return [
            (row["booking_id"], row["reason"], row["note"])
            for row in self.connection.execute(sql, params)
        ]

    def count_booked(
        self, resource_id: int, *, on: date | None = None, from_date: date | None = None
    ) -> int:
        """How many Booked bookings the resource has on one date, or from a date on."""
        sql = """
            SELECT COUNT(*)
            FROM bookings b
            JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
            JOIN booking_resource br ON br.booking_id = b.booking_id
            WHERE s.booking_status_text = 'Booked' AND br.resource_id = ?
        """
        params: list[object] = [resource_id]
        if on is not None:
            sql += " AND b.booking_date = ?"
            params.append(on.isoformat())
        if from_date is not None:
            sql += " AND b.booking_date >= ?"
            params.append(from_date.isoformat())
        return self.connection.execute(sql, params).fetchone()[0]

    def is_closed(self, resource_id: int, day: date) -> bool:
        """Whether the resource, or every resource, is closed on that date."""
        row = self.connection.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM resource_closure
                WHERE closure_date = ? AND (resource_id IS NULL OR resource_id = ?)
            )
            """,
            (day.isoformat(), resource_id),
        ).fetchone()
        return bool(row[0])

    def closure_reason(self, resource_id: int, day: date) -> str | None:
        """None when the resource is open that date; otherwise the closure reason ("" if none).

        A closure for this resource wins over one for every resource."""
        row = self.connection.execute(
            """
            SELECT COALESCE(reason, '') FROM resource_closure
            WHERE closure_date = ? AND (resource_id IS NULL OR resource_id = ?)
            ORDER BY resource_id IS NULL
            LIMIT 1
            """,
            (day.isoformat(), resource_id),
        ).fetchone()
        return None if row is None else row[0]

    def insert_closure(self, resource_id: int, day: date, reason: str | None) -> None:
        """Close one resource on one date. The caller owns the transaction."""
        self.connection.execute(
            "INSERT INTO resource_closure (closure_date, resource_id, reason) VALUES (?, ?, ?)",
            (day.isoformat(), resource_id, reason),
        )

    def delete_closure(self, resource_id: int, day: date) -> int:
        """Remove one resource's closure on one date; return how many rows went."""
        cursor = self.connection.execute(
            "DELETE FROM resource_closure WHERE resource_id = ? AND closure_date = ?",
            (resource_id, day.isoformat()),
        )
        return cursor.rowcount

    def set_resource_active(self, resource_id: int, active: bool) -> None:
        """Put a resource in or out of service. The caller owns the transaction."""
        self.connection.execute(
            "UPDATE resources SET is_active = ? WHERE resource_id = ?",
            (1 if active else 0, resource_id),
        )

    def fetch_blocked_special_resources(self, user_id: int) -> set[int]:
        """Special resources (BR-37) this person may not book: a Student not listed
        for the resource's department. Other roles are never blocked."""
        return {
            row["resource_id"]
            for row in self.connection.execute(
                """
                SELECT r.resource_id
                FROM resources r
                JOIN users u ON u.user_id = ? AND u.user_type = 'Student'
                WHERE EXISTS (
                        SELECT 1 FROM special_resource_access a
                        WHERE a.department_id = r.department_id
                    )
                  AND NOT EXISTS (
                        SELECT 1 FROM special_resource_access a
                        WHERE a.department_id = r.department_id AND a.user_id = u.user_id
                    )
                """,
                (user_id,),
            )
        }

    def fetch_unavailability(self, *, today: date) -> list[UnavailableResource]:
        """Closures from today on (soonest first), then out-of-service resources."""
        closures = [
            UnavailableResource(
                resource_id=row["resource_id"],
                resource_name=row["name"] or "All resources",
                kind="closed_date",
                closure_date=row["closure_date"],
                reason=row["reason"],
            )
            for row in self.connection.execute(
                """
                SELECT rc.resource_id, r.name, rc.closure_date, rc.reason
                FROM resource_closure rc
                LEFT JOIN resources r ON r.resource_id = rc.resource_id
                WHERE rc.closure_date >= ?
                ORDER BY rc.closure_date, r.name
                """,
                (today.isoformat(),),
            )
        ]
        out_of_service = [
            UnavailableResource(
                resource_id=row["resource_id"], resource_name=row["name"], kind="out_of_service"
            )
            for row in self.connection.execute(
                "SELECT resource_id, name FROM resources WHERE is_active = 0 ORDER BY name"
            )
        ]
        return closures + out_of_service
