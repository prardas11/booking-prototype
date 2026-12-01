"""T4-03: privacy checks on every CSV export (BR-07, BR-29, BR-30)."""

import re
from datetime import date

import pytest
import config
from features.analytics.analytics_service import AnalyticsService, EXPORT_COLUMNS
from models.date_range import DateRange
from models.errors import PermissionDenied
from repositories.analytics_repository import AnalyticsRepository
from repositories.booking_repository import BookingRepository
from repositories.resource_repository import ResourceRepository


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
        )
    BookingRepository(app_db).insert_booking(
        user_id=2,
        resource_id=2,
        booking_date="2025-09-02",
        start_time="12:00",
        end_time="13:00",
        reason="Study",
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


def test_department_summary_uses_resource_department_and_small_groups_are_suppressed(exports):
    departments = exports["department_demand"].set_index("department")
    courses = exports["course_demand"].set_index("course")

    assert departments.loc["Engineering", "total_bookings"] == 7
    assert (departments.loc["Arts and Humanities"] == config.SUPPRESSED_LABEL).all()  # 1 booking
    assert (courses.loc["History and Culture"] == config.SUPPRESSED_LABEL).all()  # 1 booking
    assert 0 not in departments.values and 0 not in courses.values


def test_empty_period_still_exports_allow_listed_headers(app_db, users):
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)
    tables = AnalyticsService.export_tables(report, users["manager"])

    for name, table in tables.items():
        assert list(table.columns) == EXPORT_COLUMNS[name]


def test_br29_special_access_rows_do_not_add_user_ids_to_analytics_exports(app_db, users):
    app_db.execute(
        "INSERT INTO department (department_id, department_name) VALUES (3, 'Bio labs')"
    )
    ResourceRepository(app_db).insert_special_resource_access(3, users["student"].user_id)
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)
    tables = AnalyticsService.export_tables(report, users["manager"])

    for table in tables.values():
        assert not any(column == "user_id" or column.endswith("_user_id") for column in table.columns)
        assert users["student"].institutional_id not in table.to_csv(index=False)


def test_fr23_null_department_resources_are_not_grouped_but_count_for_utilisation(app_db, users):
    app_db.execute(
        """
        INSERT INTO locations (
            location_id, location_name, location_type, floor, room_num, step_free_access
        )
        VALUES (3, 'Main Library', 'Room', 1, 'L103', 1)
        """
    )
    app_db.execute(
        """
        INSERT INTO resources (
            resource_id, location_id, resource_type_id, department_id, name, capacity,
            weekend_open, open_time, close_time
        )
        VALUES (
            3, 3,
            (SELECT resource_type_id FROM resource_type WHERE resource_type_name = 'Study Room'),
            NULL, 'Unassigned Study Room', 4, 1, '08:00', '20:00'
        )
        """
    )
    for day in range(1, 6):
        BookingRepository(app_db).insert_booking(
            user_id=users["student"].user_id,
            resource_id=3,
            booking_date=f"2025-09-0{day}",
            start_time="10:00",
            end_time="11:00",
            reason="Study",
        )
    app_db.commit()

    raw_rows = AnalyticsRepository(app_db).fetch_analytics_rows(WEEK)
    assert len(raw_rows) == 5
    assert all(row["department"] is None for row in raw_rows)

    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)
    unassigned = report.utilisation.set_index("resource_name").loc["Unassigned Study Room"]
    assert unassigned["booked_minutes"] == 300
    department_groups = report.departments.set_index("department")
    assert department_groups.loc["Engineering", "total_bookings"] == config.SUPPRESSED_LABEL


@pytest.mark.parametrize("role", ["student", "staff"])
def test_only_the_manager_can_export(app_db, users, role):
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)

    with pytest.raises(PermissionDenied):
        AnalyticsService.export_tables(report, users[role])
