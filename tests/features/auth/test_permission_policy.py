from datetime import date

import pytest
from features.auth.auth_service import AuthService
from features.auth.permission_policy import PermissionPolicy
from features.bookings.booking_validator import BookingValidator
from features.bookings.slot_calendar import SlotCalendar


def test_authenticate_finds_seeded_user_case_insensitively(app_db):
    user = AuthService(app_db).find_user(" stu000001 ")
    assert user is not None
    assert user.role == "Student"
    assert user.course == "Engineering Design"


def test_authenticate_rejects_unknown_id(app_db):
    assert AuthService(app_db).find_user("STU999999") is None


@pytest.mark.parametrize(
    "role, create, read_all, attendance, analytics, export",
    [
        ("student", True, False, False, False, False),
        ("staff", True, True, True, False, False),
        ("manager", False, True, False, True, True),
    ],
)
def test_role_permission_matrix(users, role, create, read_all, attendance, analytics, export):
    user = users[role]
    assert PermissionPolicy.can_create(user) is create
    assert PermissionPolicy.can_read_all(user) is read_all
    assert PermissionPolicy.can_record_attendance(user) is attendance
    assert PermissionPolicy.can_view_analytics(user) is analytics
    assert PermissionPolicy.can_export(user) is export
    assert PermissionPolicy.can_book_for_others(user) is (role == "staff")


@pytest.mark.parametrize(
    "role, allowed",
    [("student", False), ("staff", False), ("manager", True)],
)
def test_only_the_manager_can_view_the_retention_status(users, role, allowed):
    assert PermissionPolicy.can_view_retention(users[role]) is allowed


def test_add_months_clamps_to_month_end():
    assert SlotCalendar.add_months(date(2026, 8, 31), 6) == date(2027, 2, 28)
    assert SlotCalendar.add_months(date(2026, 11, 27), 6) == date(2027, 5, 27)


def test_date_window_is_today_to_six_months():
    today = date(2026, 11, 27)
    assert BookingValidator.date_errors(today, today) == []
    assert BookingValidator.date_errors(date(2027, 5, 27), today) == []
    assert BookingValidator.date_errors(date(2026, 11, 26), today)
    assert BookingValidator.date_errors(date(2027, 5, 28), today)


@pytest.mark.parametrize(
    "start, end, ok",
    [
        ("08:00", "08:30", True),
        ("16:00", "20:00", True),
        ("07:30", "09:00", False),  # before opening
        ("19:30", "20:30", False),  # after closing
        ("09:15", "10:00", False),  # not on a 30-minute boundary
        ("10:00", "10:00", False),  # end not after start
        ("09:00", "13:30", False),  # longer than 4 hours
    ],
)
def test_time_rules(start, end, ok):
    assert (BookingValidator.time_errors(start, end) == []) is ok


def test_reason_rules():
    assert BookingValidator.reason_errors("  Revision  ") == []
    assert BookingValidator.reason_errors("   ")
    assert BookingValidator.reason_errors("x" * 201)
    assert BookingValidator.reason_errors("x" * 200) == []


def test_slot_times_cover_opening_hours():
    times = SlotCalendar.slot_times()
    assert times[0] == "08:00" and times[-1] == "20:00" and len(times) == 25


@pytest.mark.parametrize("role, allowed", [("student", False), ("staff", True), ("manager", False)])
def test_only_staff_manage_resource_availability(users, role, allowed):
    assert PermissionPolicy.can_manage_availability(users[role]) is allowed
