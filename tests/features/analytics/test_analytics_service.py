"""T4-03: privacy checks on every CSV export (BR-07, BR-29, BR-30)."""

import re
from datetime import date

import pytest
import config
from features.analytics.analytics_service import AnalyticsService, EXPORT_COLUMNS
from models.date_range import DateRange
from models.errors import PermissionDenied
from repositories.booking_repository import BookingRepository


WEEK = DateRange(date(2025, 9, 1), date(2025, 9, 7))
PERSONAL_COLUMNS = {
    "institutional_id",
    "user_institutional_id",
    "display_name",
    "user_display_name",
    "email",
    "user_email",
    "phone",
    "user_phone",
    "booked_by_name",
    "attendee_name",
}


@pytest.fixture
def exports(app_db, users):
    """Export tables for a week with six Engineering bookings and one Arts booking."""
    for day in range(1, 7):
        BookingRepository(app_db).insert_booking(
            user_id=1,
            resource_id=1,
            booking_date=f"2025-09-0{day}",
            start_time="10:00",
            end_time="11:00",
            reason="Study",
            booking_code=f"10000{day}",
        )
    BookingRepository(app_db).insert_booking(
        user_id=2,
        resource_id=2,
        booking_date="2025-09-02",
        start_time="12:00",
        end_time="13:00",
        reason="Study",
        booking_code="100009",
    )
    app_db.commit()
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)
    return AnalyticsService.export_tables(report, users["manager"])


def test_every_export_has_an_allow_list(exports):
    assert set(exports) == set(EXPORT_COLUMNS)


@pytest.mark.parametrize("name", EXPORT_COLUMNS)
def test_allow_list_has_no_ids_or_personal_fields(name):
    columns = EXPORT_COLUMNS[name]
    assert not [c for c in columns if c == "id" or c.endswith("_id")]
    assert not PERSONAL_COLUMNS & set(columns)


@pytest.mark.parametrize("name", EXPORT_COLUMNS)
def test_export_columns_are_exactly_the_allow_list(exports, name):
    assert list(exports[name].columns) == EXPORT_COLUMNS[name]


@pytest.mark.parametrize("name", EXPORT_COLUMNS)
def test_csv_contains_no_ids_names_or_emails(exports, name):
    text = exports[name].to_csv(index=False)

    assert not re.search(r"(STU|STF|MGR)\d{6}", text)  # institutional IDs
    assert "Synthetic" not in text  # seeded display names
    assert "@" not in text  # e-mail addresses


def test_small_and_zero_groups_are_suppressed_in_exports(exports):
    departments = exports["department_demand"].set_index("department")
    courses = exports["course_demand"].set_index("course")

    assert departments.loc["Engineering", "total_bookings"] == 6
    assert (departments.loc["Arts and Humanities"] == config.SUPPRESSED_LABEL).all()  # 1 booking
    assert (courses.loc["History and Culture"] == config.SUPPRESSED_LABEL).all()  # 1 booking
    assert 0 not in departments.values and 0 not in courses.values


def test_empty_period_still_exports_allow_listed_headers(app_db, users):
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)
    tables = AnalyticsService.export_tables(report, users["manager"])

    for name, table in tables.items():
        assert list(table.columns) == EXPORT_COLUMNS[name]


@pytest.mark.parametrize("role", ["student", "staff"])
def test_only_the_manager_can_export(app_db, users, role):
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)

    with pytest.raises(PermissionDenied):
        AnalyticsService.export_tables(report, users[role])
