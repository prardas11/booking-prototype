from datetime import date

import pytest

from booking_app import auth
from booking_app.validation import add_months, date_errors, reason_errors, slot_times, time_errors


def test_authenticate_finds_seeded_user_case_insensitively(app_db):
    user = auth.authenticate(app_db, " stu000001 ")
    assert user is not None
    assert user.role == "Student"
    assert user.course == "Engineering Design"


def test_authenticate_rejects_unknown_id(app_db):
    assert auth.authenticate(app_db, "STU999999") is None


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
    assert auth.can_create(user) is create
    assert auth.can_read_all(user) is read_all
    assert auth.can_record_attendance(user) is attendance
    assert auth.can_view_analytics(user) is analytics
    assert auth.can_export(user) is export
    assert auth.can_book_for_others(user) is (role == "staff")


def test_add_months_clamps_to_month_end():
    assert add_months(date(2026, 8, 31), 6) == date(2027, 2, 28)
    assert add_months(date(2026, 11, 27), 6) == date(2027, 5, 27)


def test_date_window_is_today_to_six_months():
    today = date(2026, 11, 27)
    assert date_errors(today, today) == []
    assert date_errors(date(2027, 5, 27), today) == []
    assert date_errors(date(2026, 11, 26), today)
    assert date_errors(date(2027, 5, 28), today)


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
    assert (time_errors(start, end) == []) is ok


def test_reason_rules():
    assert reason_errors("  Revision  ") == []
    assert reason_errors("   ")
    assert reason_errors("x" * 201)
    assert reason_errors("x" * 200) == []


def test_slot_times_cover_opening_hours():
    times = slot_times()
    assert times[0] == "08:00" and times[-1] == "20:00" and len(times) == 25
