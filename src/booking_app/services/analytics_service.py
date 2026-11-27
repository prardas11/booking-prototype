"""CSV exports for the Learning Resources Manager (T4-03).

Privacy rules applied to every export:
* only the columns on the export's allow-list are written (BR-29);
* the allow-lists contain no IDs, names or contact details (BR-29);
* groups with fewer than 5 bookings, including 0, show "suppressed" (BR-30).
"""
from datetime import date

import pandas as pd

from booking_app import analytics_repository
from booking_app.config import SMALL_GROUP_THRESHOLD

SUPPRESSED = "suppressed"

# The only columns each export may contain, in output order.
EXPORT_COLUMNS = {
    "booking_summary": [
        "booking_date",
        "start_time",
        "end_time",
        "booking_status_text",
        "booking_scope",
        "resource_names",
    ],
    "course_session_demand": [
        "course_name",
        "department_name",
        "week_start",
        "total_bookings",
        "booked_count",
        "cancelled_count",
        "attended_count",
        "no_show_count",
        "total_booked_minutes",
    ],
}

# Grouped exports: (group-size column, label columns that are never hidden).
GROUPED_EXPORTS = {
    "course_session_demand": ("total_bookings", ["course_name", "department_name", "week_start"]),
}

QUERIES = {
    "booking_summary": analytics_repository.fetch_booking_export_rows,
    "course_session_demand": analytics_repository.fetch_course_session_demand_rows,
}


def suppress_small_groups(frame, size_column, labels, threshold=SMALL_GROUP_THRESHOLD):
    """Hide every figure in groups smaller than the threshold, keeping the labels."""
    result = frame.astype(object)
    sizes = pd.to_numeric(frame[size_column], errors="coerce").fillna(0)
    figures = [column for column in frame.columns if column not in labels]
    result.loc[sizes < threshold, figures] = SUPPRESSED
    return result


def export_csv(user, connection, export_name: str, start: date, end: date) -> str:
    """Return the named export for the period as CSV text (Manager only)."""
    if user.user_type != "Manager":
        raise PermissionError("Only the Learning Resources Manager can export reports")

    rows = QUERIES[export_name](connection, start, end)
    return rows_to_csv(export_name, rows)


def rows_to_csv(export_name: str, rows) -> str:
    """Apply the export's allow-list and suppression, then render CSV text."""
    rows = rows[EXPORT_COLUMNS[export_name]]  # allow-list: drop anything else

    if export_name in GROUPED_EXPORTS:
        size_column, labels = GROUPED_EXPORTS[export_name]
        rows = suppress_small_groups(rows, size_column, labels)

    return rows.to_csv(index=False)
