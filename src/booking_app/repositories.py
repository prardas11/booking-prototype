"""Parameterised SQL for bookings, reference data and analytics rows.

No permission or business-rule decisions are made here (see services/).
"""

import sqlite3
from datetime import date

from booking_app.models import (
    ACTIVE_STATUSES,
    Booking,
    BookingFilters,
    DateRange,
    Resource,
    User,
)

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
    b.updated_at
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


def _to_booking(row: sqlite3.Row) -> Booking:
    values = dict(row)
    values["course_booking"] = bool(values["course_booking"])
    return Booking(**values)


# ---------------------------------------------------------------- users


_USER_SELECT = """
SELECT u.user_id, u.user_institutional_id, u.user_display_name, u.user_type,
       d.department_name, c.course_name
FROM users u
JOIN department d ON d.department_id = u.department_id
LEFT JOIN course c ON c.course_id = u.course_id
"""


def _to_user(row: sqlite3.Row) -> User:
    return User(
        user_id=row["user_id"],
        institutional_id=row["user_institutional_id"],
        display_name=row["user_display_name"],
        role=row["user_type"],
        department=row["department_name"],
        course=row["course_name"],
    )


def fetch_user_by_institutional_id(
    connection: sqlite3.Connection, institutional_id: str
) -> User | None:
    row = connection.execute(
        _USER_SELECT + " WHERE u.user_institutional_id = ?", (institutional_id,)
    ).fetchone()
    return _to_user(row) if row else None


def fetch_user(connection: sqlite3.Connection, user_id: int) -> User | None:
    row = connection.execute(_USER_SELECT + " WHERE u.user_id = ?", (user_id,)).fetchone()
    return _to_user(row) if row else None


def fetch_users(connection: sqlite3.Connection, role: str | None = None) -> list[User]:
    if role is None:
        rows = connection.execute(_USER_SELECT + " ORDER BY u.user_institutional_id")
    else:
        rows = connection.execute(
            _USER_SELECT + " WHERE u.user_type = ? ORDER BY u.user_institutional_id",
            (role,),
        )
    return [_to_user(row) for row in rows]


# ------------------------------------------------------------ reference


def fetch_resources(
    connection: sqlite3.Connection, *, active_only: bool = False
) -> list[Resource]:
    sql = """
        SELECT r.resource_id, r.name, rt.resource_type_name, d.department_name,
               r.capacity, r.open_time, r.close_time, r.weekday_open,
               r.weekend_open, r.is_active
        FROM resources r
        JOIN resource_type rt ON rt.resource_type_id = r.resource_type_id
        JOIN department d ON d.department_id = r.department_id
    """
    if active_only:
        sql += " WHERE r.is_active = 1"
    sql += " ORDER BY rt.resource_type_name, r.name"
    return [
        Resource(
            resource_id=row["resource_id"],
            name=row["name"],
            resource_type=row["resource_type_name"],
            department=row["department_name"],
            capacity=row["capacity"],
            open_time=row["open_time"],
            close_time=row["close_time"],
            weekday_open=bool(row["weekday_open"]),
            weekend_open=bool(row["weekend_open"]),
            is_active=bool(row["is_active"]),
        )
        for row in connection.execute(sql)
    ]


def fetch_departments(connection: sqlite3.Connection) -> list[str]:
    return [
        row[0]
        for row in connection.execute(
            "SELECT department_name FROM department ORDER BY department_name"
        )
    ]


def fetch_courses(connection: sqlite3.Connection) -> list[str]:
    return [
        row[0]
        for row in connection.execute("SELECT course_name FROM course ORDER BY course_name")
    ]


def fetch_closures(
    connection: sqlite3.Connection, period: DateRange
) -> list[tuple[str, int | None]]:
    """(closure_date, resource_id or None for all resources) within the period."""
    return [
        (row["closure_date"], row["resource_id"])
        for row in connection.execute(
            """
            SELECT closure_date, resource_id FROM resource_closure
            WHERE closure_date BETWEEN ? AND ?
            """,
            (period.start.isoformat(), period.end.isoformat()),
        )
    ]


def fetch_booking_date_bounds(
    connection: sqlite3.Connection,
) -> tuple[date, date] | None:
    row = connection.execute(
        "SELECT MIN(booking_date), MAX(booking_date) FROM bookings"
    ).fetchone()
    if row[0] is None:
        return None
    return date.fromisoformat(row[0]), date.fromisoformat(row[1])


# ------------------------------------------------------------- bookings


def fetch_booking(connection: sqlite3.Connection, booking_id: int) -> Booking | None:
    row = connection.execute(
        _BOOKING_SELECT + " WHERE b.booking_id = ?", (booking_id,)
    ).fetchone()
    return _to_booking(row) if row else None


def fetch_bookings(
    connection: sqlite3.Connection,
    filters: BookingFilters,
    *,
    owner_id: int | None = None,
) -> list[Booking]:
    clauses: list[str] = []
    params: list[object] = []
    if owner_id is not None:
        clauses.append("(b.user_id = ? OR b.booked_for_user_id = ?)")
        params += [owner_id, owner_id]
    if filters.booking_id is not None:
        clauses.append("b.booking_id = ?")
        params.append(filters.booking_id)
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
    return [_to_booking(row) for row in connection.execute(sql, params)]


def find_conflicts(
    connection: sqlite3.Connection,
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
    return [_to_booking(row) for row in connection.execute(sql, params)]


def _status_id(connection: sqlite3.Connection, status: str) -> int:
    row = connection.execute(
        "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = ?",
        (status,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown booking status: {status}")
    return row[0]


def insert_booking(
    connection: sqlite3.Connection,
    *,
    user_id: int,
    resource_id: int,
    booking_date: str,
    start_time: str,
    end_time: str,
    reason: str,
    booked_for_user_id: int | None = None,
) -> int:
    """Insert the booking and its resource row. The caller owns the transaction."""
    cursor = connection.execute(
        """
        INSERT INTO bookings (
            user_id, booking_date, start_time, end_time,
            booking_status_id, booking_reason, booked_for_user_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            booking_date,
            start_time,
            end_time,
            _status_id(connection, "Booked"),
            reason,
            booked_for_user_id,
        ),
    )
    booking_id = cursor.lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
        (booking_id, resource_id),
    )
    return booking_id


def update_booking_fields(
    connection: sqlite3.Connection,
    booking_id: int,
    *,
    booking_date: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    reason: str | None = None,
    status: str | None = None,
) -> None:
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
        params.append(_status_id(connection, status))
    if not assignments:
        return
    params.append(booking_id)
    connection.execute(
        f"UPDATE bookings SET {', '.join(assignments)} WHERE booking_id = ?", params
    )


def update_booking_resource(
    connection: sqlite3.Connection, booking_id: int, resource_id: int
) -> None:
    connection.execute(
        "UPDATE booking_resource SET resource_id = ? WHERE booking_id = ?",
        (resource_id, booking_id),
    )


def delete_booking(connection: sqlite3.Connection, booking_id: int) -> None:
    connection.execute("DELETE FROM bookings WHERE booking_id = ?", (booking_id,))


def insert_audit(
    connection: sqlite3.Connection,
    actor_user_id: int,
    action: str,
    booking_id: int,
    summary: str,
) -> None:
    connection.execute(
        """
        INSERT INTO audit_log (actor_user_id, action, booking_id, change_summary)
        VALUES (?, ?, ?, ?)
        """,
        (actor_user_id, action, booking_id, summary),
    )


def fetch_audit_rows(connection: sqlite3.Connection, booking_id: int | None = None):
    if booking_id is None:
        return connection.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    return connection.execute(
        "SELECT * FROM audit_log WHERE booking_id = ? ORDER BY id", (booking_id,)
    ).fetchall()


# ------------------------------------------------------------ analytics


def fetch_analytics_rows(connection: sqlite3.Connection, period: DateRange) -> list[dict]:
    """One row per booking in the period, without any personal identifiers."""
    rows = connection.execute(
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
