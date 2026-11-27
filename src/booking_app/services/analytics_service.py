"""Permission-checked analytics and report tables (BR-06, BR-07).

Every CSV export is limited to an explicit column allow-list (T4-03, BR-29).
Small department and course groups are suppressed in ``analytics`` (BR-30).
"""

from dataclasses import dataclass

import pandas as pd

from booking_app import analytics, auth, config, repositories
from booking_app.models import DateRange, User


# The only columns each CSV export may contain, in output order (T4-03).
# None is an ID, a name or contact details (BR-29).
EXPORT_COLUMNS = {
    "resource_utilisation": [
        "resource_name", "resource_type", "booked_minutes",
        "available_minutes", "utilisation", "underused",
    ],
    "resource_frequency": ["resource_name", "resource_type", "active_bookings"],
    "cancellations": ["group", "total_bookings", "cancelled_bookings", "cancellation_rate"],
    "weekly_demand": ["week_start", "active_bookings", "pressure_limit", "pressure_week"],
    "busiest_days": ["weekday", "active_bookings"],
    "busiest_times": ["time", "active_bookings"],
    "department_demand": ["department", "total_bookings", "active_bookings", "cancelled_bookings"],
    "course_demand": ["course", "total_bookings", "active_bookings", "cancelled_bookings"],
}


@dataclass(frozen=True)
class AnalyticsReport:
    period: DateRange
    summary: dict
    resource_frequency: pd.DataFrame
    busiest_days: pd.DataFrame
    busiest_hours: pd.DataFrame
    day_hour_matrix: pd.DataFrame
    cancellations: pd.DataFrame
    utilisation: pd.DataFrame
    trends: pd.DataFrame
    pressure_weeks: pd.DataFrame
    departments: pd.DataFrame
    courses: pd.DataFrame


def _frame(connection: repositories.Connection, period: DateRange) -> pd.DataFrame:
    return analytics.bookings_frame(repositories.fetch_analytics_rows(connection, period))


def build_report(
    connection: repositories.Connection, user: User, period: DateRange
) -> AnalyticsReport:
    auth.require(
        auth.can_view_analytics(user),
        "Analytics and reports are available to the Learning Resources Manager only.",
    )
    frame = _frame(connection, period)
    resources = repositories.fetch_resources(connection)
    closures = repositories.fetch_closures(connection, period)
    return AnalyticsReport(
        period=period,
        summary=analytics.summary(frame),
        resource_frequency=analytics.resource_frequency(frame),
        busiest_days=analytics.busiest_days(frame),
        busiest_hours=analytics.busiest_hours(frame),
        day_hour_matrix=analytics.day_hour_matrix(frame),
        cancellations=analytics.cancellation_summary(frame),
        utilisation=analytics.resource_utilisation(
            frame, resources, period, closures, config.UNDERUSED_THRESHOLD
        ),
        trends=analytics.booking_trends(frame, "W"),
        pressure_weeks=analytics.pressure_weeks(frame, period),
        departments=analytics.privacy_safe_group_summary(
            frame, "department", repositories.fetch_departments(connection)
        ),
        courses=analytics.privacy_safe_group_summary(
            frame,
            "course",
            [*repositories.fetch_courses(connection), analytics.NO_COURSE_LABEL],
        ),
    )


def export_tables(report: AnalyticsReport, user: User) -> dict[str, pd.DataFrame]:
    """Report tables ready for CSV export. None contains a personal identifier."""
    auth.require(auth.can_export(user), "Only the Learning Resources Manager can export reports.")
    utilisation = report.utilisation.copy()
    if not utilisation.empty:
        utilisation["utilisation"] = utilisation["utilisation"].round(4)
    cancellations = report.cancellations.copy()
    cancellations["cancellation_rate"] = cancellations["cancellation_rate"].round(4)
    weeks = report.pressure_weeks.copy()
    if not weeks.empty:
        weeks["week_start"] = weeks["week_start"].dt.date
    tables = {
        "resource_utilisation": utilisation,
        "resource_frequency": report.resource_frequency,
        "cancellations": cancellations,
        "weekly_demand": weeks,
        "busiest_days": report.busiest_days,
        "busiest_times": report.busiest_hours,
        "department_demand": report.departments,
        "course_demand": report.courses,
    }
    return {name: _allow_listed(name, table) for name, table in tables.items()}


def _allow_listed(name: str, table: pd.DataFrame) -> pd.DataFrame:
    """Keep only the export's allow-listed columns, in order; drop anything else."""
    columns = EXPORT_COLUMNS[name]
    if table.empty:
        return pd.DataFrame(columns=columns)
    return table.loc[:, columns]
