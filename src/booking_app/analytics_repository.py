"""SQL reads for reports and exports (data layer)."""
from datetime import date

import pandas as pd


def fetch_booking_export_rows(connection, start: date, end: date) -> pd.DataFrame:
    """One row per booking in the period, with no user details."""
    return pd.read_sql_query(
        """
        SELECT booking_date, start_time, end_time, booking_status_text,
               booking_scope, resource_names
        FROM booking_export
        WHERE booking_date BETWEEN ? AND ?
        ORDER BY booking_date, start_time
        """,
        connection,
        params=(start.isoformat(), end.isoformat()),
    )


def fetch_course_session_demand_rows(connection, start: date, end: date) -> pd.DataFrame:
    """Course-booking totals per course per week in the period."""
    return pd.read_sql_query(
        """
        SELECT course_name, department_name, week_start, total_bookings,
               booked_count, cancelled_count, attended_count, no_show_count,
               total_booked_minutes
        FROM seminar_analytics_masked
        WHERE week_start BETWEEN ? AND ?
        ORDER BY week_start, department_name, course_name
        """,
        connection,
        params=(start.isoformat(), end.isoformat()),
    )
