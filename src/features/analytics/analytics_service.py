"""Permission-checked analytics and report tables (BR-06, BR-07).

Every CSV export is limited to an explicit column allow-list (T4-03, BR-29).
Small department and course groups are suppressed in PrivacyFilter (BR-30).
"""

from datetime import date

import pandas as pd

import config
from features.analytics.booking_frame import NO_COURSE_LABEL, BookingFrame
from features.analytics.no_show_metrics import NoShowMetrics
from features.analytics.privacy_filter import PrivacyFilter
from features.analytics.special_access_metrics import SpecialAccessMetrics
from features.analytics.usage_metrics import UsageMetrics
from features.analytics.utilisation_metrics import UtilisationMetrics
from features.auth.permission_policy import PermissionPolicy
from models.analytics_report import AnalyticsReport
from models.date_range import DateRange
from models.resource import RESOURCE_TYPES
from models.user import User
from repositories.analytics_repository import AnalyticsRepository
from repositories.database import Connection
from repositories.department_repository import DepartmentRepository
from repositories.resource_repository import ResourceRepository

# The only columns each CSV export may contain, in output order (T4-03).
# None is an ID, a name or contact details (BR-29).
EXPORT_COLUMNS = {
    "resource_utilisation": [
        "resource_name",
        "resource_type",
        "booked_minutes",
        "available_minutes",
        "utilisation",
        "underused",
    ],
    "resource_frequency": ["resource_name", "resource_type", "active_bookings"],
    "cancellations": ["group", "total_bookings", "cancelled_bookings", "cancellation_rate"],
    "weekly_demand": ["week_start", "active_bookings", "pressure_limit", "pressure_week"],
    "busiest_days": ["weekday", "active_bookings"],
    "busiest_times": ["time", "active_bookings"],
    "department_demand": ["department", "total_bookings", "active_bookings", "cancelled_bookings"],
    "course_demand": ["course", "total_bookings", "active_bookings", "cancelled_bookings"],
    "no_show_rates": ["grouping", "group", "recorded", "no_shows", "not_recorded", "no_show_rate"],
    "special_access_demand": [
        "department",
        "resource_name",
        "eligible_students",
        "student_bookings",
        "bookings_per_student",
    ],
}

# No-show tables in the report, and how each grouping is named in the export (FR-24).
NO_SHOW_GROUPINGS = {"resource_type": "Resource type", "department": "Department", "course": "Course"}


class AnalyticsService:
    def __init__(self, connection: Connection) -> None:
        self.analytics = AnalyticsRepository(connection)
        self.departments = DepartmentRepository(connection)
        self.resources = ResourceRepository(connection)

    def build_report(
        self, user: User, period: DateRange, *, today: date | None = None
    ) -> AnalyticsReport:
        PermissionPolicy.require(
            PermissionPolicy.can_view_analytics(user),
            "Analytics and reports are available to the Learning Resources Manager only.",
        )
        frame = BookingFrame.bookings_frame(self.analytics.fetch_analytics_rows(period))
        resources = self.resources.fetch_resources()
        closures = self.resources.fetch_closures(period)
        today = today or date.today()
        departments = self.departments.fetch_departments()
        departmental_bookings = frame[frame["department"].notna()]
        eligible = {
            row["department"]: int(row["eligible_students"] or 0)
            for row in self.analytics.fetch_special_access_counts()
        }
        courses = [*self.departments.fetch_courses(), NO_COURSE_LABEL]
        no_show_groups = {
            "resource_type": list(RESOURCE_TYPES),
            "department": departments,
            "course": courses,
        }
        return AnalyticsReport(
            period=period,
            summary=UsageMetrics.summary(frame),
            resource_frequency=UsageMetrics.resource_frequency(frame),
            busiest_days=UsageMetrics.busiest_days(frame),
            busiest_hours=UsageMetrics.busiest_hours(frame),
            day_hour_matrix=UsageMetrics.day_hour_matrix(frame),
            cancellations=UsageMetrics.cancellation_summary(frame),
            utilisation=UtilisationMetrics.resource_utilisation(
                frame, resources, period, closures, config.UNDERUSED_THRESHOLD
            ),
            trends=UsageMetrics.booking_trends(frame, "W"),
            pressure_weeks=UtilisationMetrics.pressure_weeks(frame, period),
            departments=PrivacyFilter.privacy_safe_group_summary(
                departmental_bookings, "department", departments
            ),
            courses=PrivacyFilter.privacy_safe_group_summary(frame, "course", courses),
            no_show_rates={
                name: NoShowMetrics.rates_by_group(frame, name, today, groups)
                for name, groups in no_show_groups.items()
            },
            no_show_overall=NoShowMetrics.overall_rate(frame, today),
            special_access=SpecialAccessMetrics.demand(frame, resources, eligible),
            special_access_students=SpecialAccessMetrics.students_by_department(eligible),
        )

    @staticmethod
    def export_tables(report: AnalyticsReport, user: User) -> dict[str, pd.DataFrame]:
        """Report tables ready for CSV export. None contains a personal identifier."""
        PermissionPolicy.require(
            PermissionPolicy.can_export(user),
            "Only the Learning Resources Manager can export reports.",
        )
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
            "no_show_rates": AnalyticsService._no_show_export(report),
            "special_access_demand": AnalyticsService._special_access_export(report),
        }
        return {name: AnalyticsService._allow_listed(name, table) for name, table in tables.items()}

    @staticmethod
    def _allow_listed(name: str, table: pd.DataFrame) -> pd.DataFrame:
        """Keep only the export's allow-listed columns, in order; drop anything else."""
        columns = EXPORT_COLUMNS[name]
        if table.empty:
            return pd.DataFrame(columns=columns)
        return table.loc[:, columns]

    @staticmethod
    def _special_access_export(report: AnalyticsReport) -> pd.DataFrame:
        """Special-access demand, with the per-student figure rounded like other exports."""
        table = report.special_access.copy()
        if not table.empty:
            table["bookings_per_student"] = table["bookings_per_student"].round(4)
        return table

    @staticmethod
    def _no_show_export(report: AnalyticsReport) -> pd.DataFrame:
        """All three no-show groupings in one table, rates rounded like the other exports."""
        parts = [
            table.rename(columns={name: "group"}).assign(grouping=NO_SHOW_GROUPINGS[name])
            for name, table in report.no_show_rates.items()
        ]
        if not parts:
            return pd.DataFrame()
        combined = pd.concat(parts, ignore_index=True)
        combined["no_show_rate"] = combined["no_show_rate"].map(
            lambda rate: round(rate, 4) if isinstance(rate, float) else rate
        )
        return combined
