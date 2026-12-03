"""T4-03: privacy checks on every CSV export (BR-07, BR-29, BR-30)."""

import re
from datetime import date

import pytest
import config
from features.analytics.analytics_service import AnalyticsService, EXPORT_COLUMNS
from features.resource_access.access_request_service import AccessRequestService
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


def test_resource_department_summary_and_small_groups_are_suppressed(exports):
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


def test_br29_special_access_data_does_not_add_user_ids_to_analytics_exports(app_db, users):
    ResourceRepository(app_db).insert_special_resource_access(
        1, users["other_student"].user_id
    )
    AccessRequestService(app_db).request_access(users["student"], 1)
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
            booking_code=f"40001{day}",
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
    assert "Unassigned Study Room" not in report.departments.to_string()
    assert report.departments["department"].notna().all()
    assert not report.departments["department"].str.lower().eq("nan").any()


@pytest.mark.parametrize("role", ["student", "staff"])
def test_only_the_manager_can_export(app_db, users, role):
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)

    with pytest.raises(PermissionDenied):
        AnalyticsService.export_tables(report, users[role])


# FR-24 / BR-38: no-show rate by group in the report and in the exports.

TODAY = date(2025, 10, 1)


@pytest.fixture
def no_show_report(app_db, users):
    bookings = BookingRepository(app_db)
    statuses = ["Attended"] * 6 + ["No-show"] * 2
    for day, status in zip([1, 2, 3, 4, 5, 8, 9, 10], statuses):
        booking_id = bookings.insert_booking(
            user_id=1, resource_id=1, booking_date=f"2025-09-{day:02d}",
            start_time="10:00", end_time="11:00", reason="Study",
            booking_code=f"4002{day:02d}",
        )
        bookings.update_booking_fields(booking_id, status=status)
    app_db.commit()
    period = DateRange(date(2025, 9, 1), date(2025, 9, 30))
    return AnalyticsService(app_db).build_report(users["manager"], period, today=TODAY)


def test_report_has_no_show_rates_for_every_grouping(no_show_report):
    assert set(no_show_report.no_show_rates) == {"resource_type", "department", "course"}
    departments = no_show_report.no_show_rates["department"].set_index("department")
    assert departments.loc["Engineering", "no_show_rate"] == 0.25
    assert no_show_report.no_show_overall == 0.25


def test_no_show_export_combines_all_groupings(no_show_report, users):
    table = AnalyticsService.export_tables(no_show_report, users["manager"])["no_show_rates"]

    assert set(table["grouping"]) == {"Resource type", "Department", "Course"}


# FR-25 / BR-39: special-access demand in the report, students only, counts only.

def test_special_access_counts_only_students_and_shows_small_lists(app_db, users):
    resources = ResourceRepository(app_db)
    for user in ("student", "other_student", "staff"):
        resources.insert_special_resource_access(1, users[user].user_id)
    app_db.commit()

    counts = AnalyticsRepository(app_db).fetch_special_access_counts()
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)

    assert counts == [{"department": "Engineering", "eligible_students": 2}]
    special = report.special_access
    assert set(special["resource_name"]) == {"Study Room 1", "Computer Lab 1"}
    assert (special["eligible_students"] == 2).all()
    students = report.special_access_students
    assert students.to_dict("records") == [{"department": "Engineering", "eligible_students": 2}]


def test_special_access_is_empty_without_access_lists(app_db, users):
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)

    assert report.special_access.empty
