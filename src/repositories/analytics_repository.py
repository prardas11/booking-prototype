"""Aggregate rows for analytics, without personal identifiers."""

from models.date_range import DateRange
from repositories.database import Connection


class AnalyticsRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def fetch_analytics_rows(self, period: DateRange) -> list[dict]:
        """One row per booking in the period, without any personal identifiers."""
        rows = self.connection.execute(
            """
            SELECT
                b.booking_date,
                b.start_time,
                b.end_time,
                s.booking_status_text AS status,
                r.resource_id,
                r.name AS resource_name,
                rt.resource_type_name AS resource_type,
                d.department_name AS department,
                attendee.user_type AS attendee_role,
                COALESCE(bc.course_name, ac.course_name) AS course
            FROM bookings b
            JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
            JOIN booking_resource br ON br.booking_id = b.booking_id
            JOIN resources r ON r.resource_id = br.resource_id
            JOIN resource_type rt ON rt.resource_type_id = r.resource_type_id
            JOIN users attendee ON attendee.user_id = COALESCE(b.booked_for_user_id, b.user_id)
            JOIN department d ON d.department_id = attendee.department_id
            LEFT JOIN course bc ON bc.course_id = b.course_id
            LEFT JOIN course ac ON ac.course_id = attendee.course_id
            WHERE b.booking_date BETWEEN ? AND ?
            """,
            (period.start.isoformat(), period.end.isoformat()),
        )
        return [dict(row) for row in rows]
